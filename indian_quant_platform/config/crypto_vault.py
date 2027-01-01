"""Industry-standard authenticated encryption vault for secrets & credentials.

Uses:
- Fernet (AES-128-CBC + PKCS7 + HMAC-SHA256 authenticated encryption) via `cryptography`.
- PBKDF2HMAC-SHA256 (480,000 iterations) when deriving from `VAULT_MASTER_KEY`.
- On Windows 10/11, the local vault key in `storage/.vault.key` is additionally wrapped
  with Windows DPAPI (`CryptProtectData` / `CryptUnprotectData`) bound to the current user.
- On POSIX systems, `storage/.vault.key` is restricted to `0o600` owner-only permissions.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ENC_PREFIX = "ENC[fernet:"
ENC_SUFFIX = "]"

SENSITIVE_ENV_KEYS = (
    "KITE_API_KEY",
    "KITE_API_SECRET",
    "KITE_ACCESS_TOKEN",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "API_AUTH_TOKEN",
)

_BASE_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_KEY_FILE = _BASE_DIR / "storage" / ".vault.key"


def _dpapi_protect(raw_bytes: bytes) -> bytes:
    """Wraps bytes with Windows DPAPI CryptProtectData (no-op on non-Windows)."""
    if sys.platform != "win32":
        return raw_bytes
    try:
        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_buf = ctypes.create_string_buffer(raw_bytes, len(raw_bytes))
        in_blob = DATA_BLOB(len(raw_bytes), in_buf)
        out_blob = DATA_BLOB()
        if not crypt32.CryptProtectData(ctypes.byref(in_blob), "QuantPulseVaultKey", None, None, None, 0, ctypes.byref(out_blob)):
            return raw_bytes
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return raw_bytes


def _dpapi_unprotect(enc_bytes: bytes) -> bytes:
    """Unwraps bytes protected with Windows DPAPI CryptUnprotectData."""
    if sys.platform != "win32":
        return enc_bytes
    try:
        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_buf = ctypes.create_string_buffer(enc_bytes, len(enc_bytes))
        in_blob = DATA_BLOB(len(enc_bytes), in_buf)
        out_blob = DATA_BLOB()
        if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
            return enc_bytes
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return enc_bytes


def _derive_fernet_key_from_passphrase(passphrase: str) -> bytes:
    """Derives a 32-byte URL-safe base64 Fernet key using PBKDF2-HMAC-SHA256 (480k rounds)."""
    salt = hashlib.sha256(b"quantpulse-india-vault-v1").digest()[:16]
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=480_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8")))


def _get_or_create_fernet(key_file: Optional[Path] = None) -> Fernet:
    master = os.getenv("VAULT_MASTER_KEY", "").strip()
    if master:
        return Fernet(_derive_fernet_key_from_passphrase(master))

    kf = key_file or _DEFAULT_KEY_FILE
    kf.parent.mkdir(parents=True, exist_ok=True)
    if kf.exists():
        raw = kf.read_bytes()
        unwrapped = _dpapi_unprotect(raw).strip()
        try:
            return Fernet(unwrapped)
        except Exception:
            # If raw was already plain base64 or corrupted, try direct Fernet
            return Fernet(raw.strip())

    new_key = Fernet.generate_key()
    stored = b"DPAPI:" + _dpapi_protect(new_key) if sys.platform == "win32" else new_key
    kf.write_bytes(stored if sys.platform != "win32" else _dpapi_protect(new_key))
    if sys.platform != "win32":
        try:
            os.chmod(kf, 0o600)
        except OSError:
            pass
    return Fernet(new_key)


def is_encrypted(value: str) -> bool:
    v = (value or "").strip()
    return v.startswith(ENC_PREFIX) and v.endswith(ENC_SUFFIX)


def encrypt_secret(plaintext: str, key_file: Optional[Path] = None) -> str:
    """Encrypts a secret string into `ENC[fernet:...]` format."""
    val = (plaintext or "").strip()
    if not val:
        return ""
    if is_encrypted(val):
        return val
    f = _get_or_create_fernet(key_file=key_file)
    token = f.encrypt(val.encode("utf-8")).decode("ascii")
    return f"{ENC_PREFIX}{token}{ENC_SUFFIX}"


def decrypt_secret(value: str, key_file: Optional[Path] = None) -> str:
    """Decrypts `ENC[fernet:...]` values; returns plain strings unchanged for backwards compatibility."""
    val = (value or "").strip()
    if not val:
        return ""
    if not is_encrypted(val):
        return val
    token = val[len(ENC_PREFIX):-len(ENC_SUFFIX)].encode("ascii")
    f = _get_or_create_fernet(key_file=key_file)
    try:
        return f.decrypt(token).decode("utf-8")
    except InvalidToken:
        raise ValueError("Failed to decrypt secret: invalid VAULT_MASTER_KEY or storage/.vault.key mismatch.")


def get_secret_env(var_name: str, default: str = "") -> str:
    """Reads an environment variable and transparently decrypts it if encrypted."""
    raw = os.getenv(var_name, default).strip()
    if not raw:
        return ""
    return decrypt_secret(raw)


def mask_secret(value: str) -> str:
    """Returns a redacted representation (`****1234`) safe for UI/logs."""
    v = (value or "").strip()
    if not v:
        return ""
    if len(v) <= 4:
        return "****"
    return f"{'*' * min(8, len(v) - 4)}{v[-4:]}"


def encrypt_env_file(
    env_path: Path = Path(".env"),
    keys: Iterable[str] = SENSITIVE_ENV_KEYS,
    key_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Encrypts all plaintext sensitive keys in a `.env` file in-place."""
    if not env_path.exists():
        return {"status": "NO_ENV_FILE", "encrypted_keys": [], "already_encrypted": []}

    key_set = set(keys)
    lines = env_path.read_text(encoding="utf-8").splitlines()
    encrypted_keys = []
    already_encrypted = []
    new_lines = []

    for ln in lines:
        stripped = ln.strip()
        if not stripped or stripped.startswith("#") or "=" not in ln:
            new_lines.append(ln)
            continue
        k, v = ln.split("=", 1)
        k_clean = k.strip()
        v_clean = v.strip().strip('"').strip("'")
        if k_clean in key_set and v_clean:
            if is_encrypted(v_clean):
                already_encrypted.append(k_clean)
                new_lines.append(ln)
            else:
                enc_val = encrypt_secret(v_clean, key_file=key_file)
                new_lines.append(f"{k_clean}={enc_val}")
                encrypted_keys.append(k_clean)
        else:
            new_lines.append(ln)

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return {
        "status": "ENCRYPTED",
        "encrypted_keys": encrypted_keys,
        "already_encrypted": already_encrypted,
    }

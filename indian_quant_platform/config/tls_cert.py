"""Local TLS / HTTPS Certificate Generator for QuantPulse India.

Generates an RSA-2048 + SHA-256 self-signed X.509 certificate for
`127.0.0.1`, `localhost`, and `::1` stored in `storage/certs/` so the
dashboard runs over `https://127.0.0.1:8501` instead of plain HTTP.
"""

from __future__ import annotations

import ipaddress
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Tuple

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

_BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CERT_DIR = _BASE_DIR / "storage" / "certs"


def ensure_local_tls_cert(cert_dir: Path = DEFAULT_CERT_DIR) -> Tuple[Path, Path]:
    """Returns `(cert_path, key_path)`, generating a local RSA-2048 SAN cert if missing."""
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "localhost.crt"
    key_path = cert_dir / "localhost.key"

    if cert_path.exists() and key_path.exists():
        return cert_path, key_path

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "QuantPulse India Local"),
    ])

    now = datetime.now(timezone.utc)
    san = x509.SubjectAlternativeName([
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
        x509.IPAddress(ipaddress.IPv6Address("::1")),
    ])

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=825))
        .add_extension(san, critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(private_key, hashes.SHA256())
    )

    key_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_bytes = cert.public_bytes(serialization.Encoding.PEM)

    key_path.write_bytes(key_bytes)
    cert_path.write_bytes(cert_bytes)

    if sys.platform != "win32":
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass

    return cert_path, key_path

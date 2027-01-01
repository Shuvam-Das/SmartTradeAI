# Security, Encryption & Risk Controls

## Industry-Standard Secrets Encryption (`config/crypto_vault.py`)
- **Algorithm**: `Fernet` (**AES-128-CBC + PKCS7 + HMAC-SHA256** authenticated encryption).
- **Key Management**:
  - **Automatic Local Key**: Generates a 256-bit key in `storage/.vault.key` (git-ignored). On **Windows 10/11**, the key is wrapped with **Windows DPAPI (`CryptProtectData`)** bound to your Windows user account; on Linux/macOS it is locked to `0o600`.
  - **Optional Master Passphrase**: Set `VAULT_MASTER_KEY` in `.env` to derive the key via **PBKDF2-HMAC-SHA256 (480,000 iterations)**.
- **Encrypted Format**: Stored in `.env` as `ENC[fernet:...]`. Plaintext values are still read transparently for backwards compatibility and can be encrypted in-place via `POST /api/security/encrypt-env`.
- **Log Redaction**: `SecretRedactingFilter` in `config/logging_config.py` scrubs `ENC[fernet:...]`, `Bearer` tokens, and `api_key`/`access_token`/`request_token` pairs from all console and rotating file logs.

## API & Browser Security
- **CORS**: Restricted to `127.0.0.1` and `localhost` origins.
- **Optional Bearer Auth**: Set `API_AUTH_TOKEN` in `.env` to require `Authorization: Bearer <token>` on `/api/*` endpoints.
- **OAuth CSRF Protection**: `/api/zerodha/login-url` and `/api/zerodha/callback` validate a cryptographic `state` nonce.

## Risk Guardrails
- **Drawdown Risk Step-Down**: Automatically halves risk budget when drawdown reaches 5%+.
- **Sector Concentration Cap**: Maximum 2 active positions per sector.
- **Delivery Short Guard**: Blocks unhedged delivery shorting by default.
- **95% 1-Day Portfolio VaR & Pairwise Correlation Matrix**.

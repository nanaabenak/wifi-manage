"""Encryption for stored network credentials.

`DATABASE_DESIGN.md` §11 requires provider credentials to be encrypted at rest
via app-level Fernet once provisioning lands. There is no plaintext fallback:
if `CREDENTIALS_FERNET_KEY` is unset, storing a secret fails loudly rather than
quietly writing it in the clear.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings
from app.core.errors import ServiceError


def generate_key() -> str:
    """Helper for operators: `python -c "from app.core.crypto import generate_key; print(generate_key())"`."""
    return Fernet.generate_key().decode("utf-8")


def is_configured() -> bool:
    return bool(settings.CREDENTIALS_FERNET_KEY)


@lru_cache(maxsize=4)
def _cipher_for(key: str) -> Fernet:
    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise ServiceError(
            "CREDENTIALS_FERNET_KEY is not a valid Fernet key",
            code="bad_encryption_key",
            status_code=500,
        ) from exc


def _cipher() -> Fernet:
    if not settings.CREDENTIALS_FERNET_KEY:
        raise ServiceError(
            "CREDENTIALS_FERNET_KEY must be set before network credentials can "
            "be stored. Generate one with cryptography.fernet.Fernet.generate_key().",
            code="encryption_not_configured",
            status_code=500,
        )
    return _cipher_for(settings.CREDENTIALS_FERNET_KEY)


def encrypt_secret(plaintext: str) -> str:
    return _cipher().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    try:
        return _cipher().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ServiceError(
            "Stored credential could not be decrypted with the current key",
            code="decrypt_failed",
            status_code=500,
        ) from exc

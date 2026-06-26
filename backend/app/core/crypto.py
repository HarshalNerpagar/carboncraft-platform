"""
Field-level encryption for sensitive at-rest data (e.g. card-engraving details).

Uses Fernet (AES-128-CBC + HMAC) with a key DERIVED from settings.secret_key, so
there is no extra key to manage. Helpers are defensive: empty in -> None out, and
a decrypt failure returns None rather than raising into a request.
"""

import base64
import hashlib
from functools import lru_cache
from typing import Optional

from cryptography.fernet import Fernet

from app.core.config import settings


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    # 32-byte key from the app secret -> urlsafe-base64 = a valid Fernet key.
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest())
    return Fernet(key)


def encrypt_field(value: Optional[str]) -> Optional[str]:
    """Encrypt a string for storage. Returns None for empty/None input."""
    if not value:
        return None
    return _fernet().encrypt(value.encode()).decode()


def decrypt_field(value: Optional[str]) -> Optional[str]:
    """Decrypt a stored value. Returns None on empty/None or any decrypt failure."""
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except Exception:
        return None

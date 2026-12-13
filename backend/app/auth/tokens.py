"""Helper: random tokens for cookies and emailed links. Only their SHA-256 is ever stored."""

import hashlib
import secrets


def new_token() -> str:
    """32 random bytes, encoded to be safe in a cookie or a URL."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()

"""Hashing, checking and rules for passwords (decisions 4, 8 and 9).

New passwords are hashed with Argon2id. Accounts migrated from the old app may still hold a
bcrypt hash: it is accepted once, and sign-in then replaces it with an Argon2id hash.
"""

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.errors import ApiError

# argon2-cffi's defaults follow RFC 9106: 3 passes over 64 MiB of memory, 4 lanes.
_argon2 = PasswordHasher()

_BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")

# Checked when the email is unknown, so a failed sign-in takes the same time either way.
_DUMMY_HASH = _argon2.hash("not a real password, only used to spend the same time")

MIN_LENGTH = 12
MAX_LENGTH = 128

# The most common passwords long enough to pass the length rule. Not exhaustive: it only
# stops the worst choices. Compared in lowercase.
COMMON_PASSWORDS = frozenset(
    {
        "123456789012",
        "1234567890123",
        "12345678901234",
        "123123123123",
        "111111111111",
        "000000000000",
        "password1234",
        "password12345",
        "password123456",
        "passwordpassword",
        "qwertyuiop12",
        "qwertyuiop123",
        "qwertyuiopasdf",
        "1qaz2wsx3edc",
        "1q2w3e4r5t6y",
        "asdfghjkl123",
        "iloveyou1234",
        "letmein12345",
        "welcome12345",
        "football1234",
        "baseball1234",
        "abc123abc123",
        "abcdefghijkl",
        "trustno1trustno1",
        "changeme1234",
        "administrator",
        "apptracker123",
        "apptracker1234",
    }
)


def hash_password(password: str) -> str:
    """A new Argon2id hash. It includes a random salt, so the same password hashes differently."""
    return _argon2.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    """Whether `password` matches `stored_hash`, which may be Argon2id or a legacy bcrypt hash."""
    if stored_hash.startswith(_BCRYPT_PREFIXES):
        # bcrypt only ever used the first 72 bytes, and bcrypt 5 refuses longer input.
        candidate = password.encode()[:72]
        try:
            return bcrypt.checkpw(candidate, stored_hash.encode())
        except ValueError:
            return False
    try:
        return _argon2.verify(stored_hash, password)
    except VerificationError, InvalidHashError:
        return False


def verify_dummy(password: str) -> None:
    """Spend the time of one real check, for sign-ins with an unknown email (decision 9)."""
    verify_password(_DUMMY_HASH, password)


def needs_rehash(stored_hash: str) -> bool:
    """True for legacy bcrypt hashes, or Argon2id hashes made with weaker settings than today's."""
    if stored_hash.startswith(_BCRYPT_PREFIXES):
        return True
    return _argon2.check_needs_rehash(stored_hash)


def check_new_password(password: str, email: str) -> None:
    """Raise ApiError(422) if `password` breaks the rules for a new password (decision 9)."""
    if len(password) < MIN_LENGTH:
        raise ApiError(422, "password_too_short", f"Use at least {MIN_LENGTH} characters.")
    if len(password) > MAX_LENGTH:
        raise ApiError(422, "password_too_long", f"Use at most {MAX_LENGTH} characters.")
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS or len(set(lowered)) <= 2:
        raise ApiError(422, "password_too_common", "This password is too easy to guess.")
    if lowered == email.lower() or lowered == email.lower().split("@")[0]:
        raise ApiError(422, "password_is_email", "Don't use your email address as your password.")

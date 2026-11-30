"""The database itself enforces the account rules from docs/data-model.md.

Each test writes through the `db` fixture, whose changes are rolled back afterwards.
"""

import pytest
from psycopg import errors

from tests.db_helpers import TOKEN, Conn, add_user, insert, rejects

# users


def test_new_user_gets_the_defaults(db: Conn) -> None:
    user_id = add_user(db)

    row = db.execute(
        "SELECT mode, time_zone, reminder_emails, onboarded_at, email_verified_at FROM users "
        "WHERE id = %s",
        (user_id,),
    ).fetchone()

    assert row == ("internship", "America/Toronto", True, None, None)


def test_email_must_be_lowercase(db: Conn) -> None:
    rejects(db, errors.CheckViolation, "users", email="Jordan@Uni.ca", password_hash="x")


def test_email_is_unique(db: Conn) -> None:
    add_user(db, "jordan@uni.ca")

    rejects(db, errors.UniqueViolation, "users", email="jordan@uni.ca", password_hash="x")


@pytest.mark.parametrize("phone", ["+14165551234", "+447911123456"])
def test_phone_accepts_e164(db: Conn, phone: str) -> None:
    add_user(db, phone=phone)


@pytest.mark.parametrize(
    "phone", ["4165551234", "+1 416 555 1234", "(416) 555-1234", "+0123456789"]
)
def test_phone_rejects_other_formats(db: Conn, phone: str) -> None:
    rejects(db, errors.CheckViolation, "users", email="a@b.c", password_hash="x", phone=phone)


def test_mode_is_internship_or_full_time(db: Conn) -> None:
    add_user(db, "a@uni.ca", mode="full_time")

    rejects(db, errors.CheckViolation, "users", email="b@uni.ca", password_hash="x", mode="student")


# sessions and auth_tokens


def test_session_token_hash_must_be_32_bytes(db: Conn) -> None:
    user_id = add_user(db)

    rejects(
        db,
        errors.CheckViolation,
        "sessions",
        user_id=user_id,
        token_hash=b"too short",
        persistent=True,
        expires_at="2030-01-01",
    )


def test_change_email_token_needs_the_new_address(db: Conn) -> None:
    user_id = add_user(db)
    token = {"user_id": user_id, "token_hash": TOKEN, "expires_at": "2030-01-01"}

    rejects(db, errors.CheckViolation, "auth_tokens", **token, purpose="change_email")
    rejects(
        db,
        errors.CheckViolation,
        "auth_tokens",
        **token,
        purpose="reset_password",
        new_email="n@u.ca",
    )
    insert(db, "auth_tokens", **token, purpose="change_email", new_email="n@u.ca")


def test_deleting_a_user_deletes_their_sessions_and_tokens(db: Conn) -> None:
    user_id = add_user(db)
    insert(
        db, "sessions", user_id=user_id, token_hash=TOKEN, persistent=True, expires_at="2030-01-01"
    )
    insert(
        db,
        "auth_tokens",
        user_id=user_id,
        purpose="verify_email",
        token_hash=TOKEN,
        expires_at="2030-01-01",
    )

    db.execute("DELETE FROM users WHERE id = %s", (user_id,))

    count = db.execute(
        "SELECT (SELECT count(*) FROM sessions WHERE user_id = %s) "
        "+ (SELECT count(*) FROM auth_tokens WHERE user_id = %s)",
        (user_id, user_id),
    ).fetchone()
    assert count == (0,)


# rate_limit_events


def test_rate_limit_kind_is_restricted(db: Conn) -> None:
    insert(db, "rate_limit_events", kind="signup", ip="142.1.2.3")

    rejects(db, errors.CheckViolation, "rate_limit_events", kind="password_reset", ip="142.1.2.3")


def test_rate_limit_ip_must_be_a_real_address(db: Conn) -> None:
    rejects(
        db, errors.InvalidTextRepresentation, "rate_limit_events", kind="signup", ip="not-an-ip"
    )

"""The database itself enforces the account rules from docs/data-model.md.

Each test writes through the `db` fixture, whose changes are rolled back afterwards.
"""

import psycopg
import pytest
from psycopg import errors, sql

Conn = psycopg.Connection[tuple[object, ...]]

TOKEN = b"\x01" * 32  # a stand-in for a SHA-256 hash: exactly 32 bytes
ADD_SESSION = (
    "INSERT INTO sessions (user_id, token_hash, persistent, expires_at) "
    "VALUES (%s, %s, true, now())"
)


def add_user(db: Conn, email: str = "jordan@uni.ca", **columns: object) -> int:
    values = {"email": email, "password_hash": "$argon2id$stand-in", **columns}
    statement = sql.SQL("INSERT INTO users ({}) VALUES ({}) RETURNING id").format(
        sql.SQL(", ").join(map(sql.Identifier, values)),
        sql.SQL(", ").join(sql.Placeholder() * len(values)),
    )
    row = db.execute(statement, list(values.values())).fetchone()
    assert row is not None
    return int(str(row[0]))


def rejects(db: Conn, error: type[Exception], statement: str, params: tuple[object, ...]) -> None:
    """The statement fails with `error`. A savepoint keeps the test's transaction usable."""
    with pytest.raises(error), db.transaction():
        db.execute(statement, params)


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
    rejects(
        db,
        errors.CheckViolation,
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x')",
        ("Jordan@Uni.ca",),
    )


def test_email_is_unique(db: Conn) -> None:
    add_user(db, "jordan@uni.ca")

    rejects(
        db,
        errors.UniqueViolation,
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x')",
        ("jordan@uni.ca",),
    )


@pytest.mark.parametrize("phone", ["+14165551234", "+447911123456"])
def test_phone_accepts_e164(db: Conn, phone: str) -> None:
    add_user(db, phone=phone)


@pytest.mark.parametrize(
    "phone", ["4165551234", "+1 416 555 1234", "(416) 555-1234", "+0123456789"]
)
def test_phone_rejects_other_formats(db: Conn, phone: str) -> None:
    rejects(
        db,
        errors.CheckViolation,
        "INSERT INTO users (email, password_hash, phone) VALUES ('a@b.c', 'x', %s)",
        (phone,),
    )


def test_mode_is_internship_or_full_time(db: Conn) -> None:
    add_user(db, "a@uni.ca", mode="full_time")

    rejects(
        db,
        errors.CheckViolation,
        "INSERT INTO users (email, password_hash, mode) VALUES ('b@uni.ca', 'x', %s)",
        ("student",),
    )


# sessions and auth_tokens


def test_session_token_hash_must_be_32_bytes(db: Conn) -> None:
    user_id = add_user(db)

    rejects(
        db,
        errors.CheckViolation,
        ADD_SESSION,
        (user_id, b"too short"),
    )


def test_change_email_token_needs_the_new_address(db: Conn) -> None:
    user_id = add_user(db)
    insert = (
        "INSERT INTO auth_tokens (user_id, purpose, token_hash, new_email, expires_at) "
        "VALUES (%s, %s, %s, %s, now())"
    )

    rejects(db, errors.CheckViolation, insert, (user_id, "change_email", TOKEN, None))
    rejects(db, errors.CheckViolation, insert, (user_id, "reset_password", TOKEN, "new@uni.ca"))
    db.execute(insert, (user_id, "change_email", TOKEN, "new@uni.ca"))


def test_deleting_a_user_deletes_their_sessions_and_tokens(db: Conn) -> None:
    user_id = add_user(db)
    db.execute(
        ADD_SESSION,
        (user_id, TOKEN),
    )
    db.execute(
        "INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at) "
        "VALUES (%s, 'verify_email', %s, now())",
        (user_id, TOKEN),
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
    db.execute(
        "INSERT INTO rate_limit_events (kind, email, ip) VALUES ('signup', NULL, '142.1.2.3')"
    )

    rejects(
        db,
        errors.CheckViolation,
        "INSERT INTO rate_limit_events (kind, ip) VALUES (%s, '142.1.2.3')",
        ("password_reset",),
    )


def test_rate_limit_ip_must_be_a_real_address(db: Conn) -> None:
    rejects(
        db,
        errors.InvalidTextRepresentation,
        "INSERT INTO rate_limit_events (kind, ip) VALUES ('signup', %s)",
        ("not-an-ip",),
    )

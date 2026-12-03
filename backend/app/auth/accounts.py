"""Creating accounts and confirming their email (decision 10)."""

import zoneinfo
from dataclasses import dataclass
from datetime import datetime

from email_validator import EmailNotValidError, validate_email
from psycopg import Connection
from psycopg.rows import TupleRow, class_row

from app.auth.sessions import new_token, token_hash
from app.db import one
from app.errors import ApiError

VERIFY_LINK_LIFETIME = "48 hours"
VERIFY_LINKS_PER_HOUR = 3


@dataclass(frozen=True)
class Account:
    id: int
    email: str
    password_hash: str
    email_verified_at: datetime | None
    deletion_requested_at: datetime | None


def normalize_email(raw: str) -> str:
    """A well-formed address, lowercased, or ApiError(422). No DNS lookups (they're slow)."""
    try:
        email = validate_email(raw.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as e:
        raise ApiError(422, "invalid_email", "Enter a valid email address.") from e
    if len(email) > 254:
        raise ApiError(422, "invalid_email", "Enter a valid email address.")
    return email


def check_time_zone(name: str) -> str:
    """A real IANA time zone name such as America/Toronto, or ApiError(422)."""
    try:
        zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError) as e:
        raise ApiError(422, "invalid_time_zone", "Unknown time zone.") from e
    return name


def find_account(conn: Connection[TupleRow], email: str) -> Account | None:
    with conn.cursor(row_factory=class_row(Account)) as cur:
        return cur.execute(
            "SELECT id, email, password_hash, email_verified_at, deletion_requested_at "
            "FROM users WHERE email = %s",
            (email,),
        ).fetchone()


def create_account(
    conn: Connection[TupleRow], email: str, password_hash: str, time_zone: str
) -> int:
    row = one(
        conn.execute(
            "INSERT INTO users (email, password_hash, time_zone) VALUES (%s, %s, %s) RETURNING id",
            (email, password_hash, time_zone),
        ).fetchone()
    )
    return int(row[0])


def replace_unverified_password(
    conn: Connection[TupleRow], user_id: int, password_hash: str, time_zone: str
) -> None:
    """Whoever controls the inbox wins: a new sign-up replaces the old, unconfirmed password."""
    conn.execute(
        """
        UPDATE users SET password_hash = %s, time_zone = %s, updated_at = now()
        WHERE id = %s AND email_verified_at IS NULL
        """,
        (password_hash, time_zone, user_id),
    )


def new_verify_token(conn: Connection[TupleRow], user_id: int) -> str:
    """A fresh confirmation token. Older unused ones stop working: only the newest link does."""
    conn.execute(
        "DELETE FROM auth_tokens "
        "WHERE user_id = %s AND purpose = 'verify_email' AND used_at IS NULL",
        (user_id,),
    )
    token = new_token()
    conn.execute(
        """
        INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at)
        VALUES (%s, 'verify_email', %s, now() + %s::interval)
        """,
        (user_id, token_hash(token), VERIFY_LINK_LIFETIME),
    )
    return token


def use_verify_token(conn: Connection[TupleRow], token: str) -> int | None:
    """Use a confirmation token once. Returns its user, or None if it's unknown, used or expired.

    Checking and marking it used happen in one statement, so two clicks can't both succeed.
    """
    row = conn.execute(
        """
        UPDATE auth_tokens SET used_at = now()
        WHERE token_hash = %s AND purpose = 'verify_email'
          AND used_at IS NULL AND expires_at > now()
        RETURNING user_id
        """,
        (token_hash(token),),
    ).fetchone()
    if row is None:
        return None
    conn.execute(
        """
        UPDATE users SET email_verified_at = coalesce(email_verified_at, now()), updated_at = now()
        WHERE id = %s
        """,
        (row[0],),
    )
    return int(row[0])


def replace_password_hash(conn: Connection[TupleRow], user_id: int, password_hash: str) -> None:
    """Store a stronger hash of the same password (the bcrypt → Argon2id upgrade, decision 8)."""
    conn.execute(
        "UPDATE users SET password_hash = %s, updated_at = now() WHERE id = %s",
        (password_hash, user_id),
    )


def can_send_verify_email(conn: Connection[TupleRow], user_id: int) -> bool:
    """At most VERIFY_LINKS_PER_HOUR confirmation emails per hour, so no inbox gets flooded.

    Counted in the outbox, because old tokens are deleted whenever a new link is made.
    """
    row = one(
        conn.execute(
            """
            SELECT count(*) FROM email_outbox
            WHERE user_id = %s AND template = 'verify_email'
              AND created_at > now() - interval '1 hour'
            """,
            (user_id,),
        ).fetchone()
    )
    return int(row[0]) < VERIFY_LINKS_PER_HOUR

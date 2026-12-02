"""Sessions (decision 4): a random token in a cookie, and only its SHA-256 hash in the database."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime

from fastapi import Response
from psycopg import Connection
from psycopg.rows import TupleRow, class_row

# "__Host-" makes browsers refuse the cookie unless it is Secure, has Path=/ and no Domain, so a
# subdomain such as beta.apptracker.fyi can never set or overwrite it.
COOKIE_NAME = "__Host-session"

PERSISTENT_LIFETIME = "30 days"  # "Keep me signed in"
BROWSER_LIFETIME = "12 hours"  # otherwise
PERSISTENT_COOKIE_SECONDS = 30 * 24 * 60 * 60


@dataclass(frozen=True)
class CurrentUser:
    """The signed-in user, as every protected route receives it."""

    id: int
    email: str
    display_name: str | None
    mode: str
    email_verified_at: datetime | None
    onboarded_at: datetime | None
    session_id: int


def new_token() -> str:
    """32 random bytes, encoded for a cookie. Only its hash is ever stored."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def create_session(
    conn: Connection[TupleRow],
    user_id: int,
    persistent: bool,
    user_agent: str | None,
    ip: str | None,
) -> str:
    """Store a new session and return the raw token for the cookie."""
    token = new_token()
    conn.execute(
        """
        INSERT INTO sessions (user_id, token_hash, persistent, expires_at, user_agent, ip)
        VALUES (%(user_id)s, %(hash)s, %(persistent)s,
                now() + CASE WHEN %(persistent)s THEN %(long)s ELSE %(short)s END::interval,
                %(user_agent)s, %(ip)s)
        """,
        {
            "user_id": user_id,
            "hash": token_hash(token),
            "persistent": persistent,
            "long": PERSISTENT_LIFETIME,
            "short": BROWSER_LIFETIME,
            "user_agent": user_agent[:500] if user_agent else None,
            "ip": ip,
        },
    )
    return token


def find_user(conn: Connection[TupleRow], token: str) -> CurrentUser | None:
    """The user a token belongs to, if its session exists and hasn't expired."""
    with conn.cursor(row_factory=class_row(CurrentUser)) as cur:
        return cur.execute(
            """
            SELECT u.id, u.email, u.display_name, u.mode, u.email_verified_at, u.onboarded_at,
                   s.id AS session_id
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = %s AND s.expires_at > now()
            """,
            (token_hash(token),),
        ).fetchone()


def extend_if_stale(conn: Connection[TupleRow], session_id: int) -> None:
    """Sliding expiry: push the expiry back, but write at most once an hour per session."""
    conn.execute(
        """
        UPDATE sessions
        SET last_seen_at = now(),
            expires_at = now() + CASE WHEN persistent THEN %(long)s ELSE %(short)s END::interval
        WHERE id = %(id)s AND last_seen_at < now() - interval '1 hour'
        """,
        {"id": session_id, "long": PERSISTENT_LIFETIME, "short": BROWSER_LIFETIME},
    )


def delete_session(conn: Connection[TupleRow], session_id: int) -> None:
    conn.execute("DELETE FROM sessions WHERE id = %s", (session_id,))


def delete_all_sessions(
    conn: Connection[TupleRow], user_id: int, keep_session_id: int | None = None
) -> None:
    """Sign a user out everywhere, optionally keeping the session making the request."""
    conn.execute(
        "DELETE FROM sessions WHERE user_id = %s AND id IS DISTINCT FROM %s",
        (user_id, keep_session_id),
    )


def set_session_cookie(response: Response, token: str, persistent: bool) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=PERSISTENT_COOKIE_SECONDS if persistent else None,  # None: until the browser closes
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="lax")

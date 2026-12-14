"""All the SQL for accounts, sessions, links and rate limits (decisions 2 and 11).

Each function takes the request's connection and returns plain values or models. None of them
commits or raises ApiError: those decisions belong to service.py.
"""

from datetime import datetime

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.auth.models import Account, CurrentUser, ReminderRecipient, SessionInfo
from app.db import one

Conn = Connection[TupleRow]

# users


def find_account(conn: Conn, email: str) -> Account | None:
    with conn.cursor(row_factory=class_row(Account)) as cur:
        return cur.execute(
            "SELECT id, email, password_hash, email_verified_at, deletion_requested_at "
            "FROM users WHERE email = %s",
            (email,),
        ).fetchone()


def find_account_by_id(conn: Conn, user_id: int) -> Account | None:
    with conn.cursor(row_factory=class_row(Account)) as cur:
        return cur.execute(
            "SELECT id, email, password_hash, email_verified_at, deletion_requested_at "
            "FROM users WHERE id = %s",
            (user_id,),
        ).fetchone()


def create_account(conn: Conn, email: str, password_hash: str, time_zone: str) -> int:
    row = one(
        conn.execute(
            "INSERT INTO users (email, password_hash, time_zone) VALUES (%s, %s, %s) RETURNING id",
            (email, password_hash, time_zone),
        ).fetchone()
    )
    return int(row[0])


def save_demo_user(conn: Conn, email: str, display_name: str, password_hash: str) -> int:
    """Create the demo account, or put back what a shared account must be: its password,
    confirmed, onboarded, no reminder emails, not being deleted."""
    row = conn.execute(
        """
        INSERT INTO users (email, password_hash, display_name, mode, reminder_emails,
                           email_verified_at, onboarded_at)
        VALUES (%(email)s, %(hash)s, %(name)s, 'internship', false, now(), now())
        ON CONFLICT (email) DO UPDATE SET
            password_hash         = EXCLUDED.password_hash,
            display_name          = %(name)s,
            phone                 = NULL,
            time_zone             = DEFAULT,
            mode                  = 'internship',
            reminder_emails       = false,
            email_verified_at     = COALESCE(users.email_verified_at, now()),
            onboarded_at          = COALESCE(users.onboarded_at, now()),
            deletion_requested_at = NULL,
            updated_at            = now()
        RETURNING id
        """,
        {"email": email, "hash": password_hash, "name": display_name},
    ).fetchone()
    return int(one(row)[0])


def find_reminder_recipient(conn: Conn, user_id: int) -> ReminderRecipient | None:
    with conn.cursor(row_factory=class_row(ReminderRecipient)) as cur:
        return cur.execute(
            """
            SELECT email, time_zone,
                   email_verified_at IS NOT NULL AND reminder_emails
                   AND deletion_requested_at IS NULL AS can_receive
            FROM users WHERE id = %s
            """,
            (user_id,),
        ).fetchone()


def mark_onboarded(conn: Conn, user_id: int, mode: str) -> datetime | None:
    """Save the survey answer, once. None if the user was already onboarded."""
    row = conn.execute(
        """
        UPDATE users SET mode = %s, onboarded_at = now(), updated_at = now()
        WHERE id = %s AND onboarded_at IS NULL
        RETURNING onboarded_at
        """,
        (mode, user_id),
    ).fetchone()
    return None if row is None else row[0]


def replace_unverified_password(
    conn: Conn, user_id: int, password_hash: str, time_zone: str
) -> None:
    """Only touches an unconfirmed account, even if called by mistake."""
    conn.execute(
        """
        UPDATE users SET password_hash = %s, time_zone = %s, updated_at = now()
        WHERE id = %s AND email_verified_at IS NULL
        """,
        (password_hash, time_zone, user_id),
    )


def replace_password_hash(conn: Conn, user_id: int, password_hash: str) -> None:
    conn.execute(
        "UPDATE users SET password_hash = %s, updated_at = now() WHERE id = %s",
        (password_hash, user_id),
    )


def mark_email_verified(conn: Conn, user_id: int) -> None:
    conn.execute(
        """
        UPDATE users SET email_verified_at = coalesce(email_verified_at, now()), updated_at = now()
        WHERE id = %s
        """,
        (user_id,),
    )


# sessions


def insert_session(
    conn: Conn,
    user_id: int,
    hash: bytes,
    persistent: bool,
    lifetime: str,
    user_agent: str | None,
    ip: str | None,
) -> None:
    conn.execute(
        """
        INSERT INTO sessions (user_id, token_hash, persistent, expires_at, user_agent, ip)
        VALUES (%s, %s, %s, now() + %s::interval, %s, %s)
        """,
        (user_id, hash, persistent, lifetime, user_agent, ip),
    )


def find_session_user(conn: Conn, hash: bytes) -> CurrentUser | None:
    """The user of a session that exists and hasn't expired."""
    with conn.cursor(row_factory=class_row(CurrentUser)) as cur:
        return cur.execute(
            """
            SELECT u.id, u.email, u.display_name, u.mode, u.time_zone, u.phone,
                   u.reminder_emails, u.email_verified_at, u.onboarded_at,
                   u.deletion_requested_at, s.id AS session_id
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = %s AND s.expires_at > now()
            """,
            (hash,),
        ).fetchone()


def extend_session_if_stale(
    conn: Conn, session_id: int, persistent_lifetime: str, browser_lifetime: str
) -> None:
    """Writes at most once an hour per session: the condition is inside the UPDATE."""
    conn.execute(
        """
        UPDATE sessions
        SET last_seen_at = now(),
            expires_at = now() + CASE WHEN persistent THEN %(long)s ELSE %(short)s END::interval
        WHERE id = %(id)s AND last_seen_at < now() - interval '1 hour'
        """,
        {"id": session_id, "long": persistent_lifetime, "short": browser_lifetime},
    )


def delete_session(conn: Conn, session_id: int) -> None:
    conn.execute("DELETE FROM sessions WHERE id = %s", (session_id,))


def delete_all_sessions(conn: Conn, user_id: int, keep_session_id: int | None = None) -> None:
    conn.execute(
        "DELETE FROM sessions WHERE user_id = %s AND id IS DISTINCT FROM %s",
        (user_id, keep_session_id),
    )


# confirmation links (auth_tokens)


def replace_verify_token(conn: Conn, user_id: int, hash: bytes, lifetime: str) -> None:
    """Store a new confirmation token, deleting the unused older ones: only the newest works."""
    conn.execute(
        "DELETE FROM auth_tokens "
        "WHERE user_id = %s AND purpose = 'verify_email' AND used_at IS NULL",
        (user_id,),
    )
    conn.execute(
        """
        INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at)
        VALUES (%s, 'verify_email', %s, now() + %s::interval)
        """,
        (user_id, hash, lifetime),
    )


def use_verify_token(conn: Conn, hash: bytes) -> int | None:
    """Mark a token used and return its user, in one statement, so two clicks can't both win."""
    row = conn.execute(
        """
        UPDATE auth_tokens SET used_at = now()
        WHERE token_hash = %s AND purpose = 'verify_email'
          AND used_at IS NULL AND expires_at > now()
        RETURNING user_id
        """,
        (hash,),
    ).fetchone()
    return None if row is None else int(row[0])


def verify_emails_last_hour(conn: Conn, user_id: int) -> int:
    """Counted in the outbox, because old tokens are deleted whenever a new link is made."""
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
    return int(row[0])


# rate limits (rate_limit_events)


def recent_signups(conn: Conn, network: str) -> tuple[int, int | None]:
    """Sign-ups from this network in the last hour, and seconds until the oldest stops counting."""
    count, wait = one(
        conn.execute(
            """
            SELECT count(*),
                   ceil(extract(epoch FROM min(created_at) + interval '1 hour' - now()))::int
            FROM rate_limit_events
            WHERE kind = 'signup' AND ip = %s::inet AND created_at > now() - interval '1 hour'
            """,
            (network,),
        ).fetchone()
    )
    return int(count), wait


def record_signup(conn: Conn, network: str) -> None:
    conn.execute("INSERT INTO rate_limit_events (kind, ip) VALUES ('signup', %s::inet)", (network,))


def recent_login_failures(
    conn: Conn, email: str, network: str
) -> tuple[int, int | None, int, int | None]:
    """For one email: failures from this network in 15 minutes and from anywhere in an hour,
    each with the seconds until its oldest failure stops counting."""
    here, here_wait, anywhere, anywhere_wait = one(
        conn.execute(
            """
            SELECT
                count(*) FILTER (WHERE ip = %(ip)s::inet
                                 AND created_at > now() - interval '15 minutes'),
                ceil(extract(epoch FROM
                    min(created_at) FILTER (WHERE ip = %(ip)s::inet
                                            AND created_at > now() - interval '15 minutes')
                    + interval '15 minutes' - now()))::int,
                count(*),
                ceil(extract(epoch FROM min(created_at) + interval '1 hour' - now()))::int
            FROM rate_limit_events
            WHERE kind = 'login_failure' AND email = %(email)s
              AND created_at > now() - interval '1 hour'
            """,
            {"email": email, "ip": network},
        ).fetchone()
    )
    return int(here), here_wait, int(anywhere), anywhere_wait


def record_login_failure(conn: Conn, email: str, network: str) -> None:
    conn.execute(
        "INSERT INTO rate_limit_events (kind, email, ip) VALUES ('login_failure', %s, %s::inet)",
        (email, network),
    )


def clear_login_failures(conn: Conn, email: str) -> None:
    conn.execute(
        "DELETE FROM rate_limit_events WHERE kind = 'login_failure' AND email = %s", (email,)
    )


# housekeeping (data-model.md, "Housekeeping"; run hourly by the worker)


def delete_expired_sessions(conn: Conn) -> int:
    return conn.execute("DELETE FROM sessions WHERE expires_at < now()").rowcount


def delete_old_tokens(conn: Conn) -> int:
    """Tokens that expired more than 7 days ago."""
    return conn.execute(
        "DELETE FROM auth_tokens WHERE expires_at < now() - interval '7 days'"
    ).rowcount


def delete_old_rate_limit_events(conn: Conn) -> int:
    """Older than 24 hours: every limit looks back at most 1 hour."""
    return conn.execute(
        "DELETE FROM rate_limit_events WHERE created_at < now() - interval '24 hours'"
    ).rowcount


# account changes (step 9)

PROFILE_FIELDS = ("display_name", "phone", "time_zone", "reminder_emails")


def update_profile(conn: Conn, user_id: int, changes: dict[str, object]) -> None:
    if not changes or not set(changes) <= set(PROFILE_FIELDS):
        raise ValueError(f"can't update {sorted(changes)}: only {PROFILE_FIELDS}")
    query = sql.SQL("UPDATE users SET {assignments}, updated_at = now() WHERE id = %s").format(
        assignments=sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(name)) for name in changes
        )
    )
    conn.execute(query, [*changes.values(), user_id])


def change_email(conn: Conn, user_id: int, new_email: str) -> None:
    """The new address is confirmed by the link that led here. Raises UniqueViolation if another
    account took it meanwhile."""
    conn.execute(
        """
        UPDATE users SET email = %s, email_verified_at = now(), updated_at = now()
        WHERE id = %s
        """,
        (new_email, user_id),
    )


def set_deletion_requested(conn: Conn, user_id: int, requested: bool) -> datetime | None:
    """Start (or cancel) the 7-day grace period. Returns when it started."""
    row = conn.execute(
        """
        UPDATE users SET deletion_requested_at = CASE WHEN %s THEN now() END, updated_at = now()
        WHERE id = %s RETURNING deletion_requested_at
        """,
        (requested, user_id),
    ).fetchone()
    return None if row is None else row[0]


def delete_accounts_past_grace(conn: Conn) -> int:
    """Accounts whose deletion was requested more than 7 days ago. Everything they own cascades."""
    return conn.execute(
        "DELETE FROM users WHERE deletion_requested_at < now() - interval '7 days'"
    ).rowcount


# one-time links: password reset and email change (auth_tokens)


def replace_token(
    conn: Conn, user_id: int, purpose: str, hash: bytes, lifetime: str, new_email: str | None = None
) -> None:
    """Store a new token, deleting the unused older ones for the same purpose: only the newest
    link works."""
    conn.execute(
        "DELETE FROM auth_tokens WHERE user_id = %s AND purpose = %s AND used_at IS NULL",
        (user_id, purpose),
    )
    conn.execute(
        """
        INSERT INTO auth_tokens (user_id, purpose, token_hash, new_email, expires_at)
        VALUES (%s, %s, %s, %s, now() + %s::interval)
        """,
        (user_id, purpose, hash, new_email, lifetime),
    )


def use_token(conn: Conn, hash: bytes, purpose: str) -> tuple[int, str | None] | None:
    """Mark a token used and return (user id, new email), in one statement, so two clicks can't
    both win. None if it's unknown, used or expired."""
    row = conn.execute(
        """
        UPDATE auth_tokens SET used_at = now()
        WHERE token_hash = %s AND purpose = %s AND used_at IS NULL AND expires_at > now()
        RETURNING user_id, new_email
        """,
        (hash, purpose),
    ).fetchone()
    return None if row is None else (int(row[0]), row[1])


def emails_last_hour(conn: Conn, user_id: int, template: str) -> int:
    """Counted in the outbox, because old tokens are deleted whenever a new link is made."""
    row = one(
        conn.execute(
            """
            SELECT count(*) FROM email_outbox
            WHERE user_id = %s AND template = %s AND created_at > now() - interval '1 hour'
            """,
            (user_id, template),
        ).fetchone()
    )
    return int(row[0])


# signed-in devices


def list_sessions(conn: Conn, user_id: int) -> list[SessionInfo]:
    with conn.cursor(row_factory=class_row(SessionInfo)) as cur:
        return cur.execute(
            """
            SELECT id, persistent, created_at, last_seen_at, user_agent, host(ip) AS ip
            FROM sessions WHERE user_id = %s AND expires_at > now()
            ORDER BY last_seen_at DESC, id DESC
            """,
            (user_id,),
        ).fetchall()


def delete_user_session(conn: Conn, user_id: int, session_id: int) -> bool:
    cursor = conn.execute(
        "DELETE FROM sessions WHERE id = %s AND user_id = %s", (session_id, user_id)
    )
    return cursor.rowcount == 1

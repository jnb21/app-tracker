"""The SQL for email_outbox (decisions 2, 5 and 11)."""

from psycopg import Connection
from psycopg.rows import TupleRow, class_row
from psycopg.types.json import Jsonb

from app.email.models import OutboxEmail


def insert_email(
    conn: Connection[TupleRow],
    user_id: int,
    template: str,
    to_address: str,
    subject: str,
    params: dict[str, str],
    reminder_id: int | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO email_outbox (user_id, template, to_address, subject, params, reminder_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (user_id, template, to_address, subject, Jsonb(params), reminder_id),
    )


def claim_due_email(conn: Connection[TupleRow]) -> OutboxEmail | None:
    """The oldest due pending email, locked until the caller's transaction ends.

    SKIP LOCKED: a row another worker has already claimed is skipped, not waited for, so two
    workers never send the same email.
    """
    with conn.cursor(row_factory=class_row(OutboxEmail)) as cur:
        return cur.execute(
            """
            SELECT id, template, to_address, subject, params, attempts
            FROM email_outbox
            WHERE status = 'pending' AND next_attempt_at <= now()
            ORDER BY next_attempt_at
            LIMIT 1
            FOR UPDATE SKIP LOCKED
            """
        ).fetchone()


def mark_sent(conn: Connection[TupleRow], email_id: int, message_id: str) -> None:
    """Sent. params is cleared: its one-time links live in the database only until now."""
    conn.execute(
        """
        UPDATE email_outbox
        SET status = 'sent', attempts = attempts + 1, sent_at = now(),
            provider_message_id = %s, params = NULL, last_error = NULL
        WHERE id = %s
        """,
        (message_id, email_id),
    )


def mark_retry(conn: Connection[TupleRow], email_id: int, delay: str, error: str) -> None:
    conn.execute(
        """
        UPDATE email_outbox
        SET attempts = attempts + 1, next_attempt_at = now() + %s::interval,
            last_error = left(%s, 1000)
        WHERE id = %s
        """,
        (delay, error, email_id),
    )


def mark_failed(conn: Connection[TupleRow], email_id: int, error: str) -> None:
    """Failed for good. params is cleared too: it will never be sent, so its links are useless."""
    conn.execute(
        """
        UPDATE email_outbox
        SET status = 'failed', attempts = attempts + 1, params = NULL, last_error = left(%s, 1000)
        WHERE id = %s
        """,
        (error, email_id),
    )


def delete_old_emails(conn: Connection[TupleRow]) -> int:
    """Sent emails after 30 days, failed ones after 90 (data-model.md, section 11)."""
    return conn.execute(
        """
        DELETE FROM email_outbox
        WHERE (status = 'sent' AND sent_at < now() - interval '30 days')
           OR (status = 'failed' AND created_at < now() - interval '90 days')
        """
    ).rowcount

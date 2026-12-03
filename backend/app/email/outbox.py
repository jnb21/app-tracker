"""Queue emails in email_outbox. The email worker sends them (decision 5)."""

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb


def queue_email(
    conn: Connection[TupleRow],
    user_id: int,
    template: str,
    to_address: str,
    subject: str,
    params: dict[str, str],
) -> None:
    """Add an email to the outbox, in the caller's transaction: it is sent only if that commits."""
    conn.execute(
        """
        INSERT INTO email_outbox (user_id, template, to_address, subject, params)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (user_id, template, to_address, subject, Jsonb(params)),
    )

"""Email for other features to use: queue it now, the worker sends it (decision 5)."""

from psycopg import Connection
from psycopg.rows import TupleRow

from app.email import repository


def queue_email(
    conn: Connection[TupleRow],
    user_id: int,
    template: str,
    to_address: str,
    subject: str,
    params: dict[str, str],
) -> None:
    """Add an email to the outbox, in the caller's transaction: it is sent only if that commits."""
    repository.insert_email(conn, user_id, template, to_address, subject, params)

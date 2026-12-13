"""The SQL for email_outbox (decisions 2, 5 and 11)."""

from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb


def insert_email(
    conn: Connection[TupleRow],
    user_id: int,
    template: str,
    to_address: str,
    subject: str,
    params: dict[str, str],
) -> None:
    conn.execute(
        """
        INSERT INTO email_outbox (user_id, template, to_address, subject, params)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (user_id, template, to_address, subject, Jsonb(params)),
    )

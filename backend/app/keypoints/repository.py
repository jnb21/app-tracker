"""The SQL for key points (decisions 2 and 11)."""

from datetime import timedelta

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.db import one
from app.keypoints.models import KeyPoints

Conn = Connection[TupleRow]

COLUMNS = sql.SQL("id, status, requirements, nice_to_have, responsibilities, started_at")


def find(
    conn: Conn, user_id: int, application_id: int, description_hash: bytes
) -> KeyPoints | None:
    query = sql.SQL(
        "SELECT {} FROM key_points "
        "WHERE user_id = %s AND application_id = %s AND description_hash = %s"
    ).format(COLUMNS)
    with conn.cursor(row_factory=class_row(KeyPoints)) as cur:
        return cur.execute(query, (user_id, application_id, description_hash)).fetchone()


def lock_runs(conn: Conn) -> None:
    """One request at a time counts the runs and starts its own, so the limits are exact and a
    description is never read twice. Released when the transaction ends."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('key_points'))")


def count_runs(conn: Conn, user_id: int) -> tuple[int, int]:
    """Runs by this user in the last 24 hours, and by everyone in the last 30 days."""
    row = conn.execute(
        """
        SELECT count(*) FILTER (WHERE user_id = %s AND started_at > now() - interval '24 hours'),
               count(*)
        FROM key_point_runs WHERE started_at > now() - interval '30 days'
        """,
        (user_id,),
    ).fetchone()
    by_user, by_everyone = one(row)
    return int(by_user), int(by_everyone)


def start(conn: Conn, user_id: int, application_id: int, description_hash: bytes) -> KeyPoints:
    """A new run, or another try at one that failed."""
    conn.execute("INSERT INTO key_point_runs (user_id) VALUES (%s)", (user_id,))
    query = sql.SQL(
        """
        INSERT INTO key_points (user_id, application_id, description_hash) VALUES (%s, %s, %s)
        ON CONFLICT (application_id, description_hash)
            DO UPDATE SET status = 'pending', started_at = now()
        RETURNING {}
        """
    ).format(COLUMNS)
    with conn.cursor(row_factory=class_row(KeyPoints)) as cur:
        return one(cur.execute(query, (user_id, application_id, description_hash)).fetchone())


def finish(
    conn: Conn,
    points_id: int,
    status: str,
    requirements: list[str],
    nice_to_have: list[str],
    responsibilities: list[str],
    input_tokens: int,
    output_tokens: int,
) -> None:
    conn.execute(
        """
        UPDATE key_points
        SET status = %s, requirements = %s, nice_to_have = %s, responsibilities = %s,
            input_tokens = %s, output_tokens = %s
        WHERE id = %s
        """,
        (status, requirements, nice_to_have, responsibilities, input_tokens, output_tokens,
         points_id),
    )  # fmt: skip


def delete_replaced(conn: Conn, older_than: timedelta) -> int:
    """Those of a description that has changed since."""
    return conn.execute(
        """
        DELETE FROM key_points old USING key_points newer
        WHERE newer.application_id = old.application_id AND newer.started_at > old.started_at
          AND old.started_at < now() - %s
        """,
        (older_than,),
    ).rowcount


def delete_old_runs(conn: Conn, older_than: timedelta) -> int:
    return conn.execute(
        "DELETE FROM key_point_runs WHERE started_at < now() - %s", (older_than,)
    ).rowcount

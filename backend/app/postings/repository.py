"""The SQL for posting imports (decisions 2 and 11). Reads are scoped to the user. A finished
import never changes: only a pending one can become ready or failed."""

from datetime import timedelta

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.db import one
from app.postings.models import Posting
from app.postings.schemas import ExtractedPosting

Conn = Connection[TupleRow]

COLUMNS = sql.SQL(
    "id, url, status, failure, source, company, role, location, work_mode, job_description, "
    "created_at"
)


def insert_posting(conn: Conn, user_id: int, url: str) -> Posting:
    query = sql.SQL("INSERT INTO postings (user_id, url) VALUES (%s, %s) RETURNING {}")
    with conn.cursor(row_factory=class_row(Posting)) as cur:
        return one(cur.execute(query.format(COLUMNS), (user_id, url)).fetchone())


def find_posting(conn: Conn, user_id: int, posting_id: int) -> Posting | None:
    query = sql.SQL("SELECT {} FROM postings WHERE id = %s AND user_id = %s")
    with conn.cursor(row_factory=class_row(Posting)) as cur:
        return cur.execute(query.format(COLUMNS), (posting_id, user_id)).fetchone()


def count_pending(conn: Conn, user_id: int, younger_than: timedelta) -> int:
    row = conn.execute(
        """
        SELECT count(*) FROM postings
        WHERE user_id = %s AND status = 'pending' AND created_at > now() - %s
        """,
        (user_id, younger_than),
    ).fetchone()
    return int(one(row)[0])


def mark_ready(conn: Conn, posting_id: int, found: ExtractedPosting) -> None:
    conn.execute(
        """
        UPDATE postings
        SET status = 'ready', finished_at = now(), source = %(source)s, company = %(company)s,
            role = %(role)s, location = %(location)s, work_mode = %(work_mode)s,
            job_description = %(job_description)s
        WHERE id = %(id)s AND status = 'pending'
        """,
        {**found.model_dump(), "id": posting_id},
    )


def lock_agent_runs(conn: Conn) -> None:
    """One import at a time counts the runs and starts its own, so the limits are exact. Released
    when the transaction ends."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('posting_agent'))")


def count_agent_runs(conn: Conn, posting_id: int) -> tuple[int, int, str]:
    """Runs by this import's user in the last 24 hours, runs by everyone in the last 30 days, and
    the user's email."""
    row = conn.execute(
        """
        SELECT (SELECT count(*) FROM postings
                WHERE user_id = p.user_id AND agent_started_at > now() - interval '24 hours'),
               (SELECT count(*) FROM postings
                WHERE agent_started_at > now() - interval '30 days'),
               u.email
        FROM postings p JOIN users u ON u.id = p.user_id WHERE p.id = %s
        """,
        (posting_id,),
    ).fetchone()
    by_user, by_everyone, email = one(row)
    return int(by_user), int(by_everyone), str(email)


def start_agent_run(conn: Conn, posting_id: int) -> None:
    conn.execute("UPDATE postings SET agent_started_at = now() WHERE id = %s", (posting_id,))


def record_usage(conn: Conn, posting_id: int, input_tokens: int, output_tokens: int) -> None:
    conn.execute(
        "UPDATE postings SET input_tokens = %s, output_tokens = %s WHERE id = %s",
        (input_tokens, output_tokens, posting_id),
    )


def mark_failed(conn: Conn, posting_id: int, failure: str) -> None:
    conn.execute(
        """
        UPDATE postings SET status = 'failed', finished_at = now(), failure = %s
        WHERE id = %s AND status = 'pending'
        """,
        (failure, posting_id),
    )


def delete_old(conn: Conn, older_than: timedelta) -> int:
    return conn.execute(
        "DELETE FROM postings WHERE created_at < now() - %s", (older_than,)
    ).rowcount

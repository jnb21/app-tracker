"""The SQL for the questions, and for what the chat may look up (decisions 2 and 11). Every query is
limited to one user."""

import re
from datetime import date, timedelta
from uuid import UUID

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.chat.models import FoundApplication, FoundEvent, Move, Question, Source
from app.db import one

Conn = Connection[TupleRow]

COLUMNS = sql.SQL("id, question, status, answer, application_ids, created_at")


# questions


def lock_questions(conn: Conn) -> None:
    """One request at a time counts the questions and adds its own, so the limits are exact."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('chat_questions'))")


def count_questions(conn: Conn, user_id: int, lost_after: timedelta) -> tuple[int, int, int]:
    """By this user: being answered now, and in the last 24 hours. By everyone: in 30 days."""
    row = conn.execute(
        """
        SELECT count(*) FILTER (WHERE user_id = %(user)s AND status = 'pending'
                                  AND created_at > now() - %(lost)s),
               count(*) FILTER (WHERE user_id = %(user)s
                                  AND created_at > now() - interval '24 hours'),
               count(*)
        FROM chat_questions WHERE created_at > now() - interval '30 days'
        """,
        {"user": user_id, "lost": lost_after},
    ).fetchone()
    pending, today, everyone = one(row)
    return int(pending), int(today), int(everyone)


def add_question(conn: Conn, user_id: int, conversation_id: UUID, question: str) -> Question:
    query = sql.SQL(
        "INSERT INTO chat_questions (user_id, conversation_id, question) VALUES (%s, %s, %s) "
        "RETURNING {}"
    ).format(COLUMNS)
    with conn.cursor(row_factory=class_row(Question)) as cur:
        return one(cur.execute(query, (user_id, conversation_id, question)).fetchone())


def conversation(conn: Conn, user_id: int, conversation_id: UUID, limit: int) -> list[Question]:
    """The latest questions, oldest first."""
    query = sql.SQL(
        "SELECT * FROM (SELECT {} FROM chat_questions WHERE user_id = %s AND conversation_id = %s "
        "ORDER BY id DESC LIMIT %s) latest ORDER BY id"
    ).format(COLUMNS)
    with conn.cursor(row_factory=class_row(Question)) as cur:
        return cur.execute(query, (user_id, conversation_id, limit)).fetchall()


def finish(
    conn: Conn,
    question_id: int,
    answer: str | None,
    application_ids: list[int],
    input_tokens: int,
    output_tokens: int,
) -> None:
    conn.execute(
        """
        UPDATE chat_questions
        SET status = %s, answer = %s, application_ids = %s, input_tokens = %s, output_tokens = %s
        WHERE id = %s
        """,
        ("failed" if answer is None else "ready", answer, application_ids, input_tokens,
         output_tokens, question_id),
    )  # fmt: skip


def delete_old(conn: Conn, older_than: timedelta) -> int:
    return conn.execute(
        "DELETE FROM chat_questions WHERE created_at < now() - %s", (older_than,)
    ).rowcount


def sources(conn: Conn, user_id: int, application_ids: list[int]) -> list[Source]:
    with conn.cursor(row_factory=class_row(Source)) as cur:
        return cur.execute(
            "SELECT id, search_id, company, role FROM applications "
            "WHERE user_id = %s AND id = ANY(%s) AND deleted_at IS NULL",
            (user_id, application_ids),
        ).fetchall()


# lookups


def be_read_only(conn: Conn) -> None:
    """Postgres refuses any change until the transaction ends. Must come first in it."""
    conn.execute("SET TRANSACTION READ ONLY")
    conn.execute("SET LOCAL statement_timeout = '5s'")


def containing(text: str) -> str:
    """An ILIKE pattern for text that may itself contain % or _."""
    return "%" + re.sub(r"([\\%_])", r"\\\1", text) + "%"


def mention(term: str) -> tuple[sql.SQL, str]:
    """A condition for a description that mentions the term as a word, and its parameter. Endings
    are ignored ("shift" finds "shifts"), except for names like C++ and C#, which a text search
    would both reduce to "c"."""
    if re.search(r"[+#]", term):
        exact = r"(^|[^[:alnum:]])" + re.escape(term) + r"($|[^[:alnum:]+#])"
        return sql.SQL("a.job_description ~* %s"), exact
    return (
        sql.SQL("to_tsvector('english', a.job_description) @@ phraseto_tsquery('english', %s)"),
        term,
    )


def excerpt(term: str) -> tuple[sql.SQL, str]:
    """The text around the first mentions of the term. Null or without the term if there is none:
    only for descriptions that `mention` found."""
    if re.search(r"[+#]", term):
        around = r"(?i)[^\n]{0,80}" + re.escape(term) + r"[^\n]{0,80}"
        return sql.SQL("substring(a.job_description from %s)"), around
    return (
        sql.SQL(
            "ts_headline('english', a.job_description, phraseto_tsquery('english', %s), "
            '\'StartSel="", StopSel="", MaxFragments=2, MaxWords=25, MinWords=12\')'
        ),
        term,
    )


def find_applications(
    conn: Conn,
    user_id: int,
    time_zone: str,
    *,
    contains: dict[str, str],
    stages: list[str],
    work_mode: str | None,
    applied_from: date | None,
    applied_to: date | None,
    mentions: list[str],
    mentions_all: bool,
    oldest_first: bool = False,
) -> list[FoundApplication]:
    """Every match, by the day applied. `contains` holds texts to find in company, role,
    location or the search's name."""
    columns = {
        "company": sql.SQL("a.company ILIKE %s"),
        "role": sql.SQL("a.role ILIKE %s"),
        "location": sql.SQL("a.location ILIKE %s"),
        "search": sql.SQL("s.name ILIKE %s"),
    }
    conditions: list[sql.Composable] = [sql.SQL("a.user_id = %s AND a.deleted_at IS NULL")]
    values: list[object] = [user_id]

    def add(condition: sql.Composable, value: object) -> None:
        conditions.append(condition)
        values.append(value)

    for name, text in contains.items():
        add(columns[name], containing(text))
    if stages:
        add(sql.SQL("a.stage::text = ANY(%s)"), stages)
    if work_mode:
        add(sql.SQL("a.work_mode = %s"), work_mode)
    if applied_from:
        add(sql.SQL("a.applied_on >= %s"), applied_from)
    if applied_to:
        add(sql.SQL("a.applied_on <= %s"), applied_to)
    if mentions:
        found = [mention(term) for term in mentions]
        joined = sql.SQL(" AND " if mentions_all else " OR ").join(c for c, _ in found)
        conditions.append(sql.SQL("({})").format(joined))
        values += [parameter for _, parameter in found]
    excerpts: list[sql.Composable] = []
    shown: list[object] = []
    for term in mentions:
        (condition, wanted), (around, pattern) = mention(term), excerpt(term)
        excerpts.append(sql.SQL("CASE WHEN {} THEN {} END").format(condition, around))
        shown += [wanted, pattern]
    query = sql.SQL(
        """
        SELECT a.id, a.company, a.role, s.name AS search_name, a.stage,
               (a.stage_changed_at AT TIME ZONE %s)::date AS stage_since, a.applied_on,
               a.location, a.work_mode, a.job_description IS NOT NULL AS has_description,
               array_remove(ARRAY[{excerpts}]::text[], NULL) AS excerpts
        FROM applications a JOIN searches s ON s.id = a.search_id
        WHERE {conditions} ORDER BY {order}
        """
    ).format(
        excerpts=sql.SQL(", ").join(excerpts),
        conditions=sql.SQL(" AND ").join(conditions),
        order=sql.SQL(
            "a.applied_on NULLS LAST, a.id"
            if oldest_first
            else "a.applied_on DESC NULLS FIRST, a.id DESC"
        ),
    )
    with conn.cursor(row_factory=class_row(FoundApplication)) as cur:
        return cur.execute(query, [time_zone, *shown, *values]).fetchall()


def find_events(
    conn: Conn,
    user_id: int,
    time_zone: str,
    first: date | None,
    last: date | None,
    application_id: int | None = None,
) -> list[FoundEvent]:
    with conn.cursor(row_factory=class_row(FoundEvent)) as cur:
        return cur.execute(
            """
            SELECT * FROM (
                SELECT a.id AS application_id, a.company, a.role, e.kind, e.title, e.status,
                       coalesce(e.due_on, (e.starts_at AT TIME ZONE %(tz)s)::date) AS day,
                       to_char(e.starts_at AT TIME ZONE %(tz)s, 'HH24:MI') AS time
                FROM events e JOIN applications a ON a.id = e.application_id
                WHERE a.user_id = %(user)s AND a.deleted_at IS NULL
                  AND (%(application)s::bigint IS NULL OR a.id = %(application)s)
            ) found
            WHERE (%(first)s::date IS NULL OR day >= %(first)s)
              AND (%(last)s::date IS NULL OR day <= %(last)s)
            ORDER BY day, time NULLS FIRST LIMIT 100
            """,
            {"tz": time_zone, "user": user_id, "application": application_id, "first": first,
             "last": last},
        ).fetchall()  # fmt: skip


def moves(conn: Conn, user_id: int, application_id: int) -> list[Move]:
    with conn.cursor(row_factory=class_row(Move)) as cur:
        return cur.execute(
            """
            SELECT c.happened_on, c.to_stage
            FROM stage_changes c JOIN applications a ON a.id = c.application_id
            WHERE a.user_id = %s AND a.id = %s AND a.deleted_at IS NULL ORDER BY c.id
            """,
            (user_id, application_id),
        ).fetchall()

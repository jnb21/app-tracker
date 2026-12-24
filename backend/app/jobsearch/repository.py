"""The SQL for searching job descriptions (decisions 2 and 11)."""

from datetime import datetime

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.jobsearch.models import Passage, Source

Conn = Connection[TupleRow]


def vector(numbers: list[float]) -> str:
    """How pgvector reads a vector, e.g. [0.1,0.2]."""
    return f"[{','.join(map(repr, numbers))}]"


# indexing (the worker)


def next_changed(conn: Conn) -> Source | None:
    """An application saved since it was last indexed. Any change counts: the service then checks
    whether the text itself is different."""
    query = """
        SELECT a.id AS application_id, a.user_id, a.job_description, a.updated_at, i.source_hash
        FROM applications a LEFT JOIN job_indexes i ON i.application_id = a.id
        WHERE a.deleted_at IS NULL
          AND (i.source_updated_at IS NULL AND a.job_description IS NOT NULL
               OR i.source_updated_at < a.updated_at)
        ORDER BY a.updated_at DESC LIMIT 1
    """
    with conn.cursor(row_factory=class_row(Source)) as cur:
        return cur.execute(query).fetchone()


def save_index(conn: Conn, application_id: int, source_hash: bytes, updated_at: datetime) -> bool:
    """False if the application is gone since it was read."""
    return bool(
        conn.execute(
            """
            INSERT INTO job_indexes (application_id, source_hash, source_updated_at)
            SELECT id, %s, %s FROM applications WHERE id = %s
            ON CONFLICT (application_id) DO UPDATE
                SET source_hash = excluded.source_hash,
                    source_updated_at = excluded.source_updated_at
            """,
            (source_hash, updated_at, application_id),
        ).rowcount
    )


def replace_chunks(conn: Conn, application_id: int, user_id: int, chunks: list[str]) -> None:
    conn.execute("DELETE FROM job_chunks WHERE application_id = %s", (application_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO job_chunks (application_id, user_id, position, content) "
            "VALUES (%s, %s, %s, %s)",
            [(application_id, user_id, n, chunk) for n, chunk in enumerate(chunks)],
        )


def without_embedding(conn: Conn, limit: int) -> list[Passage]:
    query = """
        SELECT c.id AS chunk_id, a.id AS application_id, a.company, a.role, a.stage, c.content
        FROM job_chunks c JOIN applications a ON a.id = c.application_id
        WHERE c.embedding IS NULL ORDER BY c.id LIMIT %s
    """
    with conn.cursor(row_factory=class_row(Passage)) as cur:
        return cur.execute(query, (limit,)).fetchall()


def set_embeddings(conn: Conn, embeddings: list[tuple[int, list[float]]]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "UPDATE job_chunks SET embedding = %s::vector WHERE id = %s",
            [(vector(numbers), chunk_id) for chunk_id, numbers in embeddings],
        )


# searching: every query is limited to one user, and never sees the trash

MINE = sql.SQL(
    """
    WITH mine AS (
        SELECT c.id AS chunk_id, a.id AS application_id, a.company, a.role, a.stage,
               c.content, c.words, c.embedding
        FROM job_chunks c JOIN applications a ON a.id = c.application_id
        WHERE c.user_id = %(user)s AND a.user_id = %(user)s AND a.deleted_at IS NULL
          AND (%(search)s::bigint IS NULL OR a.search_id = %(search)s)
    )
    """
)


def nearest(
    conn: Conn, user_id: int, search_id: int | None, embedding: list[float], limit: int
) -> list[Passage]:
    """By meaning. Every passage of the user is compared: at a few thousand that's quick and exact,
    where an approximate index could miss some."""
    query = MINE + sql.SQL(
        """
        SELECT chunk_id, application_id, company, role, stage, content FROM mine
        WHERE embedding IS NOT NULL
        ORDER BY embedding <=> %(vector)s::vector, chunk_id LIMIT %(limit)s
        """
    )
    values = {"user": user_id, "search": search_id, "limit": limit, "vector": vector(embedding)}
    with conn.cursor(row_factory=class_row(Passage)) as cur:
        return cur.execute(query, values).fetchall()


def with_words(
    conn: Conn, user_id: int, search_id: int | None, text: str, limit: int, *, every: bool
) -> list[Passage]:
    """By exact words, whatever their ending: passages with `every` word of the text, or with any.
    A word counts for more when few passages have it: "SageMaker" says much more than "work".
    Passages far below the best one are left out."""
    query = MINE + sql.SQL(
        """
        , terms AS (
            SELECT plainto_tsquery('simple', term) AS term
            FROM unnest(tsvector_to_array(to_tsvector('english', %(text)s))) term
        ), weights AS (
            SELECT term, ln(1 + (SELECT count(*) FROM mine)::float / count(*)) AS weight
            FROM terms JOIN mine ON words @@ term GROUP BY term
        ), scores AS (
            SELECT chunk_id, sum(weight) AS score, count(*) AS found
            FROM mine JOIN weights ON words @@ term GROUP BY chunk_id
        )
        SELECT chunk_id, application_id, company, role, stage, content
        FROM mine JOIN scores USING (chunk_id)
        WHERE score >= 0.5 * (SELECT max(score) FROM scores)
          AND (NOT %(every)s OR found = (SELECT count(*) FROM terms))
        ORDER BY score DESC, chunk_id LIMIT %(limit)s
        """
    )
    values = {
        "user": user_id, "search": search_id, "limit": limit, "text": text, "every": every,
    }  # fmt: skip
    with conn.cursor(row_factory=class_row(Passage)) as cur:
        return cur.execute(query, values).fetchall()

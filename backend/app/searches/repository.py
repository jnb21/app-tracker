"""The SQL for searches (decisions 2 and 11). Every query is scoped to its user."""

from psycopg import Connection
from psycopg.rows import TupleRow, class_row

from app.db import one
from app.searches.models import Search

Conn = Connection[TupleRow]


def list_searches(conn: Conn, user_id: int, include_archived: bool) -> list[Search]:
    """Newest term first: by year, then fall > summer > winter. Full-time searches (no term,
    later) come first."""
    with conn.cursor(row_factory=class_row(Search)) as cur:
        return cur.execute(
            """
            SELECT id, kind, name, term_season, term_year, archived_at, created_at
            FROM searches
            WHERE user_id = %s AND (%s OR archived_at IS NULL)
            ORDER BY term_year DESC NULLS FIRST,
                     CASE term_season WHEN 'fall' THEN 3 WHEN 'summer' THEN 2 ELSE 1 END DESC,
                     created_at DESC
            """,
            (user_id, include_archived),
        ).fetchall()


def find_search(conn: Conn, user_id: int, search_id: int) -> Search | None:
    with conn.cursor(row_factory=class_row(Search)) as cur:
        return cur.execute(
            """
            SELECT id, kind, name, term_season, term_year, archived_at, created_at
            FROM searches WHERE id = %s AND user_id = %s
            """,
            (search_id, user_id),
        ).fetchone()


def create_internship_search(
    conn: Conn, user_id: int, name: str, term_season: str, term_year: int
) -> Search:
    """Raises UniqueViolation if the user already has a search for this term."""
    with conn.cursor(row_factory=class_row(Search)) as cur:
        return one(
            cur.execute(
                """
                INSERT INTO searches (user_id, kind, name, term_season, term_year)
                VALUES (%s, 'internship', %s, %s, %s)
                RETURNING id, kind, name, term_season, term_year, archived_at, created_at
                """,
                (user_id, name, term_season, term_year),
            ).fetchone()
        )


def update_search(
    conn: Conn, user_id: int, search_id: int, name: str | None, archived: bool | None
) -> Search | None:
    """None leaves a field as it is. Returns None if the search isn't this user's."""
    with conn.cursor(row_factory=class_row(Search)) as cur:
        return cur.execute(
            """
            UPDATE searches SET
                name = coalesce(%(name)s::text, name),
                archived_at = CASE
                    WHEN %(archived)s::boolean IS NULL THEN archived_at
                    WHEN %(archived)s::boolean THEN coalesce(archived_at, now())
                    ELSE NULL
                END,
                updated_at = now()
            WHERE id = %(id)s AND user_id = %(user_id)s
            RETURNING id, kind, name, term_season, term_year, archived_at, created_at
            """,
            {"name": name, "archived": archived, "id": search_id, "user_id": user_id},
        ).fetchone()


def delete_search(conn: Conn, user_id: int, search_id: int) -> bool:
    """False if the search isn't this user's. Raises ForeignKeyViolation if it has applications:
    the foreign key from applications refuses it (data-model.md, section 5)."""
    cursor = conn.execute(
        "DELETE FROM searches WHERE id = %s AND user_id = %s", (search_id, user_id)
    )
    return cursor.rowcount == 1

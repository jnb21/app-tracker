"""The SQL for notes (decisions 2 and 11). A note belongs to an application: routes that get only
a note id check ownership with a join to applications in the same statement (data-model §8)."""

from psycopg import Connection
from psycopg.rows import TupleRow, class_row

from app.db import one
from app.notes.models import Note

Conn = Connection[TupleRow]


def list_notes(conn: Conn, application_id: int) -> list[Note]:
    """Newest first. The caller has checked the application is the user's."""
    with conn.cursor(row_factory=class_row(Note)) as cur:
        return cur.execute(
            """
            SELECT id, application_id, body, created_at, updated_at FROM notes
            WHERE application_id = %s ORDER BY created_at DESC, id DESC
            """,
            (application_id,),
        ).fetchall()


def insert_note(conn: Conn, application_id: int, body: str) -> Note:
    with conn.cursor(row_factory=class_row(Note)) as cur:
        return one(
            cur.execute(
                """
                INSERT INTO notes (application_id, body) VALUES (%s, %s)
                RETURNING id, application_id, body, created_at, updated_at
                """,
                (application_id, body),
            ).fetchone()
        )


def update_note(conn: Conn, user_id: int, note_id: int, body: str) -> Note | None:
    with conn.cursor(row_factory=class_row(Note)) as cur:
        return cur.execute(
            """
            UPDATE notes n SET body = %s, updated_at = now()
            FROM applications a
            WHERE n.id = %s AND a.id = n.application_id
              AND a.user_id = %s AND a.deleted_at IS NULL
            RETURNING n.id, n.application_id, n.body, n.created_at, n.updated_at
            """,
            (body, note_id, user_id),
        ).fetchone()


def delete_note(conn: Conn, user_id: int, note_id: int) -> bool:
    cursor = conn.execute(
        """
        DELETE FROM notes n USING applications a
        WHERE n.id = %s AND a.id = n.application_id AND a.user_id = %s AND a.deleted_at IS NULL
        """,
        (note_id, user_id),
    )
    return cursor.rowcount == 1

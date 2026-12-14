"""The SQL for applications and their stage history (decisions 2 and 11). Every query is scoped
to its user; deleted (in the trash) rows are only seen by restore and housekeeping."""

from datetime import date

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.applications.models import Application
from app.db import one

Conn = Connection[TupleRow]

COLUMNS = sql.SQL(
    "id, search_id, company, role, location, work_mode, posting_url, job_description, stage, "
    "stage_changed_at, applied_on, created_at, updated_at"
)

# The columns PATCH may change. Names reach SQL only from this list.
EDITABLE = ("company", "role", "location", "work_mode", "posting_url", "job_description",
            "applied_on")  # fmt: skip


def find_duplicate(conn: Conn, search_id: int, company: str, role: str) -> int | None:
    """An application in this search with the same company and role, ignoring case and spaces."""
    row = conn.execute(
        """
        SELECT id FROM applications
        WHERE search_id = %s AND company_key = lower(btrim(%s)) AND role_key = lower(btrim(%s))
          AND deleted_at IS NULL
        LIMIT 1
        """,
        (search_id, company, role),
    ).fetchone()
    return None if row is None else int(row[0])


def insert_application(
    conn: Conn,
    user_id: int,
    search_id: int,
    fields: dict[str, object],
) -> Application:
    names = list(fields)
    query = sql.SQL(
        "INSERT INTO applications (user_id, search_id, {names}) "
        "VALUES (%s, %s, {values}) RETURNING {columns}"
    ).format(
        names=sql.SQL(", ").join(map(sql.Identifier, names)),
        values=sql.SQL(", ").join(sql.Placeholder() * len(names)),
        columns=COLUMNS,
    )
    with conn.cursor(row_factory=class_row(Application)) as cur:
        return one(cur.execute(query, [user_id, search_id, *fields.values()]).fetchone())


def insert_stage_change(
    conn: Conn, application_id: int, from_stage: str | None, to_stage: str, happened_on: date
) -> None:
    conn.execute(
        """
        INSERT INTO stage_changes (application_id, from_stage, to_stage, happened_on)
        VALUES (%s, %s, %s, %s)
        """,
        (application_id, from_stage, to_stage, happened_on),
    )


def find_application(conn: Conn, user_id: int, application_id: int) -> Application | None:
    query = sql.SQL(
        "SELECT {columns} FROM applications WHERE id = %s AND user_id = %s AND deleted_at IS NULL"
    ).format(columns=COLUMNS)
    with conn.cursor(row_factory=class_row(Application)) as cur:
        return cur.execute(query, (application_id, user_id)).fetchone()


def update_application(
    conn: Conn, user_id: int, application_id: int, changes: dict[str, object]
) -> Application | None:
    """Set the given EDITABLE columns. None if the application isn't this user's."""
    if not changes or not set(changes) <= set(EDITABLE):
        raise ValueError(f"can't update {sorted(changes)}: only {EDITABLE}")
    query = sql.SQL(
        "UPDATE applications SET {assignments}, updated_at = now() "
        "WHERE id = %s AND user_id = %s AND deleted_at IS NULL RETURNING {columns}"
    ).format(
        assignments=sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(name)) for name in changes
        ),
        columns=COLUMNS,
    )
    with conn.cursor(row_factory=class_row(Application)) as cur:
        return cur.execute(query, [*changes.values(), application_id, user_id]).fetchone()


def soft_delete(conn: Conn, user_id: int, application_id: int) -> bool:
    cursor = conn.execute(
        """
        UPDATE applications SET deleted_at = now(), updated_at = now()
        WHERE id = %s AND user_id = %s AND deleted_at IS NULL
        """,
        (application_id, user_id),
    )
    return cursor.rowcount == 1


def restore(conn: Conn, user_id: int, application_id: int) -> Application | None:
    """Take an application out of the trash. None if it isn't this user's or isn't deleted."""
    query = sql.SQL(
        "UPDATE applications SET deleted_at = NULL, updated_at = now() "
        "WHERE id = %s AND user_id = %s AND deleted_at IS NOT NULL RETURNING {columns}"
    ).format(columns=COLUMNS)
    with conn.cursor(row_factory=class_row(Application)) as cur:
        return cur.execute(query, (application_id, user_id)).fetchone()


def delete_old_deleted(conn: Conn) -> int:
    """Deleted more than 30 days ago. Notes, events, history and reminders cascade."""
    return conn.execute(
        "DELETE FROM applications WHERE deleted_at < now() - interval '30 days'"
    ).rowcount

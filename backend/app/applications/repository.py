"""The SQL for applications and their stage history (decisions 2 and 11). Every query is scoped
to its user; deleted (in the trash) rows are only seen by restore and housekeeping."""

from datetime import date

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.applications.models import Application, ApplicationSummary, StageChange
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


# How each sort orders the list: the key, its SQL type (to read a cursor back) and the direction.
# The id breaks ties, in the same direction, so every row has one exact place in the order.
# "applied": saved applications (no date) go last, by treating their date as -infinity.
SORTS = {
    "applied": (sql.SQL("coalesce(a.applied_on, '-infinity'::date)"), "date", "DESC"),
    "company": (sql.SQL("a.company_key"), "text", "ASC"),
    "activity": (sql.SQL("a.stage_changed_at"), "timestamptz", "DESC"),
}
# What a cursor stores for each sort: the raw column, so it can be a real Python value.
CURSOR_COLUMNS = {"applied": "applied_on", "company": "company_key", "activity": "stage_changed_at"}


def list_page(
    conn: Conn,
    user_id: int,
    search_id: int,
    *,
    stages: list[str] | None,
    pattern: str | None,
    sort: str,
    after: tuple[object, int] | None,
    limit: int,
) -> list[ApplicationSummary]:
    """One page of the list, in `sort` order, starting after the `after` (value, id) position.

    `pattern` is an ILIKE pattern matched against company, role, location and notes.
    """
    key, key_type, direction = SORTS[sort]
    conditions: list[sql.Composable] = [
        sql.SQL("a.search_id = %(search_id)s AND a.user_id = %(user_id)s AND a.deleted_at IS NULL")
    ]
    if stages:
        conditions.append(sql.SQL("a.stage = ANY(%(stages)s)"))
    if pattern:
        conditions.append(
            sql.SQL(
                "(a.company ILIKE %(pattern)s OR a.role ILIKE %(pattern)s"
                " OR a.location ILIKE %(pattern)s"
                " OR EXISTS (SELECT 1 FROM notes n"
                "            WHERE n.application_id = a.id AND n.body ILIKE %(pattern)s))"
            )
        )
    if after is not None:
        # A row comparison: everything after (value, id) in this order. The cursor's value is
        # put through the same key expression as the column (coalesce for "applied").
        after_key = (
            sql.SQL("coalesce(%(after)s::date, '-infinity'::date)")
            if sort == "applied"
            else sql.SQL("%(after)s::{}").format(sql.SQL(key_type))
        )
        conditions.append(
            sql.SQL("({key}, a.id) {op} ({after_key}, %(after_id)s)").format(
                key=key, op=sql.SQL("<" if direction == "DESC" else ">"), after_key=after_key
            )
        )
    query = sql.SQL(
        "SELECT a.id, a.search_id, a.company, a.role, a.location, a.work_mode, a.posting_url,"
        " a.stage, a.stage_changed_at, a.applied_on, a.created_at, a.updated_at,"
        " a.{cursor_column} AS cursor_value"
        " FROM applications a WHERE {conditions}"
        " ORDER BY {key} {direction}, a.id {direction} LIMIT %(limit)s"
    ).format(
        cursor_column=sql.Identifier(CURSOR_COLUMNS[sort]),
        conditions=sql.SQL(" AND ").join(conditions),
        key=key,
        direction=sql.SQL(direction),
    )
    params = {"search_id": search_id, "user_id": user_id, "stages": stages, "pattern": pattern,
              "after": None if after is None else after[0],
              "after_id": None if after is None else after[1], "limit": limit}  # fmt: skip
    with conn.cursor(row_factory=class_row(ApplicationSummary)) as cur:
        return cur.execute(query, params).fetchall()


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


# stages (data-model.md, section 7)


def lock_stages(conn: Conn, user_id: int, application_ids: list[int]) -> dict[int, str]:
    """The current stage of each of the user's live applications among `application_ids`, locked
    until the transaction ends, so two moves of one application can't interleave."""
    rows = conn.execute(
        """
        SELECT id, stage FROM applications
        WHERE id = ANY(%s) AND user_id = %s AND deleted_at IS NULL
        ORDER BY id
        FOR UPDATE
        """,
        (application_ids, user_id),
    ).fetchall()
    return {int(row[0]): str(row[1]) for row in rows}


def set_stage(
    conn: Conn, application_id: int, stage: str, applied_on_if_unset: date | None
) -> None:
    """Move to `stage`. applied_on is filled once when an application leaves "saved", and
    cleared if it goes back to "saved"."""
    conn.execute(
        """
        UPDATE applications SET
            stage = %(stage)s::stage,
            stage_changed_at = now(),
            applied_on = CASE WHEN %(stage)s::text = 'saved' THEN NULL
                              ELSE coalesce(applied_on, %(applied_on)s) END,
            updated_at = now()
        WHERE id = %(id)s
        """,
        {"stage": stage, "applied_on": applied_on_if_unset, "id": application_id},
    )


def history(conn: Conn, user_id: int, application_id: int) -> list[StageChange]:
    """Oldest first. Empty if the application isn't the user's (or is in the trash)."""
    with conn.cursor(row_factory=class_row(StageChange)) as cur:
        return cur.execute(
            """
            SELECT c.id, c.application_id, c.from_stage, c.to_stage, c.happened_on, c.recorded_at
            FROM stage_changes c JOIN applications a ON a.id = c.application_id
            WHERE a.id = %s AND a.user_id = %s AND a.deleted_at IS NULL
            ORDER BY c.happened_on, c.recorded_at, c.id
            """,
            (application_id, user_id),
        ).fetchall()


def latest_change(conn: Conn, application_id: int) -> StageChange | None:
    with conn.cursor(row_factory=class_row(StageChange)) as cur:
        return cur.execute(
            """
            SELECT id, application_id, from_stage, to_stage, happened_on, recorded_at
            FROM stage_changes WHERE application_id = %s
            ORDER BY recorded_at DESC, id DESC LIMIT 1
            """,
            (application_id,),
        ).fetchone()


def undo_change(conn: Conn, change: StageChange) -> None:
    """Delete the move and put the application back where it was. stage_changed_at goes back to
    when the previous move was recorded."""
    if change.from_stage is None:
        raise ValueError("the first history row can't be undone")
    conn.execute("DELETE FROM stage_changes WHERE id = %s", (change.id,))
    conn.execute(
        """
        UPDATE applications SET
            stage = %(stage)s::stage,
            stage_changed_at = coalesce(
                (SELECT max(recorded_at) FROM stage_changes WHERE application_id = %(id)s),
                created_at),
            applied_on = CASE WHEN %(stage)s::text = 'saved' THEN NULL ELSE applied_on END,
            updated_at = now()
        WHERE id = %(id)s
        """,
        {"stage": change.from_stage, "id": change.application_id},
    )


def set_happened_on(
    conn: Conn, user_id: int, change_id: int, happened_on: date
) -> StageChange | None:
    """Correct a move's date. None if the move isn't on one of the user's live applications."""
    with conn.cursor(row_factory=class_row(StageChange)) as cur:
        return cur.execute(
            """
            UPDATE stage_changes c SET happened_on = %s
            FROM applications a
            WHERE c.id = %s AND a.id = c.application_id
              AND a.user_id = %s AND a.deleted_at IS NULL
            RETURNING c.id, c.application_id, c.from_stage, c.to_stage, c.happened_on,
                      c.recorded_at
            """,
            (happened_on, change_id, user_id),
        ).fetchone()


def soft_delete_many(conn: Conn, user_id: int, application_ids: list[int]) -> int:
    return conn.execute(
        """
        UPDATE applications SET deleted_at = now(), updated_at = now()
        WHERE id = ANY(%s) AND user_id = %s AND deleted_at IS NULL
        """,
        (application_ids, user_id),
    ).rowcount


# the summary (counts and "needs attention")


def stage_counts(conn: Conn, user_id: int, search_id: int) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT stage, count(*) FROM applications
        WHERE search_id = %s AND user_id = %s AND deleted_at IS NULL
        GROUP BY stage
        """,
        (search_id, user_id),
    ).fetchall()
    return {str(stage): int(n) for stage, n in rows}


def no_response(
    conn: Conn, user_id: int, search_id: int, days: int, limit: int
) -> list[ApplicationSummary]:
    """Still "applied" with no stage change for `days` days: oldest first."""
    with conn.cursor(row_factory=class_row(ApplicationSummary)) as cur:
        return cur.execute(
            """
            SELECT id, search_id, company, role, location, work_mode, posting_url, stage,
                   stage_changed_at, applied_on, created_at, updated_at,
                   NULL AS cursor_value
            FROM applications
            WHERE search_id = %s AND user_id = %s AND deleted_at IS NULL
              AND stage = 'applied' AND stage_changed_at < now() - make_interval(days => %s)
            ORDER BY stage_changed_at, id
            LIMIT %s
            """,
            (search_id, user_id, days, limit),
        ).fetchall()

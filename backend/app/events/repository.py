"""The SQL for events and reminders (decisions 2 and 11). Events have no user_id: ownership is
checked with a join to applications in the same statement (data-model.md, section 9)."""

from datetime import date, datetime

from psycopg import Connection, sql
from psycopg.rows import TupleRow, class_row

from app.db import one
from app.events.models import DueReminder, Event, Reminder, UpcomingEvent

Conn = Connection[TupleRow]

EVENT_COLUMNS = sql.SQL(
    "e.id, e.application_id, e.kind, e.title, e.starts_at, e.due_on, e.link, e.status, "
    "e.created_at, e.updated_at"
)
EDITABLE = ("kind", "title", "starts_at", "due_on", "link", "status")


def insert_event(conn: Conn, application_id: int, fields: dict[str, object]) -> Event:
    names = list(fields)
    query = sql.SQL(
        "INSERT INTO events AS e (application_id, {names}) VALUES (%s, {values}) RETURNING {cols}"
    ).format(
        names=sql.SQL(", ").join(map(sql.Identifier, names)),
        values=sql.SQL(", ").join(sql.Placeholder() * len(names)),
        cols=EVENT_COLUMNS,
    )
    with conn.cursor(row_factory=class_row(Event)) as cur:
        return one(cur.execute(query, [application_id, *fields.values()]).fetchone())


def find_event(conn: Conn, user_id: int, event_id: int) -> Event | None:
    """The event, locked for the transaction, if it's on one of the user's live applications."""
    query = sql.SQL(
        "SELECT {cols} FROM events e JOIN applications a ON a.id = e.application_id "
        "WHERE e.id = %s AND a.user_id = %s AND a.deleted_at IS NULL FOR UPDATE OF e"
    ).format(cols=EVENT_COLUMNS)
    with conn.cursor(row_factory=class_row(Event)) as cur:
        return cur.execute(query, (event_id, user_id)).fetchone()


def list_events(conn: Conn, application_id: int) -> list[Event]:
    """Soonest first. The caller has checked the application is the user's."""
    query = sql.SQL(
        "SELECT {cols} FROM events e WHERE e.application_id = %s "
        "ORDER BY coalesce(e.starts_at::date, e.due_on), e.starts_at NULLS FIRST, e.id"
    ).format(cols=EVENT_COLUMNS)
    with conn.cursor(row_factory=class_row(Event)) as cur:
        return cur.execute(query, (application_id,)).fetchall()


def update_event(conn: Conn, event_id: int, changes: dict[str, object]) -> Event:
    if not changes or not set(changes) <= set(EDITABLE):
        raise ValueError(f"can't update {sorted(changes)}: only {EDITABLE}")
    query = sql.SQL(
        "UPDATE events AS e SET {assignments}, updated_at = now() WHERE e.id = %s RETURNING {cols}"
    ).format(
        assignments=sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(name)) for name in changes
        ),
        cols=EVENT_COLUMNS,
    )
    with conn.cursor(row_factory=class_row(Event)) as cur:
        return one(cur.execute(query, [*changes.values(), event_id]).fetchone())


def delete_event(conn: Conn, user_id: int, event_id: int) -> bool:
    """Its reminders cascade."""
    cursor = conn.execute(
        """
        DELETE FROM events e USING applications a
        WHERE e.id = %s AND a.id = e.application_id AND a.user_id = %s AND a.deleted_at IS NULL
        """,
        (event_id, user_id),
    )
    return cursor.rowcount == 1


# reminders


def replace_reminders(conn: Conn, event: Event, plans: list[tuple[str, datetime]]) -> None:
    """Replace the event's reminders with `plans`. Sent ones (queued) are kept, and a kind that
    was already sent isn't planned again (one email per kind per event)."""
    conn.execute("DELETE FROM reminders WHERE event_id = %s AND status <> 'queued'", (event.id,))
    for kind, send_at in plans:
        conn.execute(
            """
            INSERT INTO reminders (application_id, event_id, kind, send_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (event_id, kind) DO NOTHING
            """,
            (event.application_id, event.id, kind, send_at),
        )


def cancel_pending_reminders(conn: Conn, event_id: int) -> None:
    conn.execute(
        """
        UPDATE reminders SET status = 'cancelled', updated_at = now()
        WHERE event_id = %s AND status = 'pending'
        """,
        (event_id,),
    )


def reminders_of(conn: Conn, event_ids: list[int]) -> list[Reminder]:
    with conn.cursor(row_factory=class_row(Reminder)) as cur:
        return cur.execute(
            """
            SELECT id, event_id, kind, send_at, status FROM reminders
            WHERE event_id = ANY(%s) ORDER BY send_at
            """,
            (event_ids,),
        ).fetchall()


def upcoming(
    conn: Conn,
    user_id: int,
    search_id: int,
    until: datetime,
    today: date,
    last_day: date,
    time_zone: str,
) -> list[UpcomingEvent]:
    """Scheduled events from now to `until` (timed) or from `today` to `last_day` (all-day), on
    the search's live applications. All-day events sort at 8:00 local on their day."""
    with conn.cursor(row_factory=class_row(UpcomingEvent)) as cur:
        return cur.execute(
            """
            SELECT e.id, e.application_id, a.company, a.role, e.kind, e.title, e.starts_at,
                   e.due_on, e.link
            FROM events e JOIN applications a ON a.id = e.application_id
            WHERE a.search_id = %(search_id)s AND a.user_id = %(user_id)s
              AND a.deleted_at IS NULL AND e.status = 'scheduled'
              AND (e.starts_at BETWEEN now() AND %(until)s
                   OR e.due_on BETWEEN %(today)s AND %(last_day)s)
            ORDER BY coalesce(e.starts_at, (e.due_on + time '08:00') AT TIME ZONE %(tz)s), e.id
            """,
            {
                "search_id": search_id,
                "user_id": user_id,
                "until": until,
                "today": today,
                "last_day": last_day,
                "tz": time_zone,
            },  # fmt: skip
        ).fetchall()


# the worker


def claim_due_reminders(conn: Conn, limit: int) -> list[DueReminder]:
    """Due pending reminders, locked until the transaction ends. SKIP LOCKED: each is claimed by
    exactly one worker (data-model.md, section 10)."""
    with conn.cursor(row_factory=class_row(DueReminder)) as cur:
        return cur.execute(
            """
            SELECT r.id, r.kind, a.user_id, a.company, a.role,
                   a.deleted_at IS NOT NULL AS application_deleted,
                   e.kind AS event_kind, e.title AS event_title, e.starts_at, e.due_on, e.link,
                   e.status AS event_status
            FROM reminders r
            JOIN events e ON e.id = r.event_id
            JOIN applications a ON a.id = r.application_id
            WHERE r.status = 'pending' AND r.send_at <= now()
            ORDER BY r.send_at
            LIMIT %s
            FOR UPDATE OF r SKIP LOCKED
            """,
            (limit,),
        ).fetchall()


def set_reminder_status(conn: Conn, reminder_id: int, status: str) -> None:
    conn.execute(
        "UPDATE reminders SET status = %s, updated_at = now() WHERE id = %s",
        (status, reminder_id),
    )


def scheduled_events_of_user(conn: Conn, user_id: int) -> list[Event]:
    """Every scheduled event on the user's live applications, locked for the transaction."""
    query = sql.SQL(
        "SELECT {cols} FROM events e JOIN applications a ON a.id = e.application_id "
        "WHERE a.user_id = %s AND a.deleted_at IS NULL AND e.status = 'scheduled' "
        "ORDER BY e.id FOR UPDATE OF e"
    ).format(cols=EVENT_COLUMNS)
    with conn.cursor(row_factory=class_row(Event)) as cur:
        return cur.execute(query, (user_id,)).fetchall()


def cancel_pending_reminders_of_user(conn: Conn, user_id: int) -> None:
    conn.execute(
        """
        UPDATE reminders r SET status = 'cancelled', updated_at = now()
        FROM applications a
        WHERE a.id = r.application_id AND a.user_id = %s AND r.status = 'pending'
        """,
        (user_id,),
    )

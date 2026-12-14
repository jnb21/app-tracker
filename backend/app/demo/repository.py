"""All the SQL for the demo account's sample data (decision 2).

The one exception to lld.md rule 4: these rows belong to other features' tables, but they're
dated in the past, which none of those features' services can do. Every query here is limited
to the demo account's own rows (service.py passes its id).
"""

from datetime import date, datetime

from psycopg import Connection
from psycopg.rows import TupleRow

from app.db import one

Conn = Connection[TupleRow]


def count_applications(conn: Conn, user_id: int) -> int:
    row = conn.execute(
        "SELECT count(*) FROM applications WHERE user_id = %s AND deleted_at IS NULL", (user_id,)
    ).fetchone()
    return int(one(row)[0])


def delete_sample_data(conn: Conn, user_id: int) -> None:
    """Applications first (their history, notes, events and reminders go with them), then the
    searches they belonged to."""
    conn.execute("DELETE FROM applications WHERE user_id = %s", (user_id,))
    conn.execute("DELETE FROM searches WHERE user_id = %s", (user_id,))


def insert_search(
    conn: Conn,
    user_id: int,
    season: str,
    year: int,
    created_at: datetime,
    archived_at: datetime | None,
) -> int:
    row = conn.execute(
        """
        INSERT INTO searches (user_id, kind, name, term_season, term_year, archived_at,
                              created_at, updated_at)
        VALUES (%s, 'internship', %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (user_id, f"{season.title()} {year}", season, year, archived_at, created_at, created_at),
    ).fetchone()
    return int(one(row)[0])


def insert_application(
    conn: Conn,
    user_id: int,
    search_id: int,
    *,
    company: str,
    role: str,
    location: str,
    work_mode: str,
    posting_url: str,
    job_description: str | None,
    stage: str,
    stage_changed_at: datetime,
    applied_on: date,
    created_at: datetime,
) -> int:
    row = conn.execute(
        """
        INSERT INTO applications (user_id, search_id, company, role, location, work_mode,
                                  posting_url, job_description, stage, stage_changed_at,
                                  applied_on, created_at, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            user_id,
            search_id,
            company,
            role,
            location,
            work_mode,
            posting_url,
            job_description,
            stage,
            stage_changed_at,
            applied_on,
            created_at,
            stage_changed_at,
        ),
    ).fetchone()
    return int(one(row)[0])


def insert_stage_change(
    conn: Conn,
    application_id: int,
    from_stage: str | None,
    to_stage: str,
    happened_on: date,
    recorded_at: datetime,
) -> None:
    conn.execute(
        """
        INSERT INTO stage_changes (application_id, from_stage, to_stage, happened_on, recorded_at)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (application_id, from_stage, to_stage, happened_on, recorded_at),
    )


def insert_note(conn: Conn, application_id: int, body: str, at: datetime) -> None:
    conn.execute(
        "INSERT INTO notes (application_id, body, created_at, updated_at) VALUES (%s, %s, %s, %s)",
        (application_id, body, at, at),
    )


def insert_event(
    conn: Conn,
    application_id: int,
    kind: str,
    starts_at: datetime | None,
    due_on: date | None,
    created_at: datetime,
) -> int:
    row = conn.execute(
        """
        INSERT INTO events (application_id, kind, starts_at, due_on, created_at, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (application_id, kind, starts_at, due_on, created_at, created_at),
    ).fetchone()
    return int(one(row)[0])


def insert_reminder(
    conn: Conn, application_id: int, event_id: int, kind: str, send_at: datetime
) -> None:
    conn.execute(
        "INSERT INTO reminders (application_id, event_id, kind, send_at) VALUES (%s, %s, %s, %s)",
        (application_id, event_id, kind, send_at),
    )

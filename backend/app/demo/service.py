"""The shared demo account behind "Try the demo account" (README, "Demo account").

At API startup (APPTRACKER_DEMO_ACCOUNT=true), ensure_demo_account() creates the account if it's
missing, repairs it (auth/), and refills its sample data when visitors have deleted most of it.
`uv run python -m app.demo` resets the sample data by hand.

The sample data is the old app's: a search for the coming summer with 40 applications weighted
like a real search, each with a consistent stage history and sometimes notes and a description;
last summer's search, archived, with 8. New here: a few events in the coming week, so the
"Upcoming" panel isn't empty.
"""

import random
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import service as auth_service
from app.demo import repository
from app.demo.sample import (
    COMPANIES,
    DESCRIPTION,
    LOCATIONS,
    NOTES,
    OPEN_PATH,
    ROLES,
    STAGE_WEIGHTS,
)
from app.events import service as events_service

Conn = Connection[TupleRow]

SAMPLE_SIZE = 40
ARCHIVED_SIZE = 8
REFILL_BELOW = 10
UPCOMING_EVENTS = 4
TIME_ZONE = "America/Toronto"  # the demo account's (the users table default)


def ensure_demo_account(conn: Conn) -> bool:
    """Create or repair the account; refill its sample data if fewer than REFILL_BELOW
    applications are left. Returns whether it was refilled."""
    user_id = auth_service.save_demo_user(conn)
    if repository.count_applications(conn, user_id) >= REFILL_BELOW:
        return False
    reset_sample_data(conn, user_id)
    return True


def recruiting_year(now: datetime) -> int:
    """Recruiting runs ahead: from June on, students apply for next summer."""
    return now.year + 1 if now.month >= 6 else now.year


def reset_sample_data(
    conn: Conn, user_id: int, rng: random.Random | None = None, now: datetime | None = None
) -> None:
    """Replace the account's searches and applications with fresh sample data."""
    rng = rng or random.Random()  # noqa: S311  (sample data, not security)
    now = now or datetime.now(UTC)
    year = recruiting_year(now)

    repository.delete_sample_data(conn, user_id)
    current = repository.insert_search(
        conn, user_id, "summer", year, created_at=now - timedelta(days=80), archived_at=None
    )
    last_year = repository.insert_search(
        conn,
        user_id,
        "summer",
        year - 1,
        created_at=now - timedelta(days=440),
        archived_at=now - timedelta(days=270),
    )
    open_applications = [
        add_application(conn, user_id, current, now, rng, extras=True) for _ in range(SAMPLE_SIZE)
    ]
    for _ in range(ARCHIVED_SIZE):
        add_application(conn, user_id, last_year, now - timedelta(days=360), rng, extras=False)
    add_upcoming_events(conn, open_applications, now, rng)


def stage_path(target: str, rng: random.Random) -> list[str]:
    """The stages an application went through to reach `target`, in order."""
    if target in ("rejected", "withdrawn"):
        return [*OPEN_PATH[: rng.choice([1, 1, 2, 2, 3])], target]
    return list(OPEN_PATH[: OPEN_PATH.index(target) + 1])


def add_application(
    conn: Conn, user_id: int, search_id: int, now: datetime, rng: random.Random, *, extras: bool
) -> tuple[int, str]:
    """One application with a consistent history: one stage change per stage walked through,
    each 1 to 6 days after the one before. Returns its id and stage."""
    company = rng.choice(list(COMPANIES))
    role = rng.choice(ROLES)
    location = rng.choice(list(LOCATIONS))
    stage = rng.choices(list(STAGE_WEIGHTS), weights=list(STAGE_WEIGHTS.values()))[0]
    applied_at = now - timedelta(days=rng.randint(1, 75))

    changes: list[tuple[str | None, str, datetime]] = []
    at, previous = applied_at, None
    for step in stage_path(stage, rng):
        if changes:
            at = min(now, at + timedelta(days=rng.randint(1, 6)))
        changes.append((previous, step, at))
        previous = step

    slug = role.lower().replace(" ", "-")
    application_id = repository.insert_application(
        conn,
        user_id,
        search_id,
        company=company,
        role=role,
        location=location,
        work_mode=LOCATIONS[location],
        posting_url=f"https://{COMPANIES[company]}/careers/{slug}",
        job_description=DESCRIPTION if extras and rng.random() < 0.35 else None,
        stage=stage,
        stage_changed_at=at,
        applied_on=applied_at.date(),
        created_at=applied_at,
    )
    for from_stage, to_stage, changed_at in changes:
        repository.insert_stage_change(
            conn, application_id, from_stage, to_stage, changed_at.date(), changed_at
        )
    if extras and rng.random() < 0.25:
        note_at = at
        for body in rng.sample(NOTES, rng.randint(1, 3)):
            note_at = min(now, note_at + timedelta(hours=rng.randint(1, 48)))
            repository.insert_note(conn, application_id, body, note_at)
    return application_id, stage


def add_upcoming_events(
    conn: Conn, applications: list[tuple[int, str]], now: datetime, rng: random.Random
) -> None:
    """Assessments due and interviews in the coming week, with their reminders planned (the
    account's reminder emails are off, so the worker marks them skipped instead of sending)."""
    zone = ZoneInfo(TIME_ZONE)
    today = now.astimezone(zone).date()
    candidates = [a for a in applications if a[1] in ("online_assessment", "interviewing")]
    for application_id, stage in rng.sample(candidates, min(UPCOMING_EVENTS, len(candidates))):
        day = today + timedelta(days=rng.randint(1, 7))
        starts_at: datetime | None = None
        due_on: date | None = None
        if stage == "online_assessment":
            kind, due_on = "online_assessment", day
        else:
            kind = "interview"
            starts_at = datetime.combine(day, time(rng.choice([10, 14])), zone)
        event_id = repository.insert_event(conn, application_id, kind, starts_at, due_on, now)
        for reminder_kind, send_at in events_service.plan_reminders(
            starts_at, due_on, TIME_ZONE, now
        ):
            repository.insert_reminder(conn, application_id, event_id, reminder_kind, send_at)

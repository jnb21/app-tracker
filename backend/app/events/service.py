"""The rules for events and their reminders (data-model.md, sections 9 and 10).

① Plan (here, when an event is saved): reminder times are computed in the user's time zone and
stored, so the worker does no time-zone math. ② Queue (the worker): a due reminder still worth
sending becomes an outbox email. ③ Send: the outbox (email/service.py).
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from psycopg import Connection
from psycopg.rows import TupleRow

from app.applications import service as applications_service
from app.auth import service as auth_service
from app.auth.models import CurrentUser
from app.email.service import queue_email
from app.errors import ApiError
from app.events import repository
from app.events.models import DueReminder, Event, Reminder, UpcomingEvent
from app.events.schemas import CreateEventRequest, UpdateEventRequest
from app.searches import service as searches_service

Conn = Connection[TupleRow]

NOT_FOUND = ApiError(404, "not_found", "This event doesn't exist.")
MORNING = time(8, 0)  # "the morning of" is 8:00 in the user's time zone
REMINDER_BATCH = 50  # reminders the worker claims at once

LABELS = {
    "online_assessment": "Online assessment",
    "interview": "Interview",
    "offer_deadline": "Offer deadline",
    "application_deadline": "Application deadline",
    "other": "Event",
}


# ① planning


def plan_reminders(
    starts_at: datetime | None, due_on: date | None, time_zone: str, now: datetime
) -> list[tuple[str, datetime]]:
    """When to remind, as (kind, moment):
    - a timed event: 48 h before, and 8:00 on its day if that's still before it starts;
    - an all-day event: 8:00 two days before, and 8:00 on the day.
    Moments already past are left out (too soon for that reminder)."""
    zone = ZoneInfo(time_zone)
    if starts_at is not None:
        morning = datetime.combine(starts_at.astimezone(zone).date(), MORNING, zone)
        plans = [("before_48h", starts_at - timedelta(hours=48))]
        if morning < starts_at:
            plans.append(("morning_of", morning))
    elif due_on is not None:
        plans = [
            ("before_48h", datetime.combine(due_on - timedelta(days=2), MORNING, zone)),
            ("morning_of", datetime.combine(due_on, MORNING, zone)),
        ]
    else:
        raise ValueError("an event has starts_at or due_on")
    return [(kind, moment) for kind, moment in plans if moment > now]


def replan(conn: Conn, user: CurrentUser, event: Event) -> None:
    if event.status == "scheduled":
        plans = plan_reminders(event.starts_at, event.due_on, user.time_zone, datetime.now(UTC))
        repository.replace_reminders(conn, event, plans)
    else:
        repository.cancel_pending_reminders(conn, event.id)


def replan_user(conn: Conn, user: CurrentUser) -> None:
    """Recompute every scheduled event's reminders: after a time-zone change, or a restored
    account."""
    for event in repository.scheduled_events_of_user(conn, user.id):
        replan(conn, user, event)


def cancel_user_reminders(conn: Conn, user_id: int) -> None:
    """An account being deleted gets no more reminders."""
    repository.cancel_pending_reminders_of_user(conn, user_id)


# events


def with_reminders(conn: Conn, events: list[Event]) -> list[tuple[Event, list[Reminder]]]:
    reminders = repository.reminders_of(conn, [e.id for e in events])
    return [(e, [r for r in reminders if r.event_id == e.id]) for e in events]


def list_events(
    conn: Conn, user: CurrentUser, application_id: int
) -> list[tuple[Event, list[Reminder]]]:
    applications_service.get_application(conn, user, application_id)  # 404 if not the user's
    return with_reminders(conn, repository.list_events(conn, application_id))


def add_event(
    conn: Conn, user: CurrentUser, application_id: int, body: CreateEventRequest
) -> tuple[Event, list[Reminder]]:
    """The event and its reminders, in one transaction. The stage never changes by itself."""
    applications_service.get_application(conn, user, application_id)
    event = repository.insert_event(conn, application_id, body.model_dump())
    replan(conn, user, event)
    return with_reminders(conn, [event])[0]


def update_event(
    conn: Conn, user: CurrentUser, event_id: int, body: UpdateEventRequest
) -> tuple[Event, list[Reminder]]:
    """Rescheduling, or a status change, replaces or cancels the pending reminders in the same
    transaction. Reminders already sent are kept."""
    event = repository.find_event(conn, user.id, event_id)
    if event is None:
        raise NOT_FOUND
    changes = body.model_dump(include=body.model_fields_set)
    if (
        "kind" in changes
        and changes["kind"] is None
        or "status" in changes
        and not changes["status"]
    ):
        raise ApiError(422, "invalid_input", "kind and status can't be empty.")
    # A new time replaces the other kind of time: timed and all-day are exclusive.
    if changes.get("starts_at") is not None:
        changes["due_on"] = None
    elif changes.get("due_on") is not None:
        changes["starts_at"] = None
    elif "starts_at" in changes or "due_on" in changes:
        raise ApiError(422, "invalid_input", "An event needs a start time or a day.")
    if not changes:
        return with_reminders(conn, [event])[0]

    updated = repository.update_event(conn, event.id, changes)
    if {"starts_at", "due_on", "status"} & changes.keys():
        replan(conn, user, updated)
    return with_reminders(conn, [updated])[0]


def delete_event(conn: Conn, user: CurrentUser, event_id: int) -> None:
    if not repository.delete_event(conn, user.id, event_id):
        raise NOT_FOUND


def upcoming(conn: Conn, user: CurrentUser, search_id: int, days: int) -> list[UpcomingEvent]:
    """The Upcoming panel: scheduled events in the next `days` days, across the search."""
    searches_service.get_search(conn, user.id, search_id)
    now = datetime.now(UTC)
    today = now.astimezone(ZoneInfo(user.time_zone)).date()
    return repository.upcoming(
        conn, user.id, search_id, now + timedelta(days=days), today,
        today + timedelta(days=days), user.time_zone,
    )  # fmt: skip


# ② queuing (run by the worker every few seconds)


def queue_due_reminders(conn: Conn) -> int:
    """Turn due reminders into outbox emails, in one transaction, and return how many were
    claimed. Each is first checked: still worth sending, allowed, and not too late."""
    with conn.transaction():
        due = repository.claim_due_reminders(conn, REMINDER_BATCH)
        for reminder in due:
            repository.set_reminder_status(conn, reminder.id, queue_one(conn, reminder))
    return len(due)


def queue_one(conn: Conn, reminder: DueReminder) -> str:
    """The reminder's new status: queued (its email is in the outbox), cancelled, skipped or
    missed (shown in the app)."""
    if reminder.event_status != "scheduled" or reminder.application_deleted:
        return "cancelled"
    recipient = auth_service.reminder_recipient(conn, reminder.user_id)
    if recipient is None or not recipient.can_receive:
        return "skipped"  # email not confirmed, reminder emails off, or deletion pending
    zone = ZoneInfo(recipient.time_zone)
    now = datetime.now(UTC)
    if (reminder.starts_at is not None and reminder.starts_at <= now) or (
        reminder.due_on is not None and reminder.due_on < now.astimezone(zone).date()
    ):
        return "missed"  # the event already started: too late to remind

    what = reminder.event_title or LABELS[reminder.event_kind]
    when = describe_when(reminder.starts_at, reminder.due_on, recipient.time_zone)
    queue_email(
        conn,
        reminder.user_id,
        "reminder",
        recipient.email,
        f"Reminder: {what} with {reminder.company} {when}"[:200],
        {
            "what": what,
            "company": reminder.company,
            "role": reminder.role,
            "when": when,
            "link_line": f"\nLink: {reminder.link}\n" if reminder.link else "",
        },
        reminder_id=reminder.id,
    )
    return "queued"


def describe_when(starts_at: datetime | None, due_on: date | None, time_zone: str) -> str:
    """ "on Tuesday, January 5 at 2:00 PM (Toronto time)" or "on Thursday, January 7"."""
    if starts_at is not None:
        local = starts_at.astimezone(ZoneInfo(time_zone))
        hour = local.hour % 12 or 12
        city = time_zone.split("/")[-1].replace("_", " ")
        return (
            f"on {local:%A, %B} {local.day} at {hour}:{local:%M} "
            f"{'AM' if local.hour < 12 else 'PM'} ({city} time)"
        )
    if due_on is not None:
        return f"on {due_on:%A, %B} {due_on.day}"
    raise ValueError("an event has starts_at or due_on")

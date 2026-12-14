"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class Event:
    """Exactly one of starts_at (a moment, e.g. an interview) or due_on (a day, e.g. an OA due
    Thursday) is set."""

    id: int
    application_id: int
    kind: str
    title: str | None
    starts_at: datetime | None
    due_on: date | None
    link: str | None
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class Reminder:
    id: int
    event_id: int
    kind: str
    send_at: datetime
    status: str


@dataclass(frozen=True)
class UpcomingEvent:
    """An event in the Upcoming panel, with the application it belongs to."""

    id: int
    application_id: int
    company: str
    role: str
    kind: str
    title: str | None
    starts_at: datetime | None
    due_on: date | None
    link: str | None


@dataclass(frozen=True)
class DueReminder:
    """A due reminder as the worker claims it, with its event and application."""

    id: int
    kind: str
    user_id: int
    company: str
    role: str
    application_deleted: bool
    event_kind: str
    event_title: str | None
    starts_at: datetime | None
    due_on: date | None
    link: str | None
    event_status: str

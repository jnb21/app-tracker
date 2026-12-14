"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CurrentUser:
    """The signed-in user, as every protected route receives it."""

    id: int
    email: str
    display_name: str | None
    mode: str
    time_zone: str  # an IANA name, e.g. America/Toronto: "today" is the user's today
    email_verified_at: datetime | None
    onboarded_at: datetime | None
    session_id: int


@dataclass(frozen=True)
class Account:
    """A user as sign-up and sign-in see it."""

    id: int
    email: str
    password_hash: str
    email_verified_at: datetime | None
    deletion_requested_at: datetime | None


@dataclass(frozen=True)
class ReminderRecipient:
    """What the worker needs to know before emailing a reminder (data-model.md, section 10)."""

    email: str
    time_zone: str
    can_receive: bool  # email confirmed, reminder emails on, no deletion pending

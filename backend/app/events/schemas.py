"""Request and response bodies: the API contract for events and reminders (decision 11)."""

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    StringConstraints,
    model_validator,
)

from app.events.models import Event, Reminder, UpcomingEvent

Kind = Literal["online_assessment", "interview", "offer_deadline", "application_deadline", "other"]
Status = Literal["scheduled", "done", "cancelled"]


def blank_is_none(value: object) -> object:
    return None if isinstance(value, str) and not value.strip() else value


Title = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None,
    BeforeValidator(blank_is_none),
]
Link = Annotated[
    Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=2048, pattern=r"^https?://\S+$")
    ]
    | None,
    BeforeValidator(blank_is_none),
]


class CreateEventRequest(BaseModel):
    """Give starts_at (with its time zone) for a timed event, or due_on for an all-day one."""

    kind: Kind
    title: Title = None
    starts_at: AwareDatetime | None = None
    due_on: date | None = None
    link: Link = None

    @model_validator(mode="after")
    def exactly_one_time(self) -> Self:
        if (self.starts_at is None) == (self.due_on is None):
            raise ValueError("give exactly one of starts_at or due_on")
        return self


class UpdateEventRequest(BaseModel):
    """Only the fields sent change. Sending starts_at or due_on reschedules (and switches between
    timed and all-day); a status of done or cancelled stops its pending reminders."""

    kind: Kind | None = None
    title: Title = None
    starts_at: AwareDatetime | None = None
    due_on: date | None = None
    link: Link = None
    status: Status | None = None

    @model_validator(mode="after")
    def at_most_one_time(self) -> Self:
        if self.starts_at is not None and self.due_on is not None:
            raise ValueError("give starts_at or due_on, not both")
        return self


class ReminderResponse(BaseModel):
    kind: str  # before_48h or morning_of
    send_at: datetime
    status: str  # pending, queued (sent), cancelled, missed, skipped

    @classmethod
    def of(cls, reminder: Reminder) -> Self:
        return cls(kind=reminder.kind, send_at=reminder.send_at, status=reminder.status)


class EventResponse(BaseModel):
    id: int
    application_id: int
    kind: str
    title: str | None
    starts_at: datetime | None
    due_on: date | None
    link: str | None
    status: str
    reminders: list[ReminderResponse]  # empty: too soon for a reminder

    @classmethod
    def of(cls, event: Event, reminders: list[Reminder]) -> Self:
        return cls(
            id=event.id,
            application_id=event.application_id,
            kind=event.kind,
            title=event.title,
            starts_at=event.starts_at,
            due_on=event.due_on,
            link=event.link,
            status=event.status,
            reminders=[ReminderResponse.of(r) for r in reminders],
        )


class UpcomingEventResponse(BaseModel):
    id: int
    application_id: int
    company: str
    role: str
    kind: str
    title: str | None
    starts_at: datetime | None
    due_on: date | None
    link: str | None

    @classmethod
    def of(cls, event: UpcomingEvent) -> Self:
        return cls(**vars(event))

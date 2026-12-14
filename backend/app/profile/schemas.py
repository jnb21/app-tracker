"""Request and response bodies: the API contract for the profile (decision 11)."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

from app.auth.models import SessionInfo
from app.auth.schemas import MeResponse
from app.searches.schemas import SearchResponse, Season


class OnboardingRequest(BaseModel):
    """The welcome survey: which version the user wants, and their first term."""

    mode: Literal["internship", "full_time"]
    term_season: Season
    term_year: int = Field(ge=2016, le=2100)


class OnboardingResponse(BaseModel):
    me: MeResponse
    search: SearchResponse


def blank_is_none(value: object) -> object:
    return None if isinstance(value, str) and not value.strip() else value


class UpdateProfileRequest(BaseModel):
    """Only the fields sent change; null clears the name or the phone."""

    display_name: Annotated[
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None,
        BeforeValidator(blank_is_none),
    ] = None
    # E.164, e.g. +14165551234: the frontend converts what the user types.
    phone: Annotated[
        Annotated[str, StringConstraints(pattern=r"^\+[1-9][0-9]{7,14}$")] | None,
        BeforeValidator(blank_is_none),
    ] = None
    time_zone: str | None = None  # an IANA name, e.g. America/Toronto
    reminder_emails: bool | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ChangeEmailRequest(BaseModel):
    new_email: str
    password: str


class DeleteAccountRequest(BaseModel):
    password: str


class DeletionResponse(BaseModel):
    deletion_due_at: datetime


class SessionResponse(BaseModel):
    id: int
    current: bool  # the device making this request
    persistent: bool
    created_at: datetime
    last_seen_at: datetime
    user_agent: str | None
    ip: str | None

    @classmethod
    def of(cls, session: SessionInfo, current_id: int) -> Self:
        return cls(current=session.id == current_id, **vars(session))

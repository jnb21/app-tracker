"""Request and response bodies: the API contract for accounts and sessions (decision 11)."""

from datetime import datetime, timedelta
from typing import Self

from pydantic import BaseModel

from app.auth.models import CurrentUser
from app.config import DEMO_EMAIL


class MeResponse(BaseModel):
    id: int
    email: str
    display_name: str | None
    phone: str | None
    time_zone: str
    reminder_emails: bool
    mode: str
    email_verified: bool
    onboarded: bool
    # Set during the 7-day grace period: the app shows "restore or sign out" until then.
    deletion_due_at: datetime | None
    # The shared demo account: Settings shows what it can't change.
    is_demo: bool

    @classmethod
    def of(cls, user: CurrentUser) -> Self:
        requested = user.deletion_requested_at
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            phone=user.phone,
            time_zone=user.time_zone,
            reminder_emails=user.reminder_emails,
            mode=user.mode,
            email_verified=user.email_verified_at is not None,
            onboarded=user.onboarded_at is not None,
            deletion_due_at=None if requested is None else requested + timedelta(days=7),
            is_demo=user.email == DEMO_EMAIL,
        )


class MessageResponse(BaseModel):
    message: str


class RegisterRequest(BaseModel):
    email: str
    password: str
    time_zone: str = "America/Toronto"


class VerifyEmailRequest(BaseModel):
    token: str
    keep_signed_in: bool = False


class ResendRequest(BaseModel):
    email: str


class LoginRequest(BaseModel):
    email: str
    password: str
    keep_signed_in: bool = False


class PasswordResetRequest(BaseModel):
    email: str


class PasswordResetConfirm(BaseModel):
    token: str
    password: str


class EmailChangeConfirm(BaseModel):
    token: str

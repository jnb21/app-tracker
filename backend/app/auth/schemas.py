"""Request and response bodies: the API contract for accounts and sessions (decision 11)."""

from typing import Self

from pydantic import BaseModel

from app.auth.models import CurrentUser


class MeResponse(BaseModel):
    id: int
    email: str
    display_name: str | None
    mode: str
    email_verified: bool
    onboarded: bool

    @classmethod
    def of(cls, user: CurrentUser) -> Self:
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            mode=user.mode,
            email_verified=user.email_verified_at is not None,
            onboarded=user.onboarded_at is not None,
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

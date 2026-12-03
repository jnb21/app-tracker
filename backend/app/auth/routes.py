"""Routes for accounts and sessions: sign-up, email confirmation, /me and sign-out."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from psycopg import Connection
from psycopg.rows import TupleRow
from pydantic import BaseModel

from app.auth import accounts
from app.auth.dependencies import current_user
from app.auth.passwords import check_new_password, hash_password
from app.auth.rate_limits import check_signup_limit, client_network, record_signup
from app.auth.sessions import (
    CurrentUser,
    clear_session_cookie,
    create_session,
    delete_session,
    find_user,
    set_session_cookie,
)
from app.config import get_settings
from app.db import get_db, one
from app.email.outbox import queue_email
from app.errors import ApiError

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]


class MeResponse(BaseModel):
    id: int
    email: str
    display_name: str | None
    mode: str
    email_verified: bool
    onboarded: bool


def me_response(user: CurrentUser) -> MeResponse:
    return MeResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        mode=user.mode,
        email_verified=user.email_verified_at is not None,
        onboarded=user.onboarded_at is not None,
    )


@router.get("/me")
def me(user: User) -> MeResponse:
    return me_response(user)


# sign-up (decision 10)


class RegisterRequest(BaseModel):
    email: str
    password: str
    time_zone: str = "America/Toronto"


class RegisterResponse(BaseModel):
    message: str


CHECK_INBOX = "Check your inbox: we've sent you a link to confirm your email."


@router.post("/auth/register", status_code=202)
def register(body: RegisterRequest, request: Request, db: Db) -> RegisterResponse:
    """Always the same answer, whether or not the email has an account (decision 9)."""
    network = client_network(request)
    check_signup_limit(db, network)
    email = accounts.normalize_email(body.email)
    check_new_password(body.password, email)
    time_zone = accounts.check_time_zone(body.time_zone)

    # Hashed on every path, so the response takes as long whether or not the account exists.
    password_hash = hash_password(body.password)
    origin = get_settings().public_origin
    account = accounts.find_account(db, email)

    if account is None or account.email_verified_at is None:
        if account is None:
            user_id = accounts.create_account(db, email, password_hash, time_zone)
        else:
            user_id = account.id
            accounts.replace_unverified_password(db, user_id, password_hash, time_zone)
        token = accounts.new_verify_token(db, user_id)
        queue_email(
            db,
            user_id,
            "verify_email",
            email,
            "Confirm your email for App Tracker",
            {"link": f"{origin}/verify-email?token={token}"},
        )
    else:
        queue_email(
            db,
            account.id,
            "signup_attempt",
            email,
            "Someone tried to create an App Tracker account with your email",
            {"sign_in_link": f"{origin}/sign-in", "reset_link": f"{origin}/forgot-password"},
        )

    record_signup(db, network)
    return RegisterResponse(message=CHECK_INBOX)


class VerifyEmailRequest(BaseModel):
    token: str
    keep_signed_in: bool = False


@router.post("/auth/verify-email")
def verify_email(
    body: VerifyEmailRequest, request: Request, response: Response, db: Db
) -> MeResponse:
    """Confirm the email with the link's token, then sign the user in."""
    user_id = accounts.use_verify_token(db, body.token)
    if user_id is None:
        raise ApiError(
            400, "invalid_link", "This link is invalid or has expired. Request a new one."
        )
    token = create_session(
        db, user_id, body.keep_signed_in, request.headers.get("user-agent"), client_network(request)
    )
    set_session_cookie(response, token, body.keep_signed_in)
    return me_response(one(find_user(db, token)))  # the session was just created


@router.post("/auth/logout", status_code=204)
def logout(user: User, db: Db, response: Response) -> None:
    delete_session(db, user.session_id)
    clear_session_cookie(response)

"""HTTP routes for accounts and sessions. Each one reads the request, calls service.py, and
shapes the response (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import service
from app.auth.cookies import clear_session_cookie, set_session_cookie
from app.auth.dependencies import client_network, current_user
from app.auth.models import CurrentUser
from app.auth.schemas import (
    LoginRequest,
    MeResponse,
    MessageResponse,
    RegisterRequest,
    ResendRequest,
    VerifyEmailRequest,
)
from app.db import get_db

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]


@router.get("/me")
def me(user: User) -> MeResponse:
    return MeResponse.of(user)


@router.post("/auth/register", status_code=202)
def register(body: RegisterRequest, request: Request, db: Db) -> MessageResponse:
    return MessageResponse(message=service.register(db, body, client_network(request)))


@router.post("/auth/verify-email")
def verify_email(
    body: VerifyEmailRequest, request: Request, response: Response, db: Db
) -> MeResponse:
    user, token = service.verify_email(
        db,
        body.token,
        body.keep_signed_in,
        request.headers.get("user-agent"),
        client_network(request),
    )
    set_session_cookie(response, token, body.keep_signed_in)
    return MeResponse.of(user)


@router.post("/auth/verify-email/resend", status_code=202)
def resend_verify_email(body: ResendRequest, db: Db) -> MessageResponse:
    return MessageResponse(message=service.resend_verify_email(db, body.email))


@router.post("/auth/login")
def login(body: LoginRequest, request: Request, response: Response, db: Db) -> MeResponse:
    user, token = service.login(
        db, body, request.headers.get("user-agent"), client_network(request)
    )
    set_session_cookie(response, token, body.keep_signed_in)
    return MeResponse.of(user)


@router.post("/auth/logout", status_code=204)
def logout(user: User, db: Db, response: Response) -> None:
    service.end_session(db, user)
    clear_session_cookie(response)

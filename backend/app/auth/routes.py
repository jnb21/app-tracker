"""Routes for the signed-in user's own session."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from psycopg import Connection
from psycopg.rows import TupleRow
from pydantic import BaseModel

from app.auth.dependencies import current_user
from app.auth.sessions import CurrentUser, clear_session_cookie, delete_session
from app.db import get_db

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


@router.get("/me")
def me(user: User) -> MeResponse:
    return MeResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        mode=user.mode,
        email_verified=user.email_verified_at is not None,
        onboarded=user.onboarded_at is not None,
    )


@router.post("/auth/logout", status_code=204)
def logout(user: User, db: Db, response: Response) -> None:
    delete_session(db, user.session_id)
    clear_session_cookie(response)

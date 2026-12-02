"""Dependencies that guard routes: who is signed in, and where a request comes from."""

from typing import Annotated

from fastapi import Depends, Request
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.sessions import COOKIE_NAME, CurrentUser, extend_if_stale, find_user
from app.config import Settings, get_settings
from app.db import get_db
from app.errors import ApiError

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def check_origin(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> None:
    """Refuse requests that change data unless they come from our own site (CSRF, decision 4).

    Browsers add an Origin header to these requests and scripts can't fake it, so another
    website can't make a signed-in user's browser send them to us.
    """
    if request.method in SAFE_METHODS:
        return
    if request.headers.get("origin") != settings.public_origin:
        raise ApiError(403, "bad_origin", "This request must come from the App Tracker website.")


def current_user(
    request: Request, db: Annotated[Connection[TupleRow], Depends(get_db)]
) -> CurrentUser:
    """The signed-in user, or 401. Every route that touches a user's data depends on this."""
    token = request.cookies.get(COOKIE_NAME)
    user = find_user(db, token) if token else None
    if user is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    extend_if_stale(db, user.session_id)
    return user

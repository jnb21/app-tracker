"""Dependencies that guard routes: where a request comes from, and who is signed in.

They read the HTTP request, so they sit with routes.py; the rules they apply are in service.py.
"""

import ipaddress
from typing import Annotated

from fastapi import Depends, Request
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth import service
from app.auth.cookies import COOKIE_NAME
from app.auth.models import CurrentUser
from app.config import Settings, get_settings
from app.db import get_db
from app.errors import ApiError

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# Not a listening address: the shared bucket for client addresses that can't be read.
UNKNOWN_CLIENT = "0.0.0.0"  # noqa: S104

ALLOWED_DURING_DELETION = {
    ("GET", "/api/me"),
    ("POST", "/api/me/restore"),
    ("POST", "/api/auth/logout"),
}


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
    """The signed-in user, or 401. Every route that touches a user's data depends on this.

    During the 7-day deletion grace period, only "restore or sign out" is possible: any other
    route is 403 deletion_pending (data-model.md, section 1).
    """
    user = service.authenticate(db, request.cookies.get(COOKIE_NAME))
    if (
        user.deletion_requested_at is not None
        and (
            request.method,
            request.url.path,
        )
        not in ALLOWED_DURING_DELETION
    ):
        raise ApiError(
            403, "deletion_pending", "This account is being deleted. Restore it to continue."
        )
    return user


def client_network(request: Request) -> str:
    """The address rate limits count by: the client's IPv4 address, or its IPv6 /64 block.

    One IPv6 user usually controls a whole /64, so counting single addresses would be easy to
    dodge. An address that can't be read falls into one shared bucket.
    """
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return UNKNOWN_CLIENT
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)

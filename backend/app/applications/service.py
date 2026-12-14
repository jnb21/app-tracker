"""The rules for applications (data-model.md, sections 6 and 7).

An application that isn't the user's, or is in the trash, is answered with 404 (hld.md).
"""

import base64
import binascii
import json
from collections.abc import Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

from psycopg import Connection
from psycopg.rows import TupleRow

from app.applications import repository
from app.applications.models import Application, ApplicationSummary
from app.applications.schemas import CreateApplicationRequest, UpdateApplicationRequest
from app.auth.models import CurrentUser
from app.errors import ApiError
from app.searches import service as searches_service

Conn = Connection[TupleRow]

NOT_FOUND = ApiError(404, "not_found", "This application doesn't exist.")


def today(user: CurrentUser) -> date:
    """The user's today, not the server's: late evening in Vancouver is already tomorrow in UTC."""
    return datetime.now(ZoneInfo(user.time_zone)).date()


def create_application(
    conn: Conn, user: CurrentUser, search_id: int, body: CreateApplicationRequest
) -> Application:
    """Insert the application and the first row of its history, in the request's transaction."""
    searches_service.get_search(conn, user.id, search_id)  # 404 if it isn't the user's
    if not body.confirm_duplicate and repository.find_duplicate(
        conn, search_id, body.company, body.role
    ):
        # A warning, never a block: applying twice to the same role can be legitimate.
        raise ApiError(
            409,
            "possible_duplicate",
            f"You already have {body.company}, {body.role} in this search. Save anyway?",
        )

    applied_on = None if body.stage == "saved" else body.applied_on or today(user)
    fields = body.model_dump(exclude={"confirm_duplicate", "applied_on"})
    application = repository.insert_application(
        conn, user.id, search_id, {**fields, "applied_on": applied_on}
    )
    repository.insert_stage_change(
        conn, application.id, None, body.stage, applied_on or today(user)
    )
    return application


# the list (one page at a time)

INVALID_CURSOR = ApiError(
    400, "invalid_cursor", "This page link is no longer valid. Start again from the first page."
)


def list_applications(
    conn: Conn,
    user: CurrentUser,
    search_id: int,
    *,
    stages: Sequence[str] | None,
    query: str | None,
    sort: str,
    cursor: str | None,
    limit: int,
) -> tuple[list[ApplicationSummary], str | None]:
    """One page, and the cursor for the next one (None on the last page)."""
    searches_service.get_search(conn, user.id, search_id)  # 404 if it isn't the user's
    after = decode_cursor(cursor, sort) if cursor else None
    pattern = f"%{escape_like(query)}%" if query else None
    rows = repository.list_page(
        conn,
        user.id,
        search_id,
        stages=list(stages) if stages else None,
        pattern=pattern,
        sort=sort,
        after=after,
        limit=limit + 1,
    )
    # One extra row tells whether there's a next page, without a count(*).
    page, more = rows[:limit], len(rows) > limit
    return page, encode_cursor(sort, page[-1]) if more else None


def escape_like(text: str) -> str:
    """So % and _ typed by the user are matched literally, not as LIKE wildcards."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def encode_cursor(sort: str, row: ApplicationSummary) -> str:
    """An opaque token for "after this row, in this sort". It only holds a position: every page is
    still scoped to the user, so editing a cursor can't reveal anything."""
    value = row.cursor_value
    payload = {
        "sort": sort,
        "value": value.isoformat() if isinstance(value, date | datetime) else value,
        "id": row.id,
    }
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()


def decode_cursor(cursor: str, sort: str) -> tuple[object, int]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        value, row_id = payload["value"], payload["id"]
        valid = (
            payload["sort"] == sort
            and isinstance(row_id, int)
            and (value is None or isinstance(value, str))
        )
        # Parsed here so a tampered value is a 400, not a database error.
        if valid and value is not None and sort == "applied":
            value = date.fromisoformat(value)
        elif valid and value is not None and sort == "activity":
            value = datetime.fromisoformat(value)
    except ValueError, KeyError, TypeError, binascii.Error:
        valid = False
    if not valid:
        raise INVALID_CURSOR
    return value, row_id


# one application


def get_application(conn: Conn, user: CurrentUser, application_id: int) -> Application:
    application = repository.find_application(conn, user.id, application_id)
    if application is None:
        raise NOT_FOUND
    return application


def update_application(
    conn: Conn, user: CurrentUser, application_id: int, body: UpdateApplicationRequest
) -> Application:
    changes = body.model_dump(include=body.model_fields_set)
    if not changes:
        return get_application(conn, user, application_id)
    application = repository.update_application(conn, user.id, application_id, changes)
    if application is None:
        raise NOT_FOUND
    return application


def delete_application(conn: Conn, user: CurrentUser, application_id: int) -> None:
    """Into the trash: restore can undo it for 30 days, then housekeeping removes it."""
    if not repository.soft_delete(conn, user.id, application_id):
        raise NOT_FOUND


def restore_application(conn: Conn, user: CurrentUser, application_id: int) -> Application:
    application = repository.restore(conn, user.id, application_id)
    if application is None:
        raise NOT_FOUND
    return application


# housekeeping (run hourly by the worker)


def delete_expired(conn: Conn) -> dict[str, int]:
    """Empty the trash of what was deleted more than 30 days ago."""
    return {"applications": repository.delete_old_deleted(conn)}

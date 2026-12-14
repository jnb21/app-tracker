"""HTTP routes for events. Each one reads the request, calls service.py, and shapes the response
(decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.db import get_db
from app.events import service
from app.events.schemas import (
    CreateEventRequest,
    EventResponse,
    UpcomingEventResponse,
    UpdateEventRequest,
)

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]
# A bigint: anything larger would make Postgres fail with a 500 instead of a clean 422.
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.get("/applications/{application_id}/events")
def list_events(application_id: Id, user: User, db: Db) -> list[EventResponse]:
    """Soonest first, each with its reminders and their status (missed ones included)."""
    return [EventResponse.of(e, r) for e, r in service.list_events(db, user, application_id)]


@router.post("/applications/{application_id}/events", status_code=201)
def add_event(application_id: Id, body: CreateEventRequest, user: User, db: Db) -> EventResponse:
    """Plans its reminders. An empty reminders list means it's too soon for one."""
    return EventResponse.of(*service.add_event(db, user, application_id, body))


@router.patch("/events/{event_id}")
def update_event(event_id: Id, body: UpdateEventRequest, user: User, db: Db) -> EventResponse:
    """Reschedule, rename, mark done or cancel. Pending reminders follow."""
    return EventResponse.of(*service.update_event(db, user, event_id, body))


@router.delete("/events/{event_id}", status_code=204)
def delete_event(event_id: Id, user: User, db: Db) -> Response:
    service.delete_event(db, user, event_id)
    return Response(status_code=204)


@router.get("/searches/{search_id}/events")
def upcoming(
    search_id: Id, user: User, db: Db, days: Annotated[int, Query(ge=1, le=60)] = 7
) -> list[UpcomingEventResponse]:
    """The Upcoming panel: scheduled events in the next `days` days, across the search."""
    return [UpcomingEventResponse.of(e) for e in service.upcoming(db, user, search_id, days)]

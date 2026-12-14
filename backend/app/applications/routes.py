"""HTTP routes for applications. Each one reads the request, calls service.py, and shapes the
response (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from psycopg import Connection
from psycopg.rows import TupleRow

from app.applications import service
from app.applications.schemas import (
    ApplicationPage,
    ApplicationResponse,
    ApplicationSummaryResponse,
    CreateApplicationRequest,
    Sort,
    Stage,
    UpdateApplicationRequest,
)
from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.db import get_db

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]
# A bigint: anything larger would make Postgres fail with a 500 instead of a clean 422.
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.get("/searches/{search_id}/applications")
def list_applications(
    search_id: Id,
    user: User,
    db: Db,
    stage: Annotated[list[Stage] | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort: Sort = "applied",
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ApplicationPage:
    """One page of the list. stage can repeat (?stage=applied&stage=interviewing). q searches
    company, role, location and notes."""
    rows, next_cursor = service.list_applications(
        db, user, search_id,
        stages=stage, query=(q or "").strip() or None, sort=sort, cursor=cursor, limit=limit,
    )  # fmt: skip
    return ApplicationPage(
        applications=[ApplicationSummaryResponse.of(row) for row in rows], next_cursor=next_cursor
    )


@router.post("/searches/{search_id}/applications", status_code=201)
def create_application(
    search_id: Id, body: CreateApplicationRequest, user: User, db: Db
) -> ApplicationResponse:
    """409 possible_duplicate if the same company and role is already in this search, unless
    confirm_duplicate is true."""
    return ApplicationResponse.of(service.create_application(db, user, search_id, body))


@router.get("/applications/{application_id}")
def get_application(application_id: Id, user: User, db: Db) -> ApplicationResponse:
    return ApplicationResponse.of(service.get_application(db, user, application_id))


@router.patch("/applications/{application_id}")
def update_application(
    application_id: Id, body: UpdateApplicationRequest, user: User, db: Db
) -> ApplicationResponse:
    return ApplicationResponse.of(service.update_application(db, user, application_id, body))


@router.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: Id, user: User, db: Db) -> Response:
    service.delete_application(db, user, application_id)
    return Response(status_code=204)


@router.post("/applications/{application_id}/restore")
def restore_application(application_id: Id, user: User, db: Db) -> ApplicationResponse:
    return ApplicationResponse.of(service.restore_application(db, user, application_id))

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
    BulkRequest,
    BulkResponse,
    CorrectDateRequest,
    CreateApplicationRequest,
    MoveStageRequest,
    Sort,
    Stage,
    StageChangeResponse,
    SummaryResponse,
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


@router.post("/applications/{application_id}/stage")
def move_stage(
    application_id: Id, body: MoveStageRequest, user: User, db: Db
) -> ApplicationResponse:
    """Move to a stage and record it in the history. 409 same_stage if it's already there."""
    return ApplicationResponse.of(
        service.move_stage(db, user, application_id, body.stage, body.happened_on)
    )


@router.post("/applications/{application_id}/stage/undo")
def undo_last_move(application_id: Id, user: User, db: Db) -> ApplicationResponse:
    """Take back the last move, within 10 minutes of it (the Undo toast)."""
    return ApplicationResponse.of(service.undo_last_move(db, user, application_id))


@router.get("/applications/{application_id}/history")
def get_history(application_id: Id, user: User, db: Db) -> list[StageChangeResponse]:
    """The dated stage history, oldest first."""
    return [StageChangeResponse.of(c) for c in service.get_history(db, user, application_id)]


@router.patch("/stage-changes/{change_id}")
def correct_date(
    change_id: Id, body: CorrectDateRequest, user: User, db: Db
) -> StageChangeResponse:
    return StageChangeResponse.of(service.correct_date(db, user, change_id, body.happened_on))


@router.post("/applications/bulk")
def bulk_change(body: BulkRequest, user: User, db: Db) -> BulkResponse:
    """Move or delete several applications in one transaction: all of them, or none."""
    changed = service.bulk_change(db, user, body.ids, body.action, body.stage, body.happened_on)
    return BulkResponse(changed=changed)


@router.get("/searches/{search_id}/summary")
def summary(search_id: Id, user: User, db: Db) -> SummaryResponse:
    """The pipeline cards (a count per stage) and "needs attention": applications still at
    applied after 30 days without a response."""
    counts, stalled = service.summary(db, user, search_id)
    return SummaryResponse(
        total=sum(counts.values()),
        counts=counts,
        no_response=[ApplicationSummaryResponse.of(a) for a in stalled],
    )

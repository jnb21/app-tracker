"""The HTTP route for key points (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.db import get_db
from app.keypoints import service
from app.keypoints.runner import KeyPointsRunner, get_runner
from app.keypoints.schemas import KeyPointsResponse

router = APIRouter(prefix="/api")

# A bigint: anything larger would make Postgres fail with a 500 instead of a clean 422.
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.post("/applications/{application_id}/key-points")
def open_key_points(
    application_id: Id,
    user: Annotated[CurrentUser, Depends(current_user)],
    db: Annotated[Connection[TupleRow], Depends(get_db)],
    runner: Annotated[KeyPointsRunner, Depends(get_runner)],
) -> KeyPointsResponse:
    """The key points of the job description. The first call starts finding them: call again while
    it's pending. Calling twice never starts them twice."""
    points, description = service.open_key_points(
        db, user, application_id, can_read=runner.reader is not None
    )
    if points is not None and description is not None:
        runner.submit(points.id, description)
    return KeyPointsResponse.of(points)

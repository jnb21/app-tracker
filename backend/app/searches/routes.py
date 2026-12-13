"""HTTP routes for searches. Each one reads the request, calls service.py, and shapes the
response (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.db import get_db
from app.searches import service
from app.searches.schemas import CreateSearchRequest, SearchResponse, UpdateSearchRequest

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]
# A bigint: anything larger would make Postgres fail with a 500 instead of a clean 422.
SearchId = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.get("/searches")
def list_searches(user: User, db: Db, archived: bool = False) -> list[SearchResponse]:
    """Newest term first. Archived searches only with ?archived=true."""
    return [SearchResponse.of(s) for s in service.list_searches(db, user.id, archived)]


@router.post("/searches", status_code=201)
def create_search(body: CreateSearchRequest, user: User, db: Db) -> SearchResponse:
    return SearchResponse.of(service.create_search(db, user.id, body))


@router.patch("/searches/{search_id}")
def update_search(
    search_id: SearchId, body: UpdateSearchRequest, user: User, db: Db
) -> SearchResponse:
    return SearchResponse.of(service.update_search(db, user.id, search_id, body))


@router.delete("/searches/{search_id}", status_code=204)
def delete_search(search_id: SearchId, user: User, db: Db) -> Response:
    service.delete_search(db, user.id, search_id)
    return Response(status_code=204)

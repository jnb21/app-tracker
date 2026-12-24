"""The HTTP route for searching job descriptions (decision 11)."""

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request
from psycopg import Connection
from psycopg.rows import TupleRow
from pydantic import StringConstraints

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.db import get_db
from app.embeddings import Embedder
from app.jobsearch import service
from app.jobsearch.schemas import JobSearchResponse

router = APIRouter(prefix="/api")

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]


def get_embedder(request: Request) -> Embedder | None:
    return cast(Embedder | None, request.app.state.embedder)


@router.get("/job-descriptions/search")
def search_job_descriptions(
    q: Annotated[Text, Query()],
    user: Annotated[CurrentUser, Depends(current_user)],
    db: Annotated[Connection[TupleRow], Depends(get_db)],
    embedder: Annotated[Embedder | None, Depends(get_embedder)],
    search_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> JobSearchResponse:
    """The user's applications whose description best matches q, by meaning and by exact words.
    These are the best matches, not all of them: don't count with this."""
    return JobSearchResponse.of(service.search(db, user, q, search_id, embedder))

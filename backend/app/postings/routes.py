"""HTTP routes for autofill. Each one reads the request, calls service.py, and shapes the
response (decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.db import get_db
from app.postings import service
from app.postings.importer import Importer, get_importer
from app.postings.models import Posting
from app.postings.schemas import ImportRequest, PostingResponse

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]
# A bigint: anything larger would make Postgres fail with a 500 instead of a clean 422.
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


def response_of(posting: Posting) -> PostingResponse:
    return PostingResponse.of(
        posting, service.missing_fields(posting), service.description_quality(posting)
    )


@router.post("/postings", status_code=202)
def start_import(
    body: ImportRequest, user: User, db: Db, importer: Annotated[Importer, Depends(get_importer)]
) -> PostingResponse:
    """Start reading a posting link, to fill the "add" form. Ask GET /postings/{id} for the
    result. Signed-in users only, so the fetcher isn't open to the world."""
    posting = service.start_import(db, user, body.url)
    importer.submit(posting.id, posting.url)
    return response_of(posting)


@router.get("/postings/{posting_id}")
def get_import(posting_id: Id, user: User, db: Db) -> PostingResponse:
    return response_of(service.get_import(db, user, posting_id))

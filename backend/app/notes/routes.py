"""HTTP routes for notes. Each one reads the request, calls service.py, and shapes the response
(decision 11)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.dependencies import current_user
from app.auth.models import CurrentUser
from app.db import get_db
from app.notes import service
from app.notes.schemas import NoteRequest, NoteResponse

router = APIRouter(prefix="/api")

Db = Annotated[Connection[TupleRow], Depends(get_db)]
User = Annotated[CurrentUser, Depends(current_user)]
# A bigint: anything larger would make Postgres fail with a 500 instead of a clean 422.
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]


@router.get("/applications/{application_id}/notes")
def list_notes(application_id: Id, user: User, db: Db) -> list[NoteResponse]:
    """Newest first."""
    return [NoteResponse.of(n) for n in service.list_notes(db, user, application_id)]


@router.post("/applications/{application_id}/notes", status_code=201)
def add_note(application_id: Id, body: NoteRequest, user: User, db: Db) -> NoteResponse:
    return NoteResponse.of(service.add_note(db, user, application_id, body.body))


@router.patch("/notes/{note_id}")
def edit_note(note_id: Id, body: NoteRequest, user: User, db: Db) -> NoteResponse:
    return NoteResponse.of(service.edit_note(db, user, note_id, body.body))


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: Id, user: User, db: Db) -> Response:
    service.delete_note(db, user, note_id)
    return Response(status_code=204)

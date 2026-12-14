"""Request and response bodies: the API contract for notes (decision 11)."""

from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, StringConstraints

from app.notes.models import Note

# Plain text: line breaks are kept, so only the ends are trimmed.
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]


class NoteRequest(BaseModel):
    body: Body


class NoteResponse(BaseModel):
    id: int
    application_id: int
    body: str
    edited: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, note: Note) -> Self:
        return cls(
            id=note.id,
            application_id=note.application_id,
            body=note.body,
            edited=note.updated_at > note.created_at,
            created_at=note.created_at,
            updated_at=note.updated_at,
        )

"""Request and response bodies: the API contract for searches (decision 11)."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints

from app.searches.models import Search

Season = Literal["winter", "summer", "fall"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class CreateSearchRequest(BaseModel):
    """An internship term. Full-time searches come later (purpose.md)."""

    term_season: Season
    term_year: int = Field(ge=2016, le=2100)
    name: Name | None = None  # defaults to the term, e.g. "Summer 2027"


class UpdateSearchRequest(BaseModel):
    """Only the fields that are sent change."""

    name: Name | None = None
    archived: bool | None = None


class SearchResponse(BaseModel):
    id: int
    kind: str
    name: str
    term_season: str | None
    term_year: int | None
    archived: bool
    created_at: datetime

    @classmethod
    def of(cls, search: Search) -> Self:
        return cls(
            id=search.id,
            kind=search.kind,
            name=search.name,
            term_season=search.term_season,
            term_year=search.term_year,
            archived=search.archived_at is not None,
            created_at=search.created_at,
        )

"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Search:
    id: int
    kind: str
    name: str
    term_season: str | None
    term_year: int | None
    archived_at: datetime | None
    created_at: datetime

"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Posting:
    """One import of a posting link: pending, then ready (with the fields found) or failed."""

    id: int
    url: str
    status: str
    failure: str | None
    source: str | None
    company: str | None
    role: str | None
    location: str | None
    work_mode: str | None
    job_description: str | None
    created_at: datetime

"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Source:
    """An application whose description may need indexing."""

    application_id: int
    user_id: int
    job_description: str | None
    updated_at: datetime
    source_hash: bytes | None  # what was indexed last; null if never


@dataclass(frozen=True)
class Passage:
    chunk_id: int
    application_id: int
    company: str
    role: str
    stage: str
    content: str

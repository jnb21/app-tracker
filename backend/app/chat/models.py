"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class Question:
    id: int
    question: str
    status: str
    answer: str | None
    application_ids: list[int]
    created_at: datetime


@dataclass(frozen=True)
class Source:
    """An application an answer is about, for its link."""

    id: int
    search_id: int
    company: str
    role: str


@dataclass(frozen=True)
class FoundApplication:
    id: int
    company: str
    role: str
    search_name: str
    stage: str
    stage_since: date
    applied_on: date | None
    location: str | None
    work_mode: str | None
    has_description: bool
    excerpts: list[str]  # where the description mentions the words looked for


@dataclass(frozen=True)
class FoundEvent:
    application_id: int
    company: str
    role: str
    kind: str
    title: str | None
    day: date
    time: str | None  # in the user's time zone; null for an all-day event
    status: str


@dataclass(frozen=True)
class Move:
    happened_on: date
    to_stage: str

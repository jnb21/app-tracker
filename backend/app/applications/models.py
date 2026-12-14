"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class Application:
    id: int
    search_id: int
    company: str
    role: str
    location: str | None
    work_mode: str | None
    posting_url: str | None
    job_description: str | None
    stage: str
    stage_changed_at: datetime
    applied_on: date | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ApplicationSummary:
    """A row of the list: no job description (it can be 50 KB; only the detail view needs it).
    cursor_value is the row's value for the current sort, to continue after it."""

    id: int
    search_id: int
    company: str
    role: str
    location: str | None
    work_mode: str | None
    posting_url: str | None
    stage: str
    stage_changed_at: datetime
    applied_on: date | None
    created_at: datetime
    updated_at: datetime
    cursor_value: date | datetime | str | None


@dataclass(frozen=True)
class StageChange:
    """One move in an application's history (data-model.md, section 7)."""

    id: int
    application_id: int
    from_stage: str | None
    to_stage: str
    happened_on: date
    recorded_at: datetime

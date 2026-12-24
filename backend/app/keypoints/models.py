"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class KeyPoints:
    id: int
    status: str
    requirements: list[str]
    nice_to_have: list[str]
    responsibilities: list[str]
    started_at: datetime

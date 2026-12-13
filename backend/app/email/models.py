"""Rows read from the database, filled by psycopg's class_row (decision 11)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class OutboxEmail:
    """A due outbox email, as the worker claims it."""

    id: int
    template: str
    to_address: str
    subject: str
    params: dict[str, str] | None
    attempts: int

"""The rules for importing a posting link (decision 13; lld.md, "Adding an application")."""

from datetime import UTC, datetime, timedelta
from typing import get_args

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.models import CurrentUser
from app.errors import ApiError
from app.postings import repository
from app.postings.models import Posting
from app.postings.schemas import DescriptionQuality, DetailField, ExtractedPosting

Conn = Connection[TupleRow]

# An import still pending after this was lost, e.g. the API restarted while reading the page.
IMPORT_TIMEOUT = timedelta(minutes=2)
MAX_PENDING = 5  # per user, so one account can't fill the queue for everyone
KEPT_FOR = timedelta(days=30)
# Shorter than this isn't a whole posting: a real one describes the work and the requirements.
FULL_DESCRIPTION_LENGTH = 500


def start_import(conn: Conn, user: CurrentUser, url: str) -> Posting:
    """Record the import as pending. Reading the page happens afterwards (importer.py)."""
    if repository.count_pending(conn, user.id, IMPORT_TIMEOUT) >= MAX_PENDING:
        raise ApiError(
            429,
            "rate_limited",
            "Several links are still being read. Try again in a moment.",
            headers={"Retry-After": "10"},
        )
    posting = repository.insert_posting(conn, user.id, url)
    # Committed here, not at the end of the request: the importer reads this row on another
    # connection, and could otherwise finish before the row exists.
    conn.commit()
    return posting


def get_import(conn: Conn, user: CurrentUser, posting_id: int) -> Posting:
    posting = repository.find_posting(conn, user.id, posting_id)
    if posting is not None and is_lost(posting):
        repository.mark_failed(conn, posting_id, "interrupted")
        posting = repository.find_posting(conn, user.id, posting_id)
    if posting is None:
        raise ApiError(404, "not_found", "This import doesn't exist.")
    return posting


def is_lost(posting: Posting) -> bool:
    return posting.status == "pending" and posting.created_at < datetime.now(UTC) - IMPORT_TIMEOUT


def finish_import(conn: Conn, posting_id: int, found: ExtractedPosting) -> None:
    repository.mark_ready(conn, posting_id, found)


def fail_import(conn: Conn, posting_id: int, failure: str) -> None:
    repository.mark_failed(conn, posting_id, failure)


# what the user still has to fill in. Worked out here from the fields, so it always matches them.


def missing_fields(posting: Posting) -> list[DetailField]:
    if posting.status != "ready":
        return []
    return [name for name in get_args(DetailField) if getattr(posting, name) is None]


def description_quality(posting: Posting) -> DescriptionQuality | None:
    """Page tags only ever hold a teaser written for link previews, whatever its length."""
    if posting.status != "ready":
        return None
    if posting.job_description is None:
        return "missing"
    if posting.source == "page_tags" or len(posting.job_description) < FULL_DESCRIPTION_LENGTH:
        return "summary_only"
    return "full"


# housekeeping (run hourly by the worker)


def delete_expired(conn: Conn) -> dict[str, int]:
    """What the user kept is in the application: an import is only useful for a while."""
    return {"postings": repository.delete_old(conn, KEPT_FOR)}

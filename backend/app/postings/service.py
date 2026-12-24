"""The rules for importing a posting link (decision 13; lld.md, "Adding an application")."""

from datetime import UTC, datetime, timedelta
from typing import get_args

from psycopg import Connection
from psycopg.rows import TupleRow

from app.auth.models import CurrentUser
from app.config import DEMO_EMAIL
from app.errors import ApiError
from app.postings import repository
from app.postings.models import Posting
from app.postings.schemas import DescriptionQuality, DetailField, ExtractedPosting, Failure

Conn = Connection[TupleRow]

# An import still pending after this was lost, e.g. the API restarted while reading the page.
IMPORT_TIMEOUT = timedelta(minutes=3)
MAX_PENDING = 5  # per user, so one account can't fill the queue for everyone
KEPT_FOR = timedelta(days=30)
# Shorter than this isn't a whole posting: a real one describes the work and the requirements.
FULL_DESCRIPTION_LENGTH = 500

# The agent costs money (well under a cent for a usual page), so its runs are limited. Past a
# limit, imports still work without it.
AGENT_RUNS_PER_DAY = 30  # per user
DEMO_AGENT_RUNS_PER_DAY = 10  # its password is public: anyone could spend the credit
AGENT_RUNS_PER_30_DAYS = 1_000  # by everyone together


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


def fail_import(conn: Conn, posting_id: int, failure: Failure) -> None:
    repository.mark_failed(conn, posting_id, failure)


# the agent: when it's worth running, and what's kept from it


def needs_agent(found: ExtractedPosting) -> bool:
    """The page's own data is free and exact: the agent only runs when it isn't enough. A missing
    location alone isn't worth it: many postings don't have one."""
    return (
        found.company is None
        or found.role is None
        or quality_of(found.source, found.job_description) != "full"
    )


def start_agent_run(conn: Conn, posting_id: int) -> bool:
    """Reserve a run, unless a limit is reached. Counted before it starts, so a run that crashes
    still counts: it may have cost something."""
    repository.lock_agent_runs(conn)
    by_user, by_everyone, email = repository.count_agent_runs(conn, posting_id)
    per_day = DEMO_AGENT_RUNS_PER_DAY if email == DEMO_EMAIL else AGENT_RUNS_PER_DAY
    if by_user >= per_day or by_everyone >= AGENT_RUNS_PER_30_DAYS:
        return False
    repository.start_agent_run(conn, posting_id)
    return True


def record_usage(conn: Conn, posting_id: int, input_tokens: int, output_tokens: int) -> None:
    repository.record_usage(conn, posting_id, input_tokens, output_tokens)


def combine(found: ExtractedPosting, read: ExtractedPosting) -> ExtractedPosting:
    """The page's JobPosting wins over the agent, and the agent over the page's tags (whose title
    often has the site's name in it). The description is the longer one, never a teaser if the
    agent found better."""
    first, second = (found, read) if found.source == "job_posting" else (read, found)
    description = max(found, read, key=lambda posting: len(posting.job_description or ""))
    return ExtractedPosting(
        source=description.source,
        company=first.company or second.company,
        role=first.role or second.role,
        location=first.location or second.location,
        work_mode=first.work_mode or second.work_mode,
        job_description=description.job_description,
    )


# what the user still has to fill in. Worked out here from the fields, so it always matches them.


def missing_fields(posting: Posting) -> list[DetailField]:
    if posting.status != "ready":
        return []
    return [name for name in get_args(DetailField) if getattr(posting, name) is None]


def description_quality(posting: Posting) -> DescriptionQuality | None:
    if posting.status != "ready":
        return None
    return quality_of(posting.source, posting.job_description)


def quality_of(source: str | None, description: str | None) -> DescriptionQuality:
    """Page tags only ever hold a teaser written for link previews, whatever its length."""
    if description is None:
        return "missing"
    if source == "page_tags" or len(description) < FULL_DESCRIPTION_LENGTH:
        return "summary_only"
    return "full"


# housekeeping (run hourly by the worker)


def delete_expired(conn: Conn) -> dict[str, int]:
    """What the user kept is in the application: an import is only useful for a while."""
    return {"postings": repository.delete_old(conn, KEPT_FOR)}

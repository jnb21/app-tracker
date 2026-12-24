"""The rules for key points: when they're worth finding, and the limits on what they cost.

They're found the first time an application is opened, not when it's saved: applications from
before this feature get them too, and nothing is spent on those nobody opens."""

import hashlib
from datetime import UTC, datetime, timedelta

from psycopg import Connection
from psycopg.rows import TupleRow

from app.applications import service as applications_service
from app.auth.models import CurrentUser
from app.config import DEMO_EMAIL
from app.keypoints import repository
from app.keypoints.models import KeyPoints
from app.keypoints.reader import Result

Conn = Connection[TupleRow]

MIN_LENGTH = 400  # a shorter description is already its own summary
TIMEOUT = timedelta(minutes=2)  # still pending after this: lost, e.g. the API restarted
RETRY_AFTER = timedelta(hours=1)  # a failed one is tried again when opened after this

RUNS_PER_DAY = 100  # per user. Each costs about a tenth of a cent
DEMO_RUNS_PER_DAY = 20  # its password is public: anyone could spend the credit
RUNS_PER_30_DAYS = 3_000  # by everyone together


def open_key_points(
    conn: Conn, user: CurrentUser, application_id: int, *, can_read: bool
) -> tuple[KeyPoints | None, str | None]:
    """The key points of an application (null if it has none), and the description to read when a
    run was just started. 404 if the application isn't the user's."""
    application = applications_service.get_application(conn, user, application_id)
    description = application.job_description
    if description is None or len(description) < MIN_LENGTH:
        return None, None
    digest = hashlib.sha256(description.encode()).digest()

    points = repository.find(conn, user.id, application_id, digest)
    if points is not None and not is_due(points):
        return points, None
    if not can_read:
        return None, None

    repository.lock_runs(conn)
    points = repository.find(conn, user.id, application_id, digest)  # maybe just started
    if points is not None and not is_due(points):
        return points, None
    by_user, by_everyone = repository.count_runs(conn, user.id)
    per_day = DEMO_RUNS_PER_DAY if user.email == DEMO_EMAIL else RUNS_PER_DAY
    if by_user >= per_day or by_everyone >= RUNS_PER_30_DAYS:
        return None, None
    points = repository.start(conn, user.id, application_id, digest)
    # Committed here, not at the end of the request: the thread that reads the description
    # writes to this row on another connection.
    conn.commit()
    return points, description


def is_due(points: KeyPoints) -> bool:
    """Whether it should be tried again."""
    age = datetime.now(UTC) - points.started_at
    return (points.status == "pending" and age > TIMEOUT) or (
        points.status == "failed" and age > RETRY_AFTER
    )


def finish(conn: Conn, points_id: int, result: Result) -> None:
    quotes = result.quotes
    repository.finish(
        conn,
        points_id,
        "failed" if quotes is None else "ready",
        quotes.requirements if quotes else [],
        quotes.nice_to_have if quotes else [],
        quotes.responsibilities if quotes else [],
        result.input_tokens,
        result.output_tokens,
    )


def delete_expired(conn: Conn) -> dict[str, int]:
    return {
        "key_points": repository.delete_replaced(conn, timedelta(days=30)),
        "key_point_runs": repository.delete_old_runs(conn, timedelta(days=30)),
    }

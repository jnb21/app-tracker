"""Hourly housekeeping: each feature deletes what it no longer needs (data-model.md)."""

import os
import threading
from datetime import UTC, datetime, timedelta

from app.applications import service as applications_service
from app.auth import service as auth_service
from app.config import get_settings
from app.email import service as email_service
from app.email.worker import run
from tests.db_helpers import Conn, add_user, insert
from tests.test_email_sending import FakeSender


def remaining(db: Conn, table: str) -> list[int]:
    return [int(str(row[0])) for row in db.execute(f"SELECT id FROM {table} ORDER BY id")]  # noqa: S608


def ago(**delta: float) -> datetime:
    """A moment in the past, e.g. ago(days=8). Negative values are in the future."""
    return datetime.now(UTC) - timedelta(**delta)


def session(db: Conn, user_id: int, expires_at: datetime) -> int:
    return insert(
        db,
        "sessions",
        user_id=user_id,
        token_hash=os.urandom(32),
        persistent=False,
        expires_at=expires_at,
    )


def token(db: Conn, user_id: int, expires_at: datetime) -> int:
    return insert(
        db,
        "auth_tokens",
        user_id=user_id,
        purpose="verify_email",
        token_hash=os.urandom(32),
        expires_at=expires_at,
    )


def email(
    db: Conn, user_id: int, status: str, created_at: datetime, sent_at: datetime | None
) -> int:
    return insert(
        db,
        "email_outbox",
        user_id=user_id,
        template="verify_email",
        to_address="jordan@uni.ca",
        subject="s",
        status=status,
        created_at=created_at,
        sent_at=sent_at,
    )


# auth


def test_expired_sessions_go_and_live_ones_stay(db: Conn) -> None:
    user = add_user(db)
    session(db, user, expires_at=ago(minutes=1))
    live = session(db, user, expires_at=ago(hours=-1))

    assert auth_service.delete_expired(db)["sessions"] == 1
    assert remaining(db, "sessions") == [live]


def test_tokens_go_7_days_after_expiring(db: Conn) -> None:
    user = add_user(db)
    token(db, user, expires_at=ago(days=8))
    recently_expired = token(db, user, expires_at=ago(days=6))

    assert auth_service.delete_expired(db)["auth_tokens"] == 1
    assert remaining(db, "auth_tokens") == [recently_expired]


def test_rate_limit_events_go_after_24_hours(db: Conn) -> None:
    insert(db, "rate_limit_events", kind="signup", ip="203.0.113.7", created_at=ago(hours=25))
    recent = insert(
        db, "rate_limit_events", kind="signup", ip="203.0.113.7", created_at=ago(hours=23)
    )

    assert auth_service.delete_expired(db)["rate_limit_events"] == 1
    assert remaining(db, "rate_limit_events") == [recent]


# applications


def test_the_old_trash_is_emptied_after_30_days_with_the_history(
    db: Conn,
) -> None:
    user = add_user(db)
    search = insert(db, "searches", user_id=user, kind="internship", name="Summer 2027",
                    term_season="summer", term_year=2027)  # fmt: skip

    def application(deleted_at: datetime | None) -> int:
        app_id = insert(db, "applications", user_id=user, search_id=search, company="Shopify",
                        role="Intern", deleted_at=deleted_at)  # fmt: skip
        insert(db, "stage_changes", application_id=app_id, to_stage="applied",
               happened_on=ago(days=40).date())  # fmt: skip
        return app_id

    application(deleted_at=ago(days=31))
    recently_deleted = application(deleted_at=ago(days=29))
    live = application(deleted_at=None)

    assert applications_service.delete_expired(db) == {"applications": 1}
    assert remaining(db, "applications") == [recently_deleted, live]
    assert len(remaining(db, "stage_changes")) == 2


# email


def test_sent_emails_go_after_30_days_and_failed_after_90(db: Conn) -> None:
    user = add_user(db)
    email(db, user, "sent", created_at=ago(days=31), sent_at=ago(days=31))
    sent_recently = email(db, user, "sent", created_at=ago(days=40), sent_at=ago(days=29))
    email(db, user, "failed", created_at=ago(days=91), sent_at=None)
    failed_recently = email(db, user, "failed", created_at=ago(days=89), sent_at=None)
    pending = email(db, user, "pending", created_at=ago(days=200), sent_at=None)

    assert email_service.delete_expired(db) == {"email_outbox": 2}
    assert remaining(db, "email_outbox") == [sent_recently, failed_recently, pending]


# the worker


def test_the_worker_runs_housekeeping_when_it_starts(committed_db: Conn) -> None:
    user = add_user(committed_db)
    session(committed_db, user, expires_at=ago(minutes=1))
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()

    run(str(get_settings().database_url), FakeSender(), stop)

    assert remaining(committed_db, "sessions") == []

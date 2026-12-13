"""Sending the outbox: one email per transaction, retries, failures (decision 5, data-model §11)."""

from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.config import get_settings
from app.email import repository
from app.email.senders import SendError
from app.email.service import send_due_email
from tests.db_helpers import add_user, insert

Conn = psycopg.Connection[tuple[Any, ...]]

LINK = {"link": "https://testserver/verify-email?token=abc"}


class FakeSender:
    """Records what it's asked to send, or raises `error`."""

    def __init__(self, error: BaseException | None = None) -> None:
        self.error = error
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to_address: str, subject: str, body: str) -> str:
        if self.error is not None:
            raise self.error
        self.sent.append((to_address, subject, body))
        return f"fake-{len(self.sent)}"


def queue(
    db: Conn,
    template: str = "verify_email",
    params: dict[str, str] | None = LINK,
    **columns: object,
) -> int:
    """Put one email in the outbox, for the user jordan@uni.ca (created on first use)."""
    user = db.execute("SELECT id FROM users WHERE email = 'jordan@uni.ca'").fetchone()
    return insert(
        db,
        "email_outbox",
        user_id=user[0] if user else add_user(db),
        template=template,
        to_address="jordan@uni.ca",
        subject="Confirm your email",
        params=None if params is None else Jsonb(params),
        **columns,
    )


def outbox(db: Conn, email_id: int) -> dict[str, Any]:
    cursor = db.execute(
        "SELECT status, attempts, params, last_error, provider_message_id, sent_at, "
        "next_attempt_at - now() AS wait FROM email_outbox WHERE id = %s",
        (email_id,),
    )
    row = cursor.fetchone()
    assert row is not None and cursor.description is not None
    return dict(zip([c.name for c in cursor.description], row, strict=True))


# sending


def test_a_due_email_is_sent_and_its_links_cleared(committed_db: Conn) -> None:
    email_id = queue(committed_db)
    sender = FakeSender()

    assert send_due_email(committed_db, sender) is True

    [(to_address, subject, body)] = sender.sent
    assert (to_address, subject) == ("jordan@uni.ca", "Confirm your email")
    assert LINK["link"] in body
    row = outbox(committed_db, email_id)
    assert (row["status"], row["attempts"], row["params"]) == ("sent", 1, None)
    assert row["provider_message_id"] == "fake-1"
    assert row["sent_at"] is not None


def test_nothing_due_returns_false(committed_db: Conn) -> None:
    queue(committed_db, next_attempt_at="infinity")  # not due yet
    queue(committed_db, status="sent", params=None)  # already done
    sender = FakeSender()

    assert send_due_email(committed_db, sender) is False
    assert sender.sent == []


def test_oldest_due_email_goes_first(committed_db: Conn) -> None:
    newer = queue(committed_db, next_attempt_at="2026-01-02")
    older = queue(committed_db, next_attempt_at="2026-01-01")

    send_due_email(committed_db, FakeSender())

    assert outbox(committed_db, older)["status"] == "sent"
    assert outbox(committed_db, newer)["status"] == "pending"


def test_two_workers_never_claim_the_same_email(committed_db: Conn) -> None:
    first = queue(committed_db)
    second = queue(committed_db)

    url = str(get_settings().database_url)
    with (
        # Without SKIP LOCKED these would wait for the lock: fail fast instead of hanging.
        psycopg.connect(url, autocommit=True, options="-c lock_timeout=2s") as other,
        psycopg.connect(url, options="-c lock_timeout=2s") as third,
        committed_db.transaction(),  # the first claim is held until this block ends
    ):
        claimed = repository.claim_due_email(committed_db)
        assert claimed is not None
        with other.transaction():
            skipped_to = repository.claim_due_email(other)
            assert skipped_to is not None
            assert repository.claim_due_email(third) is None  # both are locked

    assert {claimed.id, skipped_to.id} == {first, second}


# retries and failures


@pytest.mark.parametrize(("attempts_before", "wait_minutes"), [(0, 1), (1, 5), (2, 30), (3, 120)])
def test_a_temporary_error_is_retried_later(
    committed_db: Conn, attempts_before: int, wait_minutes: int
) -> None:
    email_id = queue(committed_db, attempts=attempts_before)

    send_due_email(committed_db, FakeSender(SendError("throttled", permanent=False)))

    row = outbox(committed_db, email_id)
    assert (row["status"], row["attempts"]) == ("pending", attempts_before + 1)
    assert row["last_error"] == "throttled"
    assert row["params"] == LINK  # kept for the retry
    assert abs(row["wait"].total_seconds() - wait_minutes * 60) < 5


def test_the_fifth_failed_attempt_is_final(committed_db: Conn) -> None:
    email_id = queue(committed_db, attempts=4)

    send_due_email(committed_db, FakeSender(SendError("throttled", permanent=False)))

    row = outbox(committed_db, email_id)
    assert (row["status"], row["attempts"], row["params"]) == ("failed", 5, None)


def test_a_permanent_error_fails_at_once(committed_db: Conn) -> None:
    email_id = queue(committed_db)

    send_due_email(committed_db, FakeSender(SendError("address rejected", permanent=True)))

    row = outbox(committed_db, email_id)
    assert (row["status"], row["attempts"], row["params"]) == ("failed", 1, None)
    assert row["last_error"] == "address rejected"


def test_an_email_that_cannot_be_rendered_fails_without_sending(committed_db: Conn) -> None:
    email_id = queue(committed_db, params={})  # verify_email needs "link"
    sender = FakeSender()

    send_due_email(committed_db, sender)

    assert sender.sent == []
    row = outbox(committed_db, email_id)
    assert row["status"] == "failed"
    assert "'link'" in row["last_error"]


def test_a_bug_in_the_sender_counts_as_a_temporary_error(committed_db: Conn) -> None:
    email_id = queue(committed_db)

    send_due_email(committed_db, FakeSender(RuntimeError("boom")))

    row = outbox(committed_db, email_id)
    assert (row["status"], row["attempts"]) == ("pending", 1)
    assert "boom" in row["last_error"]


def test_a_crash_while_sending_leaves_the_email_pending(committed_db: Conn) -> None:
    """The process dying mid-send: the transaction rolls back and nothing is recorded."""
    email_id = queue(committed_db)

    class Crash(BaseException):  # not an Exception, so nothing in send_due_email catches it
        pass

    with pytest.raises(Crash):
        send_due_email(committed_db, FakeSender(Crash()))

    row = outbox(committed_db, email_id)
    assert (row["status"], row["attempts"], row["params"]) == ("pending", 0, LINK)

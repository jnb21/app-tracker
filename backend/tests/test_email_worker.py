"""The worker process: its loop, reconnecting, and stopping cleanly (lld.md section 5)."""

import logging
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app.config import get_settings
from app.email.worker import make_sender, run
from tests.test_email_sending import Conn, FakeSender, queue

BACKEND_DIR = Path(__file__).resolve().parents[1]


class StopAfter(FakeSender):
    """Sends normally, and asks the worker to stop after `count` emails."""

    def __init__(self, count: int, stop: threading.Event) -> None:
        super().__init__()
        self.count = count
        self.stop = stop

    def send(self, to_address: str, subject: str, body: str) -> str:
        message_id = super().send(to_address, subject, body)
        if len(self.sent) == self.count:
            self.stop.set()
        return message_id


def test_the_loop_sends_every_due_email(committed_db: Conn) -> None:
    for _ in range(3):
        queue(committed_db)
    stop = threading.Event()
    sender = StopAfter(3, stop)

    run(str(get_settings().database_url), sender, stop)

    assert len(sender.sent) == 3
    assert committed_db.execute("SELECT DISTINCT status FROM email_outbox").fetchall() == [
        ("sent",)
    ]


def test_a_stop_request_ends_the_loop(committed_db: Conn) -> None:
    queue(committed_db)
    stop = threading.Event()
    stop.set()
    sender = FakeSender()

    run(str(get_settings().database_url), sender, stop)

    assert sender.sent == []


def test_an_unreachable_database_is_retried_not_fatal(caplog: pytest.LogCaptureFixture) -> None:
    stop = threading.Event()
    threading.Timer(0.5, stop.set).start()

    with caplog.at_level(logging.ERROR, logger="app.email.worker"):
        run("postgresql://nobody@127.0.0.1:1/none?connect_timeout=1", FakeSender(), stop)

    assert "Database unavailable" in caplog.text


def test_an_unknown_sender_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown email sender"):
        make_sender("carrier_pigeon", "x@y.z")


def test_the_process_sends_then_stops_cleanly_on_sigterm(committed_db: Conn) -> None:
    """The real `python -m app.email.worker`, stopped the way `docker stop` does."""
    email_id = queue(committed_db)
    process = subprocess.Popen(
        [sys.executable, "-m", "app.email.worker"],
        cwd=BACKEND_DIR,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status = committed_db.execute(
                "SELECT status FROM email_outbox WHERE id = %s", (email_id,)
            ).fetchone()
            if status == ("sent",):
                break
            time.sleep(0.1)
        process.send_signal(signal.SIGTERM)
        _, log = process.communicate(timeout=10)
    finally:
        process.kill()

    assert status == ("sent",)
    assert process.returncode == 0
    assert "Worker stopped" in log

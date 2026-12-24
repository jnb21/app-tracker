"""The worker process (decision 5, lld.md section 5): turns due reminders into emails, sends the
outbox, and cleans up hourly.

Run with `uv run python -m app.email.worker`. Stops cleanly on Ctrl-C or SIGTERM (docker stop):
the email being sent finishes first. On hosts without a separate worker, the API runs the same
loop in a thread instead (BackgroundWorker, APPTRACKER_WORKER_IN_API).
"""

import logging
import signal
import threading
import time
from collections.abc import Callable

import psycopg
from psycopg import Connection
from psycopg.rows import TupleRow

from app.applications import service as applications_service
from app.auth import service as auth_service
from app.config import Settings, get_settings
from app.email import service as email_service
from app.email.senders import ConsoleSender, ResendSender, Sender, SesSender
from app.email.service import send_due_email
from app.events import service as events_service
from app.keypoints import service as key_points_service
from app.postings import service as postings_service

logger = logging.getLogger(__name__)

POLL_SECONDS = 5
HOUSEKEEPING_SECONDS = 60 * 60

# Each feature deletes what it no longer needs (data-model.md, "Housekeeping"). Purging deleted
# accounts is added with that feature (step 9).
CLEANUPS: tuple[Callable[[Connection[TupleRow]], dict[str, int]], ...] = (
    auth_service.delete_expired,
    applications_service.delete_expired,
    email_service.delete_expired,
    postings_service.delete_expired,
    key_points_service.delete_expired,
)


def housekeeping(conn: Connection[TupleRow]) -> None:
    """One transaction per feature, so one failing cleanup doesn't undo the others."""
    for cleanup in CLEANUPS:
        with conn.transaction():
            deleted = cleanup(conn)
        logger.info("Housekeeping deleted %s", ", ".join(f"{n} {t}" for t, n in deleted.items()))


def run(conninfo: str, sender: Sender, stop: threading.Event) -> None:
    """Queue every due reminder and send every due email, then wait POLL_SECONDS, until `stop`
    is set. Housekeeping runs at
    the start and then every HOUSEKEEPING_SECONDS.

    If the database goes away, wait and reconnect. Any other error is a bug and ends the process,
    so it's visible (compose restarts it).
    """
    next_housekeeping = time.monotonic()
    while not stop.is_set():
        try:
            with psycopg.connect(conninfo, autocommit=True) as conn:
                logger.info("Connected to the database")
                while not stop.is_set():
                    if time.monotonic() >= next_housekeeping:
                        housekeeping(conn)
                        next_housekeeping = time.monotonic() + HOUSEKEEPING_SECONDS
                    while (
                        not stop.is_set()
                        and events_service.queue_due_reminders(conn)
                        == events_service.REMINDER_BATCH
                    ):
                        pass
                    while not stop.is_set() and send_due_email(conn, sender):
                        pass
                    stop.wait(POLL_SECONDS)
        except psycopg.OperationalError as e:
            logger.error("Database unavailable, retrying in %s s: %s", POLL_SECONDS, e)
            stop.wait(POLL_SECONDS)


def make_sender(name: str, from_address: str, resend_api_key: str | None = None) -> Sender:
    if name == "console":
        return ConsoleSender()
    if name == "resend" and resend_api_key:
        return ResendSender(from_address, resend_api_key)
    if name == "ses":
        return SesSender(from_address)
    raise ValueError(f"unknown email sender {name!r}, or no key for it")


def sender_from(settings: Settings) -> Sender:
    key = settings.resend_api_key
    return make_sender(
        settings.email_sender, settings.email_from, key.get_secret_value() if key else None
    )


class BackgroundWorker:
    """The worker loop in a thread of the API process. If the loop ever stops on an error, `alive`
    turns false and /api/health answers 503, so the host restarts the API (and the worker)."""

    def __init__(self, conninfo: str, sender: Sender) -> None:
        self.stop_event = threading.Event()
        self.thread = threading.Thread(
            target=self._run, args=(conninfo, sender), name="worker", daemon=True
        )

    def _run(self, conninfo: str, sender: Sender) -> None:
        logger.info("Worker started inside the API")
        try:
            run(conninfo, sender, self.stop_event)
        except Exception:
            logger.exception("The worker stopped on an error")

    @property
    def alive(self) -> bool:
        return self.thread.is_alive()

    def start(self) -> None:
        self.thread.start()

    def stop(self, timeout: float = 30) -> None:
        """Ask the loop to stop, and wait for the email being sent to finish."""
        self.stop_event.set()
        self.thread.join(timeout)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = get_settings()
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())

    logger.info("Worker started (sender: %s)", settings.email_sender)
    run(str(settings.database_url), sender_from(settings), stop)
    logger.info("Worker stopped")


if __name__ == "__main__":
    main()

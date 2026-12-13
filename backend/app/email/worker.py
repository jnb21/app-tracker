"""The worker process (decision 5, lld.md section 5): sends the outbox.

Run with `uv run python -m app.email.worker`. Stops cleanly on Ctrl-C or SIGTERM (docker stop):
the email being sent finishes first.
"""

import logging
import signal
import threading

import psycopg

from app.config import get_settings
from app.email.senders import ConsoleSender, Sender
from app.email.service import send_due_email

logger = logging.getLogger(__name__)

POLL_SECONDS = 5


def run(conninfo: str, sender: Sender, stop: threading.Event) -> None:
    """Send every due email, then wait POLL_SECONDS, until `stop` is set.

    If the database goes away, wait and reconnect. Any other error is a bug and ends the process,
    so it's visible (compose restarts it).
    """
    while not stop.is_set():
        try:
            with psycopg.connect(conninfo, autocommit=True) as conn:
                logger.info("Connected to the database")
                while not stop.is_set():
                    while not stop.is_set() and send_due_email(conn, sender):
                        pass
                    stop.wait(POLL_SECONDS)
        except psycopg.OperationalError as e:
            logger.error("Database unavailable, retrying in %s s: %s", POLL_SECONDS, e)
            stop.wait(POLL_SECONDS)


def make_sender(name: str) -> Sender:
    if name == "console":
        return ConsoleSender()
    raise ValueError(f"unknown email sender {name!r}")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = get_settings()
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())

    logger.info("Worker started (sender: %s)", settings.email_sender)
    run(str(settings.database_url), make_sender(settings.email_sender), stop)
    logger.info("Worker stopped")


if __name__ == "__main__":
    main()

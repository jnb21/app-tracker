"""Email for other features to use: queue it now, the worker sends it (decision 5)."""

import logging
import re
from pathlib import Path
from string import Template

from psycopg import Connection
from psycopg.rows import TupleRow

from app.config import DEMO_EMAIL
from app.email import repository
from app.email.models import OutboxEmail
from app.email.senders import Sender, SendError

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).parent / "templates"

# Template names come from the outbox's CHECK list. Checked again here so a name can never
# reach outside TEMPLATES_DIR.
TEMPLATE_NAME = re.compile(r"[a-z_]+")

# Waits after the 1st to 4th failed attempt. The 5th failure is final (data-model.md, section 11).
RETRY_DELAYS = ("1 minute", "5 minutes", "30 minutes", "2 hours")
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1


def queue_email(
    conn: Connection[TupleRow],
    user_id: int,
    template: str,
    to_address: str,
    subject: str,
    params: dict[str, str],
    reminder_id: int | None = None,
) -> None:
    """Add an email to the outbox, in the caller's transaction: it is sent only if that commits.
    A "reminder" email names its reminder (the database allows one email per reminder).

    Nothing is ever sent to the shared demo account: example.com accepts no mail, and bounces
    would hurt the domain's sending reputation."""
    if to_address == DEMO_EMAIL:
        logger.info("Not emailing the demo account (%s)", template)
        return
    repository.insert_email(conn, user_id, template, to_address, subject, params, reminder_id)


def render_body(template: str, params: dict[str, str]) -> str:
    """The plain-text body of an outbox email: templates/<template>.txt with its $params filled in.

    Raises ValueError for an unknown template or a missing param, so a half-filled email is
    never sent.
    """
    path = TEMPLATES_DIR / f"{template}.txt"
    if not TEMPLATE_NAME.fullmatch(template) or not path.is_file():
        raise ValueError(f"no email template named {template!r}")
    try:
        return Template(path.read_text()).substitute(params)
    except KeyError as e:
        raise ValueError(f"email template {template!r} needs the param {e.args[0]!r}") from e


def send_due_email(conn: Connection[TupleRow], sender: Sender) -> bool:
    """Send the oldest due email, in its own transaction. Returns False when none is due.

    Claim, render, send and record all happen before the commit. If the process dies halfway, the
    transaction rolls back and the email is pending again: sent at least once, never lost.
    `conn` must be in autocommit mode, so this transaction is a real one and not a savepoint.
    """
    with conn.transaction():
        email = repository.claim_due_email(conn)
        if email is None:
            return False
        try:
            body = render_body(email.template, email.params or {})
        except ValueError as e:
            record_failure(conn, email, str(e), permanent=True)
            return True
        try:
            message_id = sender.send(email.to_address, email.subject, body)
        except SendError as e:
            record_failure(conn, email, str(e), permanent=e.permanent)
        except Exception as e:
            # A bug, not the provider's answer. Counted like a temporary error, so an email that
            # fails the same way every time still ends up failed instead of retrying forever.
            logger.exception("Email %s: unexpected error while sending", email.id)
            record_failure(conn, email, repr(e), permanent=False)
        else:
            repository.mark_sent(conn, email.id, message_id)
            logger.info("Email %s sent (%s)", email.id, email.template)
    return True


def record_failure(
    conn: Connection[TupleRow], email: OutboxEmail, error: str, *, permanent: bool
) -> None:
    attempt = email.attempts + 1
    if permanent or attempt >= MAX_ATTEMPTS:
        repository.mark_failed(conn, email.id, error)
        logger.error("Email %s failed after %s attempt(s): %s", email.id, attempt, error)
    else:
        delay = RETRY_DELAYS[attempt - 1]
        repository.mark_retry(conn, email.id, delay, error)
        logger.warning(
            "Email %s: attempt %s failed, retrying in %s: %s", email.id, attempt, delay, error
        )


def delete_expired(conn: Connection[TupleRow]) -> dict[str, int]:
    """Delete outbox rows kept long enough. Returns how many rows went."""
    return {"email_outbox": repository.delete_old_emails(conn)}

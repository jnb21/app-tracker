"""Helper: the ways an email can be delivered (decision 5).

Development and tests use ConsoleSender, which only logs. SesSender comes with production (step 11).
"""

import logging
import uuid
from typing import Protocol

logger = logging.getLogger(__name__)


class SendError(Exception):
    """The provider didn't accept the email. permanent: retrying can't help (e.g. a bad address)."""

    def __init__(self, message: str, *, permanent: bool):
        super().__init__(message)
        self.permanent = permanent


class Sender(Protocol):
    def send(self, to_address: str, subject: str, body: str) -> str:
        """Deliver one email and return the provider's message id. Raises SendError if not."""
        ...


class ConsoleSender:
    """Logs the email instead of sending it, so in development the links can be opened from the
    log. Never used in production: the body holds working links."""

    def send(self, to_address: str, subject: str, body: str) -> str:
        message_id = f"console-{uuid.uuid4()}"
        logger.info("Email %s to %s: %s\n\n%s", message_id, to_address, subject, body)
        return message_id

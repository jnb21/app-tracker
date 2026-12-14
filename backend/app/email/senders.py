"""Helper: the ways an email can be delivered (decision 5).

Development and tests use ConsoleSender, which only logs. Production uses SesSender (Amazon SES).
"""

import logging
import uuid
from typing import Any, Protocol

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


class SesClient(Protocol):
    """The one call SesSender makes on boto3's SES v2 client (boto3 ships no types)."""

    def send_email(self, **request: Any) -> dict[str, Any]: ...


# SES answers that retrying can't fix: the message or the address is wrong. Anything else
# (throttling, an outage, a paused account) is retried later by the worker.
PERMANENT_SES_ERRORS = {
    "MessageRejected",
    "BadRequestException",
    "MailFromDomainNotVerifiedException",
    "NotFoundException",
}


class SesSender:
    """Sends through Amazon SES (v2 API). Credentials come from the server's IAM role, so no key
    or password is stored anywhere; the region comes from AWS_REGION."""

    def __init__(self, from_address: str, client: SesClient | None = None) -> None:
        self.from_address = from_address
        self._client = client

    @property
    def client(self) -> SesClient:
        if self._client is None:
            import boto3  # type: ignore[import-untyped]  # only needed when SES is used

            self._client = boto3.client("sesv2")
        return self._client

    def send(self, to_address: str, subject: str, body: str) -> str:
        from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

        try:
            response = self.client.send_email(
                FromEmailAddress=self.from_address,
                Destination={"ToAddresses": [to_address]},
                Content={
                    "Simple": {
                        "Subject": {"Data": subject, "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": body, "Charset": "UTF-8"}},
                    }
                },
            )
        except ClientError as e:
            code = str(e.response.get("Error", {}).get("Code", "Unknown"))
            raise SendError(f"SES {code}", permanent=code in PERMANENT_SES_ERRORS) from e
        except BotoCoreError as e:  # no connection, no credentials, a timeout
            raise SendError(f"SES unreachable: {type(e).__name__}", permanent=False) from e
        return str(response["MessageId"])

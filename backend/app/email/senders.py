"""Helper: the ways an email can be delivered (decision 5).

Development and tests use ConsoleSender, which only logs. Production uses ResendSender (on Render)
or SesSender (Amazon SES, on AWS).
"""

import json
import logging
import urllib.error
import urllib.request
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


RESEND_URL = "https://api.resend.com/emails"

# Resend answers that retrying can't fix: the email itself is invalid. Anything else (a bad key,
# an unverified domain, rate limits, an outage) is retried, so fixing the setting recovers it.
PERMANENT_RESEND_STATUSES = {400, 422}


class ResendSender:
    """Sends through Resend's HTTP API, with the standard library (no SDK to install).
    The key comes from APPTRACKER_RESEND_API_KEY."""

    def __init__(
        self, from_address: str, api_key: str, url: str = RESEND_URL, timeout: float = 10
    ) -> None:
        # Only https (http on this machine, for tests): urllib would also open file: URLs.
        if not url.startswith(("https://", "http://127.0.0.1:")):
            raise ValueError("ResendSender needs an https URL")
        self.from_address = from_address
        self._api_key = api_key
        self.url = url
        self.timeout = timeout

    def send(self, to_address: str, subject: str, body: str) -> str:
        request = urllib.request.Request(  # noqa: S310  (the scheme is checked in __init__)
            self.url,
            method="POST",
            data=json.dumps(
                {"from": self.from_address, "to": [to_address], "subject": subject, "text": body}
            ).encode(),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "User-Agent": "apptracker",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                answer = response.read()
        except urllib.error.HTTPError as e:
            raise SendError(
                f"Resend HTTP {e.code}", permanent=e.code in PERMANENT_RESEND_STATUSES
            ) from e
        except OSError as e:  # no connection, DNS, a timeout (URLError is an OSError)
            raise SendError(f"Resend unreachable: {type(e).__name__}", permanent=False) from e
        # The email was accepted: never fail now, or the worker would send it twice.
        try:
            return str(json.loads(answer)["id"])
        except ValueError, KeyError, TypeError:
            return "resend-unknown"

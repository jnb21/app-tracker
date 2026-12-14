"""The Resend sender, against a small local HTTP server: no test ever reaches Resend."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.email.senders import ResendSender, SendError
from app.email.worker import make_sender

FROM = "App Tracker <no-reply@apptracker.fyi>"


class FakeResend:
    """Answers every POST with `status` and `body`, and keeps what it received."""

    def __init__(self) -> None:
        self.status = 200
        self.body: bytes = b'{"id": "49a3999c-example"}'
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                fake.requests.append(
                    {"headers": dict(self.headers), "json": json.loads(self.rfile.read(length))}
                )
                self.send_response(fake.status)
                self.end_headers()
                self.wfile.write(fake.body)

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/emails"

    def sender(self) -> ResendSender:
        return ResendSender(FROM, "re_test_key", url=self.url, timeout=2)


@pytest.fixture
def resend() -> Iterator[FakeResend]:
    fake = FakeResend()
    thread = threading.Thread(target=fake.server.serve_forever, daemon=True)
    thread.start()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def test_an_email_is_sent_as_plain_text_with_the_key(resend: FakeResend) -> None:
    message_id = resend.sender().send("jordan@uni.ca", "Confirm", "Open this link")

    assert message_id == "49a3999c-example"
    [request] = resend.requests
    assert request["json"] == {
        "from": FROM,
        "to": ["jordan@uni.ca"],
        "subject": "Confirm",
        "text": "Open this link",
    }
    assert request["headers"]["Authorization"] == "Bearer re_test_key"


@pytest.mark.parametrize("status", [400, 422])
def test_an_invalid_email_is_a_permanent_error(resend: FakeResend, status: int) -> None:
    resend.status = status

    with pytest.raises(SendError) as failure:
        resend.sender().send("jordan@uni.ca", "s", "b")

    assert failure.value.permanent is True
    assert str(status) in str(failure.value)


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
def test_a_bad_key_an_unverified_domain_or_an_outage_is_retried(
    resend: FakeResend, status: int
) -> None:
    resend.status = status

    with pytest.raises(SendError) as failure:
        resend.sender().send("jordan@uni.ca", "s", "b")

    assert failure.value.permanent is False


def test_no_connection_is_retried() -> None:
    sender = ResendSender(FROM, "re_test_key", url="http://127.0.0.1:1/emails", timeout=2)

    with pytest.raises(SendError) as failure:
        sender.send("jordan@uni.ca", "s", "b")

    assert failure.value.permanent is False


def test_an_accepted_email_without_an_id_still_counts_as_sent(resend: FakeResend) -> None:
    resend.body = b"not json"

    assert resend.sender().send("jordan@uni.ca", "s", "b") == "resend-unknown"


def test_the_key_never_appears_in_an_error(resend: FakeResend) -> None:
    resend.status = 401

    with pytest.raises(SendError) as failure:
        resend.sender().send("jordan@uni.ca", "s", "b")

    assert "re_test_key" not in str(failure.value)


def test_only_https_urls_are_accepted() -> None:
    with pytest.raises(ValueError, match="https"):
        ResendSender(FROM, "re_test_key", url="file:///etc/passwd")


def test_the_worker_can_choose_resend() -> None:
    sender = make_sender("resend", FROM, "re_test_key")

    assert isinstance(sender, ResendSender)
    assert sender.url == "https://api.resend.com/emails"


def test_resend_without_a_key_refuses_to_start_without_printing_secrets() -> None:
    with pytest.raises(ValidationError, match="APPTRACKER_RESEND_API_KEY") as failure:
        Settings(database_url="postgresql://u:db_password@h/d", email_sender="resend")  # type: ignore[arg-type]

    assert "db_password" not in str(failure.value)  # startup errors land in the host's logs


def test_the_key_is_hidden_when_the_settings_are_printed() -> None:
    settings = Settings(
        database_url="postgresql://u@h/d",  # type: ignore[arg-type]
        email_sender="resend",
        resend_api_key="re_secret",  # type: ignore[arg-type]
    )

    assert "re_secret" not in repr(settings)

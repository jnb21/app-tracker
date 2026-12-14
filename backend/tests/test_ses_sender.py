"""The SES sender, against a fake client: no test ever reaches AWS."""

from typing import Any

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError  # type: ignore[import-untyped]

from app.email.senders import SendError, SesSender
from app.email.worker import make_sender

FROM = "App Tracker <no-reply@apptracker.fyi>"


class FakeSes:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.requests: list[dict[str, Any]] = []

    def send_email(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        if self.error:
            raise self.error
        return {"MessageId": "0100018f-example"}


def ses_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "..."}}, "SendEmail")


def test_an_email_is_sent_as_plain_text_from_the_configured_address() -> None:
    client = FakeSes()

    message_id = SesSender(FROM, client).send("jordan@uni.ca", "Confirm", "Open this link")

    assert message_id == "0100018f-example"
    [request] = client.requests
    assert request["FromEmailAddress"] == FROM
    assert request["Destination"] == {"ToAddresses": ["jordan@uni.ca"]}
    assert request["Content"]["Simple"]["Subject"]["Data"] == "Confirm"
    assert request["Content"]["Simple"]["Body"]["Text"]["Data"] == "Open this link"


@pytest.mark.parametrize("code", ["MessageRejected", "BadRequestException"])
def test_a_rejected_message_is_a_permanent_error(code: str) -> None:
    with pytest.raises(SendError) as failure:
        SesSender(FROM, FakeSes(ses_error(code))).send("jordan@uni.ca", "s", "b")

    assert failure.value.permanent is True
    assert code in str(failure.value)


@pytest.mark.parametrize(
    "code", ["TooManyRequestsException", "LimitExceededException", "SendingPausedException"]
)
def test_throttling_or_a_paused_account_is_retried(code: str) -> None:
    with pytest.raises(SendError) as failure:
        SesSender(FROM, FakeSes(ses_error(code))).send("jordan@uni.ca", "s", "b")

    assert failure.value.permanent is False


def test_no_connection_is_retried() -> None:
    error = EndpointConnectionError(endpoint_url="https://email.ca-central-1.amazonaws.com")

    with pytest.raises(SendError) as failure:
        SesSender(FROM, FakeSes(error)).send("jordan@uni.ca", "s", "b")

    assert failure.value.permanent is False


def test_the_worker_can_choose_ses_without_reaching_aws() -> None:
    sender = make_sender("ses", FROM)

    assert isinstance(sender, SesSender)
    assert sender.from_address == FROM

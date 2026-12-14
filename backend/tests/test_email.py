"""Email templates and senders (decision 5)."""

import logging
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth.passwords import hash_password
from app.config import get_settings
from app.email.senders import ConsoleSender, Sender
from app.email.service import TEMPLATES_DIR, render_body
from tests.db_helpers import Conn

ORIGIN = {"Origin": "https://testserver"}
PASSWORD = "correct horse battery staple"
TEMPLATES = sorted(path.stem for path in TEMPLATES_DIR.glob("*.txt"))


def run(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def register(client: TestClient, email: str) -> None:
    body = {"email": email, "password": PASSWORD, "time_zone": "America/Toronto"}
    assert client.post("/api/auth/register", json=body, headers=ORIGIN).status_code == 202


# templates


def test_verify_email_holds_the_link() -> None:
    body = render_body("verify_email", {"link": "https://testserver/verify-email?token=abc"})

    assert "https://testserver/verify-email?token=abc" in body
    assert "$" not in body


def test_signup_attempt_holds_both_links() -> None:
    body = render_body(
        "signup_attempt",
        {"sign_in_link": "https://testserver/sign-in", "reset_link": "https://testserver/forgot"},
    )

    assert "https://testserver/sign-in" in body
    assert "https://testserver/forgot" in body
    assert "$" not in body


def test_a_missing_param_is_refused() -> None:
    with pytest.raises(ValueError, match="'link'"):
        render_body("verify_email", {})


@pytest.mark.parametrize("name", ["no_such_template", "../../config", "VERIFY_EMAIL", ""])
def test_an_unknown_template_is_refused(name: str) -> None:
    with pytest.raises(ValueError, match="no email template"):
        render_body(name, {"link": "x"})


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_template_file_is_allowed_by_the_outbox(db: Conn, template: str) -> None:
    [(definition,)] = db.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'email_outbox_template_check'"
    ).fetchall()

    assert f"'{template}'" in str(definition)


def test_what_sign_up_queues_renders(client: TestClient) -> None:
    """The params auth puts in the outbox are exactly the ones its templates need."""
    run(
        "INSERT INTO users (email, password_hash, email_verified_at) VALUES (%s, %s, now())",
        ("owner@uni.ca", hash_password(PASSWORD)),
    )
    register(client, "owner@uni.ca")  # queues signup_attempt
    register(client, "new@uni.ca")  # queues verify_email

    queued = run("SELECT template, params FROM email_outbox ORDER BY id")

    assert [template for template, _ in queued] == ["signup_attempt", "verify_email"]
    for template, params in queued:
        assert "$" not in render_body(template, params)


# senders


def test_console_sender_logs_the_email_and_returns_an_id(caplog: pytest.LogCaptureFixture) -> None:
    sender: Sender = ConsoleSender()

    with caplog.at_level(logging.INFO, logger="app.email.senders"):
        message_id = sender.send("jordan@uni.ca", "Confirm your email", "Open this link: x")

    assert message_id.startswith("console-")
    assert "jordan@uni.ca" in caplog.text
    assert "Confirm your email" in caplog.text
    assert "Open this link: x" in caplog.text

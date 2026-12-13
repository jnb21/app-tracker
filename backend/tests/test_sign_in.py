"""Sign-in (decisions 4, 8 and 9) and resending the confirmation link (decision 10)."""

from typing import Any

import bcrypt
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import service
from app.auth.cookies import COOKIE_NAME
from app.auth.passwords import hash_password
from app.config import get_settings

ORIGIN = {"Origin": "https://testserver"}
PASSWORD = "correct horse battery staple"


def run(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def add_user(
    email: str = "jordan@uni.ca", password_hash: str | None = None, verified: bool = True
) -> None:
    run(
        "INSERT INTO users (email, password_hash, email_verified_at) VALUES (%s, %s, %s)",
        (email, password_hash or hash_password(PASSWORD), "2026-12-01" if verified else None),
    )


def sign_in(
    client: TestClient, email: str = "jordan@uni.ca", password: str = PASSWORD, **fields: object
) -> Any:
    body = {"email": email, "password": password, **fields}
    return client.post("/api/auth/login", json=body, headers=ORIGIN)


def failures() -> int:
    return int(run("SELECT count(*) FROM rate_limit_events WHERE kind = 'login_failure'")[0][0])


# signing in


def test_right_password_signs_in(client: TestClient) -> None:
    add_user()

    response = sign_in(client, "  Jordan@Uni.CA ", keep_signed_in=True)

    assert response.status_code == 200
    assert response.json()["email"] == "jordan@uni.ca"
    assert COOKIE_NAME in response.cookies
    assert "Max-Age=2592000" in response.headers["set-cookie"]
    assert client.get("/api/me").status_code == 200


def test_without_keep_signed_in_the_cookie_ends_with_the_browser(client: TestClient) -> None:
    add_user()

    response = sign_in(client)

    assert "Max-Age" not in response.headers["set-cookie"]


def test_wrong_password_and_unknown_email_get_the_same_answer(client: TestClient) -> None:
    add_user()

    wrong_password = sign_in(client, password="not my password at all")
    unknown_email = sign_in(client, email="nobody@uni.ca")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"
    assert COOKIE_NAME not in wrong_password.cookies


def test_unknown_email_still_checks_a_password(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(service, "verify_dummy", calls.append)

    sign_in(client, email="nobody@uni.ca")

    assert calls == [PASSWORD]  # same work as a real check, so timing reveals nothing


def test_unconfirmed_email_is_refused_only_with_the_right_password(client: TestClient) -> None:
    add_user(verified=False)

    right = sign_in(client)
    wrong = sign_in(client, password="not my password at all")

    assert right.status_code == 403
    assert right.json()["error"]["code"] == "email_not_confirmed"
    assert wrong.status_code == 401  # a stranger learns nothing about the account
    assert run("SELECT count(*) FROM sessions") == [(0,)]


# the upgrade from the old app's bcrypt hashes (decision 8)


def test_legacy_bcrypt_password_signs_in_and_is_upgraded(client: TestClient) -> None:
    legacy = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()
    add_user(password_hash=legacy)

    response = sign_in(client)

    assert response.status_code == 200
    [(stored,)] = run("SELECT password_hash FROM users")
    assert stored.startswith("$argon2id$")
    assert sign_in(client).status_code == 200  # the new hash works too


def test_failed_sign_in_does_not_upgrade_the_hash(client: TestClient) -> None:
    legacy = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()
    add_user(password_hash=legacy)

    sign_in(client, password="not my password at all")

    assert run("SELECT password_hash FROM users") == [(legacy,)]


# rate limits on failed sign-ins


def test_failures_are_recorded_even_though_the_request_fails(client: TestClient) -> None:
    add_user()

    sign_in(client, password="not my password at all")
    sign_in(client, email="nobody@uni.ca")

    assert failures() == 2


def test_three_failures_from_one_network_lock_that_email_for_15_minutes(client: TestClient) -> None:
    add_user()
    for _ in range(3):
        assert sign_in(client, password="not my password at all").status_code == 401

    response = sign_in(client)  # even the right password is refused now

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert 890 <= int(response.headers["Retry-After"]) <= 900
    assert (
        sign_in(client, email="someone.else@uni.ca").status_code == 401
    )  # other emails aren't locked


def test_ten_failures_from_anywhere_lock_that_email_for_an_hour(client: TestClient) -> None:
    add_user()
    for n in range(10):
        run(
            "INSERT INTO rate_limit_events (kind, email, ip) VALUES ('login_failure', %s, %s)",
            ("jordan@uni.ca", f"198.51.100.{n}"),
        )

    response = sign_in(client)

    assert response.status_code == 429
    assert 3500 <= int(response.headers["Retry-After"]) <= 3600


def test_old_failures_stop_counting(client: TestClient) -> None:
    add_user()
    for _ in range(3):
        sign_in(client, password="not my password at all")
    run("UPDATE rate_limit_events SET created_at = now() - interval '16 minutes'")

    assert sign_in(client).status_code == 200


def test_success_clears_the_failures(client: TestClient) -> None:
    add_user()
    for _ in range(2):
        sign_in(client, password="not my password at all")

    sign_in(client)

    assert failures() == 0


# resending the confirmation link


def resend(client: TestClient, email: str) -> Any:
    return client.post("/api/auth/verify-email/resend", json={"email": email}, headers=ORIGIN)


def verify_emails() -> int:
    return int(run("SELECT count(*) FROM email_outbox WHERE template = 'verify_email'")[0][0])


def test_resend_sends_a_new_link_only_to_unconfirmed_accounts(client: TestClient) -> None:
    add_user("unconfirmed@uni.ca", verified=False)
    add_user("confirmed@uni.ca")

    answers = [
        resend(client, email)
        for email in ("unconfirmed@uni.ca", "confirmed@uni.ca", "nobody@uni.ca")
    ]

    assert {(a.status_code, a.text) for a in answers} == {(answers[0].status_code, answers[0].text)}
    assert run("SELECT to_address FROM email_outbox") == [("unconfirmed@uni.ca",)]


def test_at_most_three_confirmation_emails_per_hour(client: TestClient) -> None:
    add_user(verified=False)

    for _ in range(5):
        assert resend(client, "jordan@uni.ca").status_code == 202

    assert verify_emails() == 3

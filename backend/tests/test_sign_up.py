"""Sign-up and email confirmation (decisions 9 and 10)."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth.passwords import hash_password, verify_password
from app.auth.sessions import COOKIE_NAME
from app.config import get_settings

ORIGIN = {"Origin": "https://testserver"}
PASSWORD = "correct horse battery staple"


def run(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def register(client: TestClient, email: str = "jordan@uni.ca", **fields: object) -> Any:
    body = {"email": email, "password": PASSWORD, "time_zone": "America/Vancouver", **fields}
    return client.post("/api/auth/register", json=body, headers=ORIGIN)


def emails() -> list[tuple[Any, ...]]:
    return run("SELECT template, to_address, params FROM email_outbox ORDER BY id")


def link_token(params: dict[str, str]) -> str:
    return params["link"].split("token=")[1]


# sign-up


def test_new_email_creates_an_unconfirmed_account_and_queues_a_link(client: TestClient) -> None:
    response = register(client, "  Jordan@Uni.CA ")

    assert response.status_code == 202
    [(email, verified, time_zone, password_hash)] = run(
        "SELECT email, email_verified_at, time_zone, password_hash FROM users"
    )
    assert (email, verified, time_zone) == ("jordan@uni.ca", None, "America/Vancouver")
    assert verify_password(password_hash, PASSWORD)
    [(template, to_address, params)] = emails()
    assert (template, to_address) == ("verify_email", "jordan@uni.ca")
    assert params["link"].startswith("https://testserver/verify-email?token=")
    assert COOKIE_NAME not in response.cookies  # not signed in until the email is confirmed


def test_existing_confirmed_email_changes_nothing_and_warns_its_owner(client: TestClient) -> None:
    run(
        "INSERT INTO users (email, password_hash, email_verified_at) VALUES (%s, %s, now())",
        ("jordan@uni.ca", hash_password("the owner's own password")),
    )

    register(client, "jordan@uni.ca")

    [(password_hash,)] = run("SELECT password_hash FROM users")
    assert verify_password(password_hash, "the owner's own password")
    assert [template for template, _, _ in emails()] == ["signup_attempt"]
    assert run("SELECT count(*) FROM auth_tokens") == [(0,)]


def test_existing_unconfirmed_email_is_taken_over_by_the_new_sign_up(client: TestClient) -> None:
    register(client, "jordan@uni.ca", password="someone else's password")
    [(_, _, first)] = emails()

    register(client, "jordan@uni.ca")

    [(password_hash,)] = run("SELECT password_hash FROM users")
    assert verify_password(password_hash, PASSWORD)
    assert run("SELECT count(*) FROM auth_tokens WHERE used_at IS NULL") == [(1,)]
    response = client.post(
        "/api/auth/verify-email", json={"token": link_token(first)}, headers=ORIGIN
    )
    assert response.status_code == 400  # the squatter's link no longer works


def test_response_is_the_same_whether_or_not_the_account_exists(client: TestClient) -> None:
    run(
        "INSERT INTO users (email, password_hash, email_verified_at) VALUES (%s, 'x', now())",
        ("taken@uni.ca",),
    )

    new = register(client, "new@uni.ca")
    taken = register(client, "taken@uni.ca")

    assert (new.status_code, new.json()) == (taken.status_code, taken.json())


@pytest.mark.parametrize(
    "fields, code",
    [
        ({"email": "not an email"}, "invalid_email"),
        ({"email": "jordan@"}, "invalid_email"),
        ({"password": "short"}, "password_too_short"),
        ({"password": "password1234"}, "password_too_common"),
        ({"time_zone": "Mars/Olympus_Mons"}, "invalid_time_zone"),
        ({"time_zone": "../../etc/passwd"}, "invalid_time_zone"),
    ],
)
def test_invalid_sign_up_is_refused(client: TestClient, fields: dict[str, str], code: str) -> None:
    response = register(client, **fields)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert run("SELECT count(*) FROM users") == [(0,)]


def test_sign_ups_are_limited_per_network(client: TestClient) -> None:
    for n in range(20):
        assert register(client, f"student{n}@uni.ca").status_code == 202

    response = register(client, "one-too-many@uni.ca")

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert 3500 <= int(response.headers["Retry-After"]) <= 3600
    assert run("SELECT count(*) FROM users") == [(20,)]


# confirming the email


def test_confirming_signs_the_user_in(client: TestClient) -> None:
    register(client)
    [(_, _, params)] = emails()

    response = client.post(
        "/api/auth/verify-email",
        json={"token": link_token(params), "keep_signed_in": True},
        headers=ORIGIN,
    )

    assert response.status_code == 200
    assert response.json()["email_verified"] is True
    assert "Max-Age=2592000" in response.headers["set-cookie"]
    assert client.get("/api/me").json()["email"] == "jordan@uni.ca"


def test_a_link_works_only_once(client: TestClient) -> None:
    register(client)
    [(_, _, params)] = emails()
    body = {"token": link_token(params)}
    client.post("/api/auth/verify-email", json=body, headers=ORIGIN)

    again = client.post("/api/auth/verify-email", json=body, headers=ORIGIN)

    assert again.status_code == 400
    assert again.json()["error"]["code"] == "invalid_link"


@pytest.mark.parametrize("token", ["", "made-up-token"])
def test_unknown_link_is_refused(client: TestClient, token: str) -> None:
    response = client.post("/api/auth/verify-email", json={"token": token}, headers=ORIGIN)

    assert response.status_code == 400


def test_expired_link_is_refused(client: TestClient) -> None:
    register(client)
    [(_, _, params)] = emails()
    run("UPDATE auth_tokens SET expires_at = now() - interval '1 second'")

    response = client.post(
        "/api/auth/verify-email", json={"token": link_token(params)}, headers=ORIGIN
    )

    assert response.status_code == 400
    assert run("SELECT email_verified_at FROM users") == [(None,)]

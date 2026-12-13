"""Sessions, the session cookie, current_user and the Origin check (decision 4)."""

from collections.abc import Callable

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth.cookies import COOKIE_NAME
from app.auth.passwords import hash_password
from app.auth.service import start_session
from app.auth.tokens import token_hash
from app.config import get_settings

ORIGIN = {"Origin": "https://testserver"}

SignIn = Callable[..., str]


def run(statement: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
    """Run SQL on the test database outside the app, committed immediately."""
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


@pytest.fixture
def sign_in(client: TestClient) -> SignIn:
    """Create a user with a session and put the session cookie on the client."""

    def sign_in_as(email: str = "jordan@uni.ca", persistent: bool = True) -> str:
        with psycopg.connect(str(get_settings().database_url)) as conn:
            row = conn.execute(
                "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id",
                (email, hash_password("correct horse battery staple")),
            ).fetchone()
            assert row is not None
            _, token = start_session(conn, int(str(row[0])), persistent, "pytest", "127.0.0.1")
        client.cookies.set(COOKIE_NAME, token)
        return token

    return sign_in_as


# current_user and /api/me


def test_me_returns_the_signed_in_user(client: TestClient, sign_in: SignIn) -> None:
    sign_in("jordan@uni.ca")

    response = client.get("/api/me")

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "jordan@uni.ca"
    assert body["email_verified"] is False
    assert body["onboarded"] is False


@pytest.mark.parametrize("cookie", [None, "", "not-a-real-token"])
def test_me_without_a_valid_session_is_401(client: TestClient, cookie: str | None) -> None:
    if cookie is not None:
        client.cookies.set(COOKIE_NAME, cookie)

    response = client.get("/api/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_signed_in"


def test_expired_session_is_401(client: TestClient, sign_in: SignIn) -> None:
    token = sign_in()
    run(
        "UPDATE sessions SET expires_at = now() - interval '1 second' WHERE token_hash = %s",
        (token_hash(token),),
    )

    assert client.get("/api/me").status_code == 401


def test_only_the_hash_of_the_token_is_stored(client: TestClient, sign_in: SignIn) -> None:
    token = sign_in()

    [(stored,)] = run("SELECT token_hash FROM sessions")

    assert stored == token_hash(token)
    assert stored != token.encode()


# sliding expiry


@pytest.mark.parametrize("persistent, lifetime", [(True, "30 days"), (False, "12 hours")])
def test_using_a_stale_session_extends_it(
    client: TestClient, sign_in: SignIn, persistent: bool, lifetime: str
) -> None:
    sign_in(persistent=persistent)
    run(
        "UPDATE sessions SET last_seen_at = now() - interval '2 hours', "
        "expires_at = now() + interval '1 minute'"
    )

    client.get("/api/me")

    [(remaining_ok,)] = run(
        "SELECT expires_at BETWEEN now() + %s::interval - interval '1 minute' "
        "AND now() + %s::interval FROM sessions",
        (lifetime, lifetime),
    )
    assert remaining_ok is True


def test_recently_used_session_is_not_rewritten(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    [(before,)] = run("SELECT last_seen_at FROM sessions")

    client.get("/api/me")

    assert run("SELECT last_seen_at FROM sessions") == [(before,)]


# sign-out


def test_logout_ends_the_session_and_clears_the_cookie(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    response = client.post("/api/auth/logout", headers=ORIGIN)

    assert response.status_code == 204
    assert run("SELECT count(*) FROM sessions") == [(0,)]
    assert f'{COOKIE_NAME}=""' in response.headers["set-cookie"]
    assert client.get("/api/me").status_code == 401


def test_logout_only_ends_this_session(client: TestClient, sign_in: SignIn) -> None:
    sign_in("jordan@uni.ca")
    [(user_id,)] = run("SELECT id FROM users")
    with psycopg.connect(str(get_settings().database_url)) as conn:
        start_session(conn, int(str(user_id)), True, "phone", None)

    client.post("/api/auth/logout", headers=ORIGIN)

    assert run("SELECT user_agent FROM sessions") == [("phone",)]


# the Origin check against CSRF


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://evil.example"}, {"Origin": "null"}])
def test_changing_request_from_elsewhere_is_403(
    client: TestClient, sign_in: SignIn, headers: dict[str, str]
) -> None:
    sign_in()

    response = client.post("/api/auth/logout", headers=headers)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "bad_origin"
    assert run("SELECT count(*) FROM sessions") == [(1,)]  # still signed in


def test_reading_needs_no_origin(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    assert client.get("/api/me").status_code == 200


# the cookie itself


def test_session_cookie_attributes() -> None:
    from fastapi import Response

    from app.auth.cookies import set_session_cookie

    persistent = Response()
    set_session_cookie(persistent, "token", persistent=True)
    browser_only = Response()
    set_session_cookie(browser_only, "token", persistent=False)

    cookie = persistent.headers["set-cookie"]
    assert cookie.startswith("__Host-session=token;")
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/", "Max-Age=2592000"):
        assert attribute in cookie
    assert "Domain" not in cookie
    assert "Max-Age" not in browser_only.headers["set-cookie"]

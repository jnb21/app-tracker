"""The welcome survey: which version, and the first search (purpose.md, section 2)."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from tests.conftest import SignIn

ORIGIN = {"Origin": "https://testserver"}


def run(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def onboard(client: TestClient, mode: str = "internship", **fields: Any) -> Any:
    body = {"mode": mode, "term_season": "summer", "term_year": 2027, **fields}
    return client.post("/api/me/onboarding", json=body, headers=ORIGIN)


def test_onboarding_saves_the_answer_and_creates_the_first_search(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    assert client.get("/api/me").json()["onboarded"] is False

    response = onboard(client)

    assert response.status_code == 200
    body = response.json()
    assert (body["me"]["mode"], body["me"]["onboarded"]) == ("internship", True)
    assert (body["search"]["name"], body["search"]["kind"]) == ("Summer 2027", "internship")
    assert client.get("/api/me").json()["onboarded"] is True
    assert [s["name"] for s in client.get("/api/searches").json()] == ["Summer 2027"]


def test_choosing_full_time_is_saved_but_starts_with_an_internship_search(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()

    body = onboard(client, "full_time").json()

    assert body["me"]["mode"] == "full_time"
    assert body["search"]["kind"] == "internship"
    assert run("SELECT mode FROM users") == [("full_time",)]


def test_the_survey_is_answered_only_once(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    onboard(client)

    response = onboard(client, "full_time", term_season="fall")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "already_onboarded"
    assert run("SELECT mode FROM users") == [("internship",)]
    assert run("SELECT name FROM searches") == [("Summer 2027",)]


def test_a_failed_search_undoes_the_answer(client: TestClient, sign_in: SignIn) -> None:
    """One transaction: if the first search can't be created, the survey isn't saved either."""
    sign_in()
    client.post("/api/searches", json={"term_season": "summer", "term_year": 2027}, headers=ORIGIN)

    response = onboard(client)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "search_exists"
    assert run("SELECT onboarded_at FROM users") == [(None,)]


@pytest.mark.parametrize(
    "fields",
    [
        {"mode": "part_time"},
        {"term_season": "spring"},
        {"term_year": 1999},
    ],
)
def test_an_invalid_answer_is_refused(
    client: TestClient, sign_in: SignIn, fields: dict[str, Any]
) -> None:
    sign_in()

    response = onboard(client, **fields)

    assert response.status_code == 422
    assert run("SELECT onboarded_at FROM users") == [(None,)]


def test_onboarding_needs_a_session(client: TestClient) -> None:
    assert onboard(client).status_code == 401

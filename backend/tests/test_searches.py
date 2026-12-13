"""Searches: one job hunt per term (data-model.md, section 5)."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth.cookies import COOKIE_NAME
from app.config import get_settings
from tests.conftest import SignIn

ORIGIN = {"Origin": "https://testserver"}


def run(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def create(client: TestClient, season: str = "summer", year: int = 2027, **fields: Any) -> Any:
    body = {"term_season": season, "term_year": year, **fields}
    return client.post("/api/searches", json=body, headers=ORIGIN)


def names(client: TestClient, query: str = "") -> list[str]:
    response = client.get(f"/api/searches{query}")
    assert response.status_code == 200
    return [search["name"] for search in response.json()]


def add_application(search_id: int) -> None:
    run(
        "INSERT INTO applications (user_id, search_id, company, role) "
        "SELECT user_id, id, 'Shopify', 'Backend Intern' FROM searches WHERE id = %s",
        (search_id,),
    )


# creating


def test_a_new_search_is_named_after_its_term(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    response = create(client, "summer", 2027)

    assert response.status_code == 201
    body = response.json()
    assert (body["name"], body["kind"], body["archived"]) == ("Summer 2027", "internship", False)
    assert (body["term_season"], body["term_year"]) == ("summer", 2027)


def test_a_search_can_have_its_own_name(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    assert create(client, name="  Big tech summer  ").json()["name"] == "Big tech summer"


@pytest.mark.parametrize(
    "fields",
    [
        {"term_season": "spring", "term_year": 2027},
        {"term_season": "summer", "term_year": 2015},
        {"term_season": "summer"},
        {"term_season": "summer", "term_year": 2027, "name": "   "},
        {"term_season": "summer", "term_year": 2027, "name": "x" * 81},
    ],
)
def test_an_invalid_search_is_refused(
    client: TestClient, sign_in: SignIn, fields: dict[str, Any]
) -> None:
    sign_in()

    response = client.post("/api/searches", json=fields, headers=ORIGIN)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"


def test_one_search_per_term(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    create(client, "summer", 2027)

    response = create(client, "summer", 2027, name="Another name")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "search_exists"


def test_two_users_can_have_the_same_term(client: TestClient, sign_in: SignIn) -> None:
    sign_in("jordan@uni.ca")
    create(client)
    sign_in("sam@uni.ca")

    assert create(client).status_code == 201


def test_searches_need_a_session(client: TestClient) -> None:
    assert client.get("/api/searches").status_code == 401
    assert create(client).status_code == 401


# listing


def test_newest_term_first(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    for season, year in [("summer", 2026), ("winter", 2027), ("fall", 2026), ("fall", 2027)]:
        create(client, season, year)

    assert names(client) == ["Fall 2027", "Winter 2027", "Fall 2026", "Summer 2026"]


def test_archived_searches_are_hidden_unless_asked_for(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    old = create(client, "winter", 2026).json()
    create(client, "summer", 2027)
    client.patch(f"/api/searches/{old['id']}", json={"archived": True}, headers=ORIGIN)

    assert names(client) == ["Summer 2027"]
    assert names(client, "?archived=true") == ["Summer 2027", "Winter 2026"]


def test_only_your_own_searches_are_listed(client: TestClient, sign_in: SignIn) -> None:
    sign_in("jordan@uni.ca")
    create(client, "summer", 2027)
    sign_in("sam@uni.ca")

    assert names(client) == []


# renaming and archiving


def test_rename(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search = create(client).json()

    response = client.patch(
        f"/api/searches/{search['id']}", json={"name": "Dream summer"}, headers=ORIGIN
    )

    assert response.status_code == 200
    assert (response.json()["name"], response.json()["archived"]) == ("Dream summer", False)


def test_archive_and_unarchive_keep_the_name(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search = create(client).json()
    url = f"/api/searches/{search['id']}"

    archived = client.patch(url, json={"archived": True}, headers=ORIGIN).json()
    restored = client.patch(url, json={"archived": False}, headers=ORIGIN).json()

    assert (archived["archived"], archived["name"]) == (True, "Summer 2027")
    assert (restored["archived"], restored["name"]) == (False, "Summer 2027")


# deleting


def test_an_empty_search_can_be_deleted(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search = create(client).json()

    response = client.delete(f"/api/searches/{search['id']}", headers=ORIGIN)

    assert response.status_code == 204
    assert names(client, "?archived=true") == []


def test_a_search_with_applications_can_only_be_archived(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    search = create(client).json()
    add_application(search["id"])

    response = client.delete(f"/api/searches/{search['id']}", headers=ORIGIN)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "search_not_empty"
    assert names(client) == ["Summer 2027"]


# someone else's search: 404, as if it didn't exist


def test_someone_elses_search_is_404(client: TestClient, sign_in: SignIn) -> None:
    sign_in("jordan@uni.ca")
    theirs = create(client).json()
    sign_in("sam@uni.ca")
    url = f"/api/searches/{theirs['id']}"

    for response in (
        client.patch(url, json={"name": "Mine now"}, headers=ORIGIN),
        client.delete(url, headers=ORIGIN),
        client.patch("/api/searches/999999", json={"name": "x"}, headers=ORIGIN),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert run("SELECT name FROM searches") == [("Summer 2027",)]


def test_the_session_cookie_decides_whose_searches_these_are(
    client: TestClient, sign_in: SignIn
) -> None:
    """Switching the cookie back shows the first user's searches again."""
    jordan = sign_in("jordan@uni.ca")
    create(client)
    sign_in("sam@uni.ca")
    client.cookies.set(COOKIE_NAME, jordan)

    assert names(client) == ["Summer 2027"]


@pytest.mark.parametrize("search_id", ["0", "99999999999999999999", "abc"])
def test_an_impossible_id_is_422_not_500(
    client: TestClient, sign_in: SignIn, search_id: str
) -> None:
    sign_in()

    response = client.patch(f"/api/searches/{search_id}", json={"name": "x"}, headers=ORIGIN)

    assert response.status_code == 422

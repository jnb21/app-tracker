"""The applications list: filters, text search, sorts and cursor pages."""

import base64
import json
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


def new_search(client: TestClient, season: str = "summer") -> int:
    body = {"term_season": season, "term_year": 2027}
    return int(client.post("/api/searches", json=body, headers=ORIGIN).json()["id"])


def add(client: TestClient, search_id: int, company: str, **fields: Any) -> int:
    body = {"company": company, "role": "Intern", "confirm_duplicate": True, **fields}
    response = client.post(f"/api/searches/{search_id}/applications", json=body, headers=ORIGIN)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def page(client: TestClient, search_id: int, **params: Any) -> Any:
    response = client.get(f"/api/searches/{search_id}/applications", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def companies(client: TestClient, search_id: int, **params: Any) -> list[str]:
    return [a["company"] for a in page(client, search_id, **params)["applications"]]


def every_page(client: TestClient, search_id: int, **params: Any) -> list[list[str]]:
    pages, cursor = [], None
    while True:
        body = page(client, search_id, **params, **({"cursor": cursor} if cursor else {}))
        pages.append([a["company"] for a in body["applications"]])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


@pytest.fixture
def search(client: TestClient, sign_in: SignIn) -> int:
    """A signed-in user with one search: five applications on different days, one saved."""
    sign_in()
    search_id = new_search(client)
    add(client, search_id, "Beta", applied_on="2026-11-03", location="Toronto")
    add(client, search_id, "alpha", applied_on="2026-11-05", stage="interviewing")
    add(client, search_id, "Delta", stage="saved")
    add(client, search_id, "Charlie", applied_on="2026-11-01", stage="rejected")
    add(client, search_id, "Echo", applied_on="2026-11-03")
    return search_id


# sorting


def test_default_is_newest_applied_first_with_saved_last(client: TestClient, search: int) -> None:
    # Beta and Echo share a day: the newer row (higher id) comes first.
    assert companies(client, search) == ["alpha", "Echo", "Beta", "Charlie", "Delta"]


def test_company_sort_is_a_to_z_ignoring_case(client: TestClient, search: int) -> None:
    assert companies(client, search, sort="company") == [
        "alpha", "Beta", "Charlie", "Delta", "Echo",
    ]  # fmt: skip


def test_activity_sort_is_the_latest_stage_change_first(client: TestClient, search: int) -> None:
    run(
        "UPDATE applications SET stage_changed_at = now() + interval '1 hour' "
        "WHERE company = 'Beta'"
    )

    assert companies(client, search, sort="activity")[0] == "Beta"


# filtering


def test_filter_by_one_or_several_stages(client: TestClient, search: int) -> None:
    assert companies(client, search, stage="saved") == ["Delta"]
    assert companies(client, search, stage=["interviewing", "rejected"]) == ["alpha", "Charlie"]


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("ALPHA", ["alpha"]),  # company, any case
        ("toron", ["Beta"]),  # location
        ("intern", ["alpha", "Echo", "Beta", "Charlie", "Delta"]),  # role
        ("referral", ["Charlie"]),  # a note
        ("nothing like this", []),
    ],
)
def test_text_search(client: TestClient, search: int, q: str, expected: list[str]) -> None:
    run(
        "INSERT INTO notes (application_id, body) "
        "SELECT id, 'Got a referral from Sam' FROM applications WHERE company = 'Charlie'"
    )

    assert companies(client, search, q=q) == expected


def test_percent_and_underscore_are_matched_literally(client: TestClient, search: int) -> None:
    add(client, search, "100% Remote Co", applied_on="2026-12-01")
    add(client, search, "Under_Score", applied_on="2026-12-01")

    assert companies(client, search, q="%") == ["100% Remote Co"]
    assert companies(client, search, q="_") == ["Under_Score"]


def test_the_list_skips_the_trash_and_other_searches(client: TestClient, search: int) -> None:
    other = new_search(client, "fall")
    add(client, other, "Elsewhere")
    deleted = add(client, search, "Gone")
    client.delete(f"/api/applications/{deleted}", headers=ORIGIN)

    assert "Elsewhere" not in companies(client, search)
    assert "Gone" not in companies(client, search)


def test_rows_have_no_job_description(client: TestClient, search: int) -> None:
    add(client, search, "Long", job_description="A very long posting.")

    assert all("job_description" not in a for a in page(client, search)["applications"])


# pages


@pytest.mark.parametrize("sort", ["applied", "company", "activity"])
def test_pages_cover_everything_once_in_order(client: TestClient, search: int, sort: str) -> None:
    everything = companies(client, search, sort=sort)

    pages = every_page(client, search, sort=sort, limit=2)

    assert [len(p) for p in pages] == [2, 2, 1]
    assert [c for p in pages for c in p] == everything


def test_one_page_when_everything_fits(client: TestClient, search: int) -> None:
    assert page(client, search, limit=5)["next_cursor"] is None


def test_a_new_application_between_pages_doesnt_shift_the_next_page(
    client: TestClient, search: int
) -> None:
    """The cursor remembers a position, not an offset: nothing is skipped or shown twice."""
    first = page(client, search, limit=2)
    add(client, search, "Newest", applied_on="2026-12-10")

    second = page(client, search, limit=2, cursor=first["next_cursor"])

    assert [a["company"] for a in first["applications"]] == ["alpha", "Echo"]
    assert [a["company"] for a in second["applications"]] == ["Beta", "Charlie"]


def cursor(payload: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()


@pytest.mark.parametrize(
    "bad",
    [
        "not a cursor",
        cursor({"sort": "company", "value": "beta", "id": 1}),  # made for another sort
        cursor({"sort": "applied", "value": "not-a-date", "id": 1}),
        cursor({"sort": "applied", "value": "2026-11-01", "id": "1; DROP TABLE"}),
        cursor(["no", "keys"]),
    ],
)
def test_a_bad_cursor_is_400(client: TestClient, search: int, bad: str) -> None:
    response = client.get(f"/api/searches/{search}/applications", params={"cursor": bad})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_cursor"


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"stage": "ghosted"}, {"sort": "salary"}, {"q": "x" * 101}],
)
def test_invalid_list_parameters_are_422(
    client: TestClient, search: int, params: dict[str, Any]
) -> None:
    response = client.get(f"/api/searches/{search}/applications", params=params)

    assert response.status_code == 422


def test_someone_elses_search_is_404(client: TestClient, sign_in: SignIn, search: int) -> None:
    sign_in("sam@uni.ca")

    response = client.get(f"/api/searches/{search}/applications")

    assert response.status_code == 404

"""Applications: create with the duplicate warning, detail, edit and delete
(data-model.md, sections 6 and 7)."""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.jobsearch.service import index_changed
from tests.conftest import SignIn

ORIGIN = {"Origin": "https://testserver"}


def run(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def new_search(client: TestClient, season: str = "summer") -> int:
    body = {"term_season": season, "term_year": 2027}
    return int(client.post("/api/searches", json=body, headers=ORIGIN).json()["id"])


def add(client: TestClient, search_id: int, **fields: Any) -> Any:
    body = {"company": "Shopify", "role": "Backend Intern", **fields}
    return client.post(f"/api/searches/{search_id}/applications", json=body, headers=ORIGIN)


def history(application_id: int) -> list[tuple[Any, ...]]:
    return run(
        "SELECT from_stage, to_stage, happened_on FROM stage_changes WHERE application_id = %s",
        (application_id,),
    )


def toronto_today() -> date:
    return datetime.now(ZoneInfo("America/Toronto")).date()


# creating


def test_a_new_application_is_applied_today_with_its_first_history_row(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    search_id = new_search(client)

    response = add(
        client,
        search_id,
        location="Toronto, ON",
        work_mode="hybrid",
        posting_url="https://jobs.example.com/123",
        job_description="Build things.",
    )

    assert response.status_code == 201
    body = response.json()
    assert (body["company"], body["role"], body["stage"]) == (
        "Shopify",
        "Backend Intern",
        "applied",
    )
    assert (body["search_id"], body["work_mode"], body["location"]) == (
        search_id,
        "hybrid",
        "Toronto, ON",
    )
    assert body["applied_on"] == toronto_today().isoformat()  # the user's today (default zone)
    assert history(body["id"]) == [(None, "applied", toronto_today())]


def test_a_saved_application_has_no_applied_date(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    body = add(client, new_search(client), stage="saved", applied_on="2027-01-05").json()

    assert (body["stage"], body["applied_on"]) == ("saved", None)
    assert history(body["id"]) == [(None, "saved", toronto_today())]


def test_an_applied_date_can_be_given(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    body = add(client, new_search(client), applied_on="2026-11-20").json()

    assert body["applied_on"] == "2026-11-20"
    assert history(body["id"]) == [(None, "applied", date(2026, 11, 20))]


def test_blank_optional_fields_are_stored_as_empty(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    body = add(
        client, new_search(client), location="  ", posting_url="", company=" Shopify "
    ).json()

    assert (body["location"], body["posting_url"], body["company"]) == (None, None, "Shopify")


@pytest.mark.parametrize(
    "fields",
    [
        {"company": "  "},
        {"role": ""},
        {"company": "x" * 121},
        {"stage": "ghosted"},
        {"work_mode": "moon"},
        {"posting_url": "javascript:alert(1)"},
        {"posting_url": "ftp://example.com"},
        {"job_description": "x" * 50_001},
    ],
)
def test_an_invalid_application_is_refused(
    client: TestClient, sign_in: SignIn, fields: dict[str, Any]
) -> None:
    sign_in()

    response = add(client, new_search(client), **fields)

    assert response.status_code == 422
    assert run("SELECT count(*) FROM applications") == [(0,)]


# the duplicate warning


def test_same_company_and_role_warns(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search_id = new_search(client)
    add(client, search_id)

    response = add(client, search_id, company="  shopify ", role="BACKEND intern")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "possible_duplicate"
    assert run("SELECT count(*) FROM applications") == [(1,)]


def test_save_anyway_after_the_warning(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search_id = new_search(client)
    add(client, search_id)

    assert add(client, search_id, confirm_duplicate=True).status_code == 201
    assert run("SELECT count(*) FROM applications") == [(2,)]


def test_no_warning_across_searches_or_for_deleted_ones(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    summer, fall = new_search(client, "summer"), new_search(client, "fall")
    deleted = add(client, summer).json()
    client.delete(f"/api/applications/{deleted['id']}", headers=ORIGIN)

    assert add(client, summer).status_code == 201
    assert add(client, fall).status_code == 201


# detail and editing


def test_detail(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    created = add(client, new_search(client), job_description="Build things.").json()

    response = client.get(f"/api/applications/{created['id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_edit_changes_only_what_is_sent(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    created = add(client, new_search(client), location="Toronto", work_mode="remote").json()

    response = client.patch(
        f"/api/applications/{created['id']}",
        json={"role": "Platform Intern", "location": None},
        headers=ORIGIN,
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["role"], body["location"], body["work_mode"]) == (
        "Platform Intern",
        None,
        "remote",
    )
    assert body["company"] == "Shopify"
    assert body["updated_at"] > created["updated_at"]


@pytest.mark.parametrize("fields", [{"company": None}, {"role": "  "}, {"stage": "offer"}])
def test_edit_cannot_empty_required_fields_or_move_the_stage(
    client: TestClient, sign_in: SignIn, fields: dict[str, Any]
) -> None:
    sign_in()
    created = add(client, new_search(client)).json()

    response = client.patch(f"/api/applications/{created['id']}", json=fields, headers=ORIGIN)

    if "stage" in fields:  # unknown fields are ignored: the stage has its own route
        assert response.json()["stage"] == "applied"
    else:
        assert response.status_code == 422


# deleting


def test_a_deleted_application_is_gone_with_everything_about_it(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    search_id = new_search(client)
    application_id = add(client, search_id, job_description="Write Python code.").json()["id"]
    url = f"/api/applications/{application_id}"
    kept = add(client, search_id, company="Kept").json()["id"]
    run("INSERT INTO notes (application_id, body) VALUES (%s, 'a note')", (application_id,))
    with psycopg.connect(str(get_settings().database_url)) as conn:
        while index_changed(conn):
            pass
    assert run("SELECT count(*) FROM job_chunks") == [(1,)]

    assert client.delete(url, headers=ORIGIN).status_code == 204

    assert run("SELECT id FROM applications") == [(kept,)]
    for table in ("job_chunks", "job_indexes", "notes"):
        assert run(f"SELECT count(*) FROM {table}") == [(0,)]  # noqa: S608
    assert run("SELECT DISTINCT application_id FROM stage_changes") == [(kept,)]
    assert client.get(url).status_code == 404
    assert client.patch(url, json={"role": "x"}, headers=ORIGIN).status_code == 404
    assert client.delete(url, headers=ORIGIN).status_code == 404


def test_a_search_can_be_deleted_once_its_applications_are(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    search_id = new_search(client)
    application_id = add(client, search_id).json()["id"]
    url = f"/api/searches/{search_id}"
    assert client.delete(url, headers=ORIGIN).status_code == 409

    client.delete(f"/api/applications/{application_id}", headers=ORIGIN)

    assert client.delete(url, headers=ORIGIN).status_code == 204


# someone else's: 404, as if it didn't exist


def test_someone_elses_search_or_application_is_404(client: TestClient, sign_in: SignIn) -> None:
    sign_in("jordan@uni.ca")
    search_id = new_search(client)
    theirs = add(client, search_id).json()
    sign_in("sam@uni.ca")
    url = f"/api/applications/{theirs['id']}"

    for response in (
        add(client, search_id),
        client.get(url),
        client.patch(url, json={"role": "Mine now"}, headers=ORIGIN),
        client.delete(url, headers=ORIGIN),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert run("SELECT role, deleted_at FROM applications") == [("Backend Intern", None)]


def test_applications_need_a_session(client: TestClient) -> None:
    assert client.get("/api/applications/1").status_code == 401


def test_an_applied_date_cant_be_in_the_future(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search_id = new_search(client)
    tomorrow = str(toronto_today().fromordinal(toronto_today().toordinal() + 1))
    created = add(client, search_id).json()

    on_create = add(client, search_id, company="Other", applied_on=tomorrow)
    on_edit = client.patch(
        f"/api/applications/{created['id']}", json={"applied_on": tomorrow}, headers=ORIGIN
    )

    for response in (on_create, on_edit):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "date_in_future"

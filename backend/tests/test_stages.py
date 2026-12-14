"""Stages: moves, history, undo, date fixes and bulk changes (data-model.md, section 7)."""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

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


def today() -> date:
    return datetime.now(ZoneInfo("America/Toronto")).date()


@pytest.fixture
def search(client: TestClient, sign_in: SignIn) -> int:
    sign_in()
    body = {"term_season": "summer", "term_year": 2027}
    return int(client.post("/api/searches", json=body, headers=ORIGIN).json()["id"])


def add(client: TestClient, search_id: int, company: str = "Shopify", **fields: Any) -> int:
    body = {"company": company, "role": "Intern", **fields}
    response = client.post(f"/api/searches/{search_id}/applications", json=body, headers=ORIGIN)
    return int(response.json()["id"])


def move(client: TestClient, app_id: int, stage: str, **fields: Any) -> Any:
    body = {"stage": stage, **fields}
    return client.post(f"/api/applications/{app_id}/stage", json=body, headers=ORIGIN)


def history(client: TestClient, app_id: int) -> list[tuple[str | None, str]]:
    response = client.get(f"/api/applications/{app_id}/history")
    assert response.status_code == 200
    return [(c["from_stage"], c["to_stage"]) for c in response.json()]


def bulk(client: TestClient, **body: Any) -> Any:
    return client.post("/api/applications/bulk", json=body, headers=ORIGIN)


# moving


def test_a_move_updates_the_stage_and_the_history(client: TestClient, search: int) -> None:
    app_id = add(client, search)

    response = move(client, app_id, "interviewing")

    assert response.status_code == 200
    assert response.json()["stage"] == "interviewing"
    assert history(client, app_id) == [(None, "applied"), ("applied", "interviewing")]


def test_any_move_is_allowed(client: TestClient, search: int) -> None:
    app_id = add(client, search)

    for stage in ("offer", "saved", "rejected"):
        assert move(client, app_id, stage).status_code == 200


def test_moving_to_the_same_stage_is_refused(client: TestClient, search: int) -> None:
    app_id = add(client, search)

    response = move(client, app_id, "applied")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "same_stage"


def test_leaving_saved_fills_the_applied_date_and_going_back_clears_it(
    client: TestClient, search: int
) -> None:
    app_id = add(client, search, stage="saved")

    applied = move(client, app_id, "applied", happened_on="2026-11-04").json()
    saved_again = move(client, app_id, "saved").json()

    assert applied["applied_on"] == "2026-11-04"
    assert saved_again["applied_on"] is None


def test_a_move_can_be_dated_but_not_in_the_future(client: TestClient, search: int) -> None:
    app_id = add(client, search, applied_on="2026-11-01")

    move(client, app_id, "online_assessment", happened_on="2026-11-10")
    future = move(client, app_id, "interviewing", happened_on=str(today() + timedelta(days=1)))

    assert future.status_code == 422
    assert future.json()["error"]["code"] == "date_in_future"
    [_, moved] = client.get(f"/api/applications/{app_id}/history").json()
    assert moved["happened_on"] == "2026-11-10"


# undo


def test_undo_puts_the_application_back(client: TestClient, search: int) -> None:
    app_id = add(client, search)
    move(client, app_id, "rejected")

    response = client.post(f"/api/applications/{app_id}/stage/undo", headers=ORIGIN)

    assert response.status_code == 200
    assert response.json()["stage"] == "applied"
    assert history(client, app_id) == [(None, "applied")]


def test_undo_only_right_after_a_move(client: TestClient, search: int) -> None:
    app_id = add(client, search)
    move(client, app_id, "rejected")
    run(
        "UPDATE stage_changes SET recorded_at = now() - interval '11 minutes' "
        "WHERE from_stage IS NOT NULL"
    )

    response = client.post(f"/api/applications/{app_id}/stage/undo", headers=ORIGIN)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "nothing_to_undo"


def test_the_first_history_row_cant_be_undone(client: TestClient, search: int) -> None:
    app_id = add(client, search)

    response = client.post(f"/api/applications/{app_id}/stage/undo", headers=ORIGIN)

    assert response.status_code == 409
    assert history(client, app_id) == [(None, "applied")]


def test_undo_back_to_saved_clears_the_applied_date(client: TestClient, search: int) -> None:
    app_id = add(client, search, stage="saved")
    move(client, app_id, "applied")

    body = client.post(f"/api/applications/{app_id}/stage/undo", headers=ORIGIN).json()

    assert (body["stage"], body["applied_on"]) == ("saved", None)


# correcting a date


def test_a_moves_date_can_be_corrected(client: TestClient, search: int) -> None:
    app_id = add(client, search)
    move(client, app_id, "interviewing")
    [_, change] = client.get(f"/api/applications/{app_id}/history").json()

    response = client.patch(
        f"/api/stage-changes/{change['id']}", json={"happened_on": "2026-11-15"}, headers=ORIGIN
    )

    assert response.status_code == 200
    assert response.json()["happened_on"] == "2026-11-15"
    assert response.json()["recorded_at"] == change["recorded_at"]  # when it was logged stays


# bulk


def test_bulk_move_skips_the_ones_already_there(client: TestClient, search: int) -> None:
    ids = [add(client, search, c) for c in ("A", "B", "C")]
    move(client, ids[0], "rejected")

    response = bulk(client, ids=ids, action="move", stage="rejected")

    assert response.json() == {"changed": 2}
    assert run("SELECT DISTINCT stage FROM applications") == [("rejected",)]
    assert run("SELECT count(*) FROM stage_changes WHERE to_stage = 'rejected'") == [(3,)]


def test_bulk_delete_moves_them_to_the_trash(client: TestClient, search: int) -> None:
    ids = [add(client, search, c) for c in ("A", "B")]
    keep = add(client, search, "C")

    assert bulk(client, ids=ids, action="delete").json() == {"changed": 2}
    page = client.get(f"/api/searches/{search}/applications").json()
    assert [a["id"] for a in page["applications"]] == [keep]


def test_bulk_is_all_or_nothing(client: TestClient, sign_in: SignIn, search: int) -> None:
    mine = add(client, search)
    sign_in("sam@uni.ca")
    body = {"term_season": "fall", "term_year": 2027}
    sams_search = client.post("/api/searches", json=body, headers=ORIGIN).json()["id"]
    sams = add(client, sams_search, "Sam's")

    response = bulk(client, ids=[sams, mine], action="delete")

    assert response.status_code == 404
    assert run("SELECT count(*) FROM applications WHERE deleted_at IS NOT NULL") == [(0,)]


@pytest.mark.parametrize(
    "body",
    [
        {"ids": [], "action": "delete"},
        {"ids": list(range(1, 202)), "action": "delete"},
        {"ids": [1], "action": "move"},  # a move needs a stage
        {"ids": [1], "action": "archive"},
    ],
)
def test_invalid_bulk_requests_are_422(client: TestClient, search: int, body: Any) -> None:
    assert bulk(client, **body).status_code == 422


# someone else's: 404


def test_someone_elses_application_or_history_is_404(
    client: TestClient, sign_in: SignIn, search: int
) -> None:
    app_id = add(client, search)
    move(client, app_id, "interviewing")
    change_id = client.get(f"/api/applications/{app_id}/history").json()[1]["id"]
    sign_in("sam@uni.ca")

    for response in (
        move(client, app_id, "offer"),
        client.get(f"/api/applications/{app_id}/history"),
        client.post(f"/api/applications/{app_id}/stage/undo", headers=ORIGIN),
        client.patch(
            f"/api/stage-changes/{change_id}", json={"happened_on": "2026-11-01"}, headers=ORIGIN
        ),  # fmt: skip
    ):
        assert response.status_code == 404
    assert run("SELECT stage FROM applications") == [("interviewing",)]

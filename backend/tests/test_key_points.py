"""Key points of a job description: Claude's quotes are checked, and its runs are limited.

Claude is replaced by a scripted client: these tests are about our code, never about the model."""

import json
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

import anthropic
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import DEMO_EMAIL, get_settings
from app.keypoints import service
from app.keypoints.reader import KeyPointsReader, Quotes, check
from tests.conftest import SignIn
from tests.db_helpers import Conn, add_user, insert
from tests.test_posting_agent import FakeClaude

ORIGIN = {"Origin": "https://testserver"}
# One long line, headings glued to the text, like the descriptions Workday gives.
DESCRIPTION = (
    "About us We make payment terminals. What you'll do Provide technical support over the phone. "
    "Document customer interactions. What you bring Required: 1+ years of customer service. "
    "Fluency in French and English. Assets: Experience with CRM tools. "
) + "We are an equal opportunity employer. " * 8
QUOTES = {
    "requirements": ["1+ years of customer service", "Fluency in French and English."],
    "nice_to_have": ["Experience with CRM tools"],
    "responsibilities": ["Provide technical support over the phone"],
}


def says(**lists: list[str]) -> tuple[list[dict[str, Any]], str]:
    return [{"type": "text", "text": json.dumps({**QUOTES, **lists})}], "end_turn"


# checking the quotes


def test_only_real_quotes_are_kept() -> None:
    kept = check(
        Quotes(
            requirements=[
                "- fluency in French and  English",  # case, spaces and bullets don't matter
                "5+ years of customer service",  # changed
                "years of custom",  # cut inside a word
                "",
                DESCRIPTION,  # too long to be a point
            ],
            nice_to_have=["Fluency in French and English"],  # already a requirement
            responsibilities=["Provide support over the phone"],  # skips a word
        ),
        DESCRIPTION,
    )

    assert kept.requirements == ["fluency in French and English"]
    assert (kept.nice_to_have, kept.responsibilities) == ([], [])


# the route


def use(client: TestClient, *answers: Any) -> FakeClaude:
    claude = FakeClaude(*answers)
    reader = KeyPointsReader(cast(anthropic.Anthropic, claude), "claude-haiku-5-5")
    cast(FastAPI, client.app).state.key_points.reader = reader
    return claude


def add_application(client: TestClient, description: str | None = DESCRIPTION) -> int:
    searches = client.get("/api/searches").json()
    if not searches:
        body = {"kind": "internship", "term_season": "summer", "term_year": date.today().year + 1}
        response = client.post("/api/searches", json=body, headers=ORIGIN)
        assert response.status_code == 201, response.text
        searches = [response.json()]
    body = {"company": "Moneris", "role": "Support", "job_description": description}
    body["confirm_duplicate"] = True
    response = client.post(
        f"/api/searches/{searches[0]['id']}/applications", json=body, headers=ORIGIN
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def open_points(client: TestClient, application_id: int) -> dict[str, Any]:
    response = client.post(f"/api/applications/{application_id}/key-points", headers=ORIGIN)
    assert response.status_code == 200, response.text
    return dict(response.json())


def wait_for(client: TestClient, application_id: int) -> dict[str, Any]:
    deadline = time.monotonic() + 10
    while (points := open_points(client, application_id))["status"] == "pending":
        assert time.monotonic() < deadline, "the key points never came"
        time.sleep(0.02)
    return points


UNAVAILABLE = {
    "status": "unavailable", "requirements": [], "nice_to_have": [], "responsibilities": [],
}  # fmt: skip


def test_key_points_are_found_once(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    claude = use(client, says())
    application_id = add_application(client)

    assert open_points(client, application_id)["status"] in ("pending", "ready")
    assert wait_for(client, application_id) == {
        "status": "ready",
        **QUOTES,
        "requirements": ["1+ years of customer service", "Fluency in French and English."],
    }
    open_points(client, application_id)
    assert len(claude.requests) == 1


def test_a_changed_description_gets_new_ones(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    use(client, says(), says(requirements=["Patience"]))
    application_id = add_application(client)
    wait_for(client, application_id)

    changes = {"job_description": DESCRIPTION + "Patience."}
    client.patch(f"/api/applications/{application_id}", json=changes, headers=ORIGIN)

    assert wait_for(client, application_id)["requirements"] == ["Patience"]


@pytest.mark.parametrize("description", [None, "A short description."])
def test_a_short_description_needs_none(
    client: TestClient, sign_in: SignIn, description: str | None
) -> None:
    sign_in()
    claude = use(client)

    assert open_points(client, add_application(client, description)) == UNAVAILABLE
    assert claude.requests == []


def test_without_a_key_there_are_none(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    assert open_points(client, add_application(client)) == UNAVAILABLE


@pytest.mark.parametrize(
    "ending", [([], "refusal"), ([], "end_turn"), RuntimeError("a bug")], ids=str
)
def test_a_failure_isnt_repeated_at_every_opening(
    client: TestClient, sign_in: SignIn, ending: Any
) -> None:
    sign_in()
    claude = use(client, ending)
    application_id = add_application(client)

    assert wait_for(client, application_id) == UNAVAILABLE
    assert open_points(client, application_id) == UNAVAILABLE
    assert len(claude.requests) == 1


@pytest.mark.parametrize(
    ("status", "age"), [("failed", timedelta(hours=2)), ("pending", timedelta(minutes=3))]
)
def test_a_failed_or_lost_run_is_tried_again_later(
    client: TestClient, sign_in: SignIn, status: str, age: timedelta
) -> None:
    sign_in()
    use(client, ([], "refusal"), says())
    application_id = add_application(client)
    wait_for(client, application_id)
    with psycopg.connect(str(get_settings().database_url)) as conn:
        conn.execute("UPDATE key_points SET status = %s, started_at = now() - %s", (status, age))

    assert wait_for(client, application_id)["status"] == "ready"


def test_at_the_limit_there_are_none(
    client: TestClient, sign_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in()
    monkeypatch.setattr(service, "RUNS_PER_DAY", 1)
    claude = use(client, says())
    wait_for(client, add_application(client))

    assert open_points(client, add_application(client)) == UNAVAILABLE
    assert len(claude.requests) == 1


def test_deleting_an_application_doesnt_give_its_run_back(
    client: TestClient, sign_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in()
    monkeypatch.setattr(service, "RUNS_PER_DAY", 1)
    claude = use(client, says())
    application_id = add_application(client)
    wait_for(client, application_id)
    assert client.delete(f"/api/applications/{application_id}", headers=ORIGIN).status_code == 204

    assert open_points(client, add_application(client)) == UNAVAILABLE
    assert len(claude.requests) == 1


def test_the_demo_account_has_its_own_limit(
    client: TestClient, sign_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(DEMO_EMAIL)
    monkeypatch.setattr(service, "DEMO_RUNS_PER_DAY", 0)
    use(client)

    assert open_points(client, add_application(client)) == UNAVAILABLE


def test_the_limit_for_everyone_counts_other_users(
    client: TestClient, sign_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "RUNS_PER_30_DAYS", 1)
    use(client, says())
    sign_in("jordan@uni.ca")
    wait_for(client, add_application(client))
    sign_in("someone@else.ca")

    assert open_points(client, add_application(client)) == UNAVAILABLE


def test_key_points_are_private_to_their_user(client: TestClient, sign_in: SignIn) -> None:
    use(client, says())
    sign_in("jordan@uni.ca")
    application_id = add_application(client)
    wait_for(client, application_id)
    sign_in("someone@else.ca")

    response = client.post(f"/api/applications/{application_id}/key-points", headers=ORIGIN)
    assert response.status_code == 404


def test_key_points_need_a_session(client: TestClient) -> None:
    assert client.post("/api/applications/1/key-points", headers=ORIGIN).status_code == 401


# housekeeping


def test_only_replaced_key_points_are_deleted(db: Conn) -> None:
    user_id = add_user(db)
    search_id = insert(
        db, "searches", user_id=user_id, kind="internship", name="Summer 2027",
        term_season="summer", term_year=2027,
    )  # fmt: skip
    application_id = insert(
        db, "applications", user_id=user_id, search_id=search_id, company="Acme", role="Tester"
    )
    for number, days in enumerate((50, 40)):
        insert(
            db, "key_points", user_id=user_id, application_id=application_id,
            description_hash=bytes([number]) * 32,
            started_at=datetime.now(UTC) - timedelta(days=days),
        )  # fmt: skip

    for days in (31, 29):
        insert(
            db, "key_point_runs", user_id=user_id,
            started_at=datetime.now(UTC) - timedelta(days=days),
        )  # fmt: skip

    # the current key points stay, however old
    assert service.delete_expired(db) == {"key_points": 1, "key_point_runs": 1}

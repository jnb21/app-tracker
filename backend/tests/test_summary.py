"""The search summary: pipeline counts and "no response in 30 days" (data-model.md, section 6)."""

from typing import Any

import psycopg
from fastapi.testclient import TestClient

from app.config import get_settings
from tests.conftest import SignIn

ORIGIN = {"Origin": "https://testserver"}


def run(statement: str, params: tuple[object, ...] = ()) -> None:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        conn.execute(statement, params)


def setup(client: TestClient) -> int:
    search = int(client.post(
        "/api/searches", json={"term_season": "summer", "term_year": 2027}, headers=ORIGIN
    ).json()["id"])  # fmt: skip
    for company, stage in [("A", "applied"), ("B", "applied"), ("C", "interviewing"),
                           ("D", "saved"), ("E", "rejected"), ("Gone", "applied")]:  # fmt: skip
        body: dict[str, Any] = {"company": company, "role": "Intern", "stage": stage}
        app = client.post(f"/api/searches/{search}/applications", json=body, headers=ORIGIN)
        if company == "Gone":
            client.delete(f"/api/applications/{app.json()['id']}", headers=ORIGIN)
    return search


def test_counts_every_stage_without_the_trash(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search = setup(client)

    body = client.get(f"/api/searches/{search}/summary").json()

    assert body["total"] == 5
    assert body["counts"] == {
        "saved": 1, "applied": 2, "online_assessment": 0, "interviewing": 1,
        "offer": 0, "accepted": 0, "rejected": 1, "withdrawn": 0,
    }  # fmt: skip


def test_no_response_after_30_days_in_applied(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search = setup(client)
    run("UPDATE applications SET stage_changed_at = now() - interval '31 days' "
        "WHERE company IN ('A', 'C', 'Gone')")  # fmt: skip
    run("UPDATE applications SET stage_changed_at = now() - interval '29 days' WHERE company = 'B'")

    body = client.get(f"/api/searches/{search}/summary").json()

    # C is stalled too, but it's interviewing; Gone is in the trash; B is only 29 days in.
    assert [a["company"] for a in body["no_response"]] == ["A"]


def test_someone_elses_summary_is_404(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    search = setup(client)
    sign_in("sam@uni.ca")

    assert client.get(f"/api/searches/{search}/summary").status_code == 404

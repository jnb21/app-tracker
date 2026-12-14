"""Notes on an application (data-model.md, section 8)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SignIn

ORIGIN = {"Origin": "https://testserver"}


@pytest.fixture
def app_id(client: TestClient, sign_in: SignIn) -> int:
    sign_in()
    search = client.post(
        "/api/searches", json={"term_season": "summer", "term_year": 2027}, headers=ORIGIN
    ).json()["id"]
    body = {"company": "Shopify", "role": "Intern"}
    return int(
        client.post(f"/api/searches/{search}/applications", json=body, headers=ORIGIN).json()["id"]
    )


def add(client: TestClient, app_id: int, body: str) -> Any:
    return client.post(f"/api/applications/{app_id}/notes", json={"body": body}, headers=ORIGIN)


def test_notes_are_listed_newest_first_with_line_breaks_kept(
    client: TestClient, app_id: int
) -> None:
    add(client, app_id, "Recruiter: Sam")
    created = add(client, app_id, "  Questions:\n- system design\n- SQL  ")

    assert created.status_code == 201
    notes = client.get(f"/api/applications/{app_id}/notes").json()
    assert [n["body"] for n in notes] == ["Questions:\n- system design\n- SQL", "Recruiter: Sam"]
    assert notes[0]["edited"] is False


def test_edit_marks_the_note_edited(client: TestClient, app_id: int) -> None:
    note = add(client, app_id, "First").json()

    edited = client.patch(f"/api/notes/{note['id']}", json={"body": "Second"}, headers=ORIGIN)

    assert edited.json()["body"] == "Second"
    assert edited.json()["edited"] is True


def test_delete_is_permanent(client: TestClient, app_id: int) -> None:
    note = add(client, app_id, "Gone soon").json()

    assert client.delete(f"/api/notes/{note['id']}", headers=ORIGIN).status_code == 204
    assert client.get(f"/api/applications/{app_id}/notes").json() == []
    assert client.delete(f"/api/notes/{note['id']}", headers=ORIGIN).status_code == 404


@pytest.mark.parametrize("body", ["", "   ", "x" * 10_001])
def test_an_empty_or_huge_note_is_refused(client: TestClient, app_id: int, body: str) -> None:
    assert add(client, app_id, body).status_code == 422


def test_someone_elses_notes_are_404(client: TestClient, sign_in: SignIn, app_id: int) -> None:
    note = add(client, app_id, "Mine").json()
    sign_in("sam@uni.ca")

    for response in (
        client.get(f"/api/applications/{app_id}/notes"),
        add(client, app_id, "Sneaky"),
        client.patch(f"/api/notes/{note['id']}", json={"body": "Mine now"}, headers=ORIGIN),
        client.delete(f"/api/notes/{note['id']}", headers=ORIGIN),
    ):
        assert response.status_code == 404


def test_notes_of_an_application_in_the_trash_are_404(client: TestClient, app_id: int) -> None:
    note = add(client, app_id, "Kept with it").json()
    client.delete(f"/api/applications/{app_id}", headers=ORIGIN)

    assert client.get(f"/api/applications/{app_id}/notes").status_code == 404
    assert (
        client.patch(f"/api/notes/{note['id']}", json={"body": "x"}, headers=ORIGIN).status_code
        == 404
    )

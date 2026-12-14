"""Step 9: password reset, profile, changing the password or email, signed-in devices and
account deletion (data-model.md, sections 1 and 2)."""

from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import service as auth_service
from app.auth.cookies import COOKIE_NAME
from app.config import get_settings
from tests.conftest import SignIn
from tests.db_helpers import Conn, add_user

ORIGIN = {"Origin": "https://testserver"}
PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "a brand new passphrase"


def sql(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def last_link_token(template: str) -> str:
    [(link,)] = sql(
        "SELECT params->>'link' FROM email_outbox WHERE template = %s ORDER BY id DESC LIMIT 1",
        (template,),
    )
    return str(link).split("token=")[1]


def use(client: TestClient, session: str) -> None:
    """Act as the device holding `session`. The jar is cleared first: a login response adds its
    own cookie, and two session cookies would make the device ambiguous."""
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, session)


def outbox(template: str) -> list[tuple[Any, ...]]:
    return sql("SELECT to_address, params FROM email_outbox WHERE template = %s", (template,))


def confirmed(client: TestClient, sign_in: SignIn, email: str = "jordan@uni.ca") -> str:
    """A signed-in user whose email is confirmed (sign-in needs it). Returns the session token."""
    token = sign_in(email)
    sql("UPDATE users SET email_verified_at = now() WHERE email = %s", (email,))
    return token


def log_in(client: TestClient, email: str = "jordan@uni.ca", password: str = PASSWORD) -> Any:
    body = {"email": email, "password": password}
    return client.post("/api/auth/login", json=body, headers=ORIGIN)


# password reset


def test_a_reset_link_is_sent_only_to_an_existing_account(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    client.cookies.clear()

    answers = [
        client.post("/api/auth/password-reset/request", json={"email": e}, headers=ORIGIN)
        for e in (" Jordan@Uni.ca ", "nobody@uni.ca")
    ]

    assert [a.status_code for a in answers] == [202, 202]
    assert answers[0].json() == answers[1].json()
    assert [to for to, _ in outbox("reset_password")] == ["jordan@uni.ca"]


def test_a_reset_sets_the_password_confirms_the_email_and_signs_out_everywhere(
    client: TestClient, sign_in: SignIn
) -> None:
    session = sign_in()
    client.post("/api/auth/password-reset/request", json={"email": "jordan@uni.ca"}, headers=ORIGIN)
    token = last_link_token("reset_password")

    response = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "password": NEW_PASSWORD},
        headers=ORIGIN,
    )

    assert response.status_code == 200
    use(client, session)
    assert client.get("/api/me").status_code == 401  # the old session is gone
    assert log_in(client, password=PASSWORD).status_code == 401
    assert log_in(client, password=NEW_PASSWORD).status_code == 200  # confirmed by the reset
    again = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "password": NEW_PASSWORD},
        headers=ORIGIN,
    )
    assert again.json()["error"]["code"] == "invalid_link"


def test_a_weak_new_password_keeps_the_link_usable(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    client.post("/api/auth/password-reset/request", json={"email": "jordan@uni.ca"}, headers=ORIGIN)
    token = last_link_token("reset_password")

    weak = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "password": "short"},
        headers=ORIGIN,
    )
    strong = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "password": NEW_PASSWORD},
        headers=ORIGIN,
    )

    assert weak.json()["error"]["code"] == "password_too_short"
    assert strong.status_code == 200


def test_at_most_three_reset_emails_an_hour(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    for _ in range(5):
        client.post(
            "/api/auth/password-reset/request", json={"email": "jordan@uni.ca"}, headers=ORIGIN
        )

    assert len(outbox("reset_password")) == 3


# changing the password


def test_changing_the_password_keeps_this_device_and_signs_out_the_others(
    client: TestClient, sign_in: SignIn
) -> None:
    this_device = confirmed(client, sign_in)
    other_device = log_in(client).cookies[COOKIE_NAME]
    use(client, this_device)

    wrong = client.post(
        "/api/me/password",
        json={"current_password": "nope", "new_password": NEW_PASSWORD},
        headers=ORIGIN,
    )
    right = client.post(
        "/api/me/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers=ORIGIN,
    )

    assert wrong.json()["error"]["code"] == "wrong_password"
    assert right.status_code == 200
    assert client.get("/api/me").status_code == 200
    use(client, other_device)
    assert client.get("/api/me").status_code == 401


# changing the email


def change_email(client: TestClient, new_email: str, password: str = PASSWORD) -> Any:
    return client.post(
        "/api/me/email", json={"new_email": new_email, "password": password}, headers=ORIGIN
    )


def test_changing_the_email_needs_the_link_sent_to_the_new_address(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()

    assert change_email(client, "new@uni.ca").status_code == 202
    assert client.get("/api/me").json()["email"] == "jordan@uni.ca"  # not yet
    [(to, _)] = outbox("change_email")
    assert to == "new@uni.ca"

    confirm = client.post(
        "/api/auth/confirm-email-change",
        json={"token": last_link_token("change_email")},
        headers=ORIGIN,
    )

    assert confirm.status_code == 200
    me = client.get("/api/me").json()
    assert (me["email"], me["email_verified"]) == ("new@uni.ca", True)
    [(old_address, params)] = outbox("email_change_notice")
    assert (old_address, params["new_email"]) == ("jordan@uni.ca", "new@uni.ca")


def test_email_change_checks(client: TestClient, sign_in: SignIn) -> None:
    sign_in("sam@uni.ca")
    sign_in("jordan@uni.ca")

    assert change_email(client, "new@uni.ca", "nope").json()["error"]["code"] == "wrong_password"
    assert change_email(client, "JORDAN@uni.ca").json()["error"]["code"] == "same_email"
    assert change_email(client, "not an email").json()["error"]["code"] == "invalid_email"
    taken = change_email(client, "sam@uni.ca")  # same answer, but nothing is sent
    assert taken.status_code == 202
    assert outbox("change_email") == []


def test_an_address_taken_before_confirming_is_409(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    change_email(client, "new@uni.ca")
    sql("INSERT INTO users (email, password_hash) VALUES ('new@uni.ca', 'x')")

    confirm = client.post(
        "/api/auth/confirm-email-change",
        json={"token": last_link_token("change_email")},
        headers=ORIGIN,
    )

    assert confirm.json()["error"]["code"] == "email_taken"
    assert client.get("/api/me").json()["email"] == "jordan@uni.ca"


# the profile


def test_the_profile_changes_only_what_is_sent(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    client.patch(
        "/api/me", json={"display_name": "Jordan", "phone": "+14165551234"}, headers=ORIGIN
    )

    me = client.patch(
        "/api/me", json={"phone": None, "reminder_emails": False}, headers=ORIGIN
    ).json()

    assert (me["display_name"], me["phone"], me["reminder_emails"]) == ("Jordan", None, False)
    assert me["time_zone"] == "America/Toronto"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"time_zone": "Mars/Olympus"}, "invalid_time_zone"),
        ({"phone": "416-555-1234"}, "invalid_input"),
        ({"display_name": "x" * 101}, "invalid_input"),
    ],
)
def test_an_invalid_profile_is_refused(
    client: TestClient, sign_in: SignIn, body: dict[str, Any], code: str
) -> None:
    sign_in()

    response = client.patch("/api/me", json=body, headers=ORIGIN)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


def add_interview(client: TestClient, days: int = 5) -> None:
    search = client.post(
        "/api/searches", json={"term_season": "summer", "term_year": 2027}, headers=ORIGIN
    ).json()["id"]
    app = client.post(
        f"/api/searches/{search}/applications",
        json={"company": "Shopify", "role": "Intern"},
        headers=ORIGIN,
    ).json()
    # 18:00 UTC is mid-day in Toronto and Vancouver, so both have a "morning of" reminder
    day = (datetime.now(UTC) + timedelta(days=days)).date()
    start = datetime.combine(day, time(18, 0), UTC)
    client.post(
        f"/api/applications/{app['id']}/events",
        json={"kind": "interview", "starts_at": start.isoformat()},
        headers=ORIGIN,
    )


def morning_reminder() -> datetime:
    [(send_at,)] = sql("SELECT send_at FROM reminders WHERE kind = 'morning_of'")
    return send_at  # type: ignore[no-any-return]


def test_a_new_time_zone_moves_the_reminders_to_the_new_morning(
    client: TestClient, sign_in: SignIn
) -> None:
    sign_in()
    add_interview(client)

    client.patch("/api/me", json={"time_zone": "America/Vancouver"}, headers=ORIGIN)

    local = morning_reminder().astimezone(ZoneInfo("America/Vancouver"))
    assert (local.hour, local.minute) == (8, 0)


# signed-in devices


def test_devices_can_be_listed_and_signed_out(client: TestClient, sign_in: SignIn) -> None:
    this_device = confirmed(client, sign_in)
    other_device = log_in(client).cookies[COOKIE_NAME]
    use(client, this_device)

    sessions = client.get("/api/me/sessions").json()
    [other] = [s for s in sessions if not s["current"]]

    assert len(sessions) == 2
    assert client.delete(f"/api/me/sessions/{other['id']}", headers=ORIGIN).status_code == 204
    assert len(client.get("/api/me/sessions").json()) == 1
    use(client, other_device)
    assert client.get("/api/me").status_code == 401


def test_someone_elses_session_is_404(client: TestClient, sign_in: SignIn) -> None:
    sign_in("sam@uni.ca")
    [(sams_session,)] = sql("SELECT id FROM sessions")
    sign_in("jordan@uni.ca")

    response = client.delete(f"/api/me/sessions/{sams_session}", headers=ORIGIN)

    assert response.status_code == 404
    assert len(sql("SELECT id FROM sessions")) == 2


def test_sign_out_everywhere(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    assert client.post("/api/me/sessions/revoke-all", headers=ORIGIN).status_code == 204
    assert sql("SELECT count(*) FROM sessions") == [(0,)]


# account deletion


def test_deletion_needs_the_password(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    response = client.request("DELETE", "/api/me", json={"password": "nope"}, headers=ORIGIN)

    assert response.json()["error"]["code"] == "wrong_password"
    assert sql("SELECT deletion_requested_at FROM users") == [(None,)]


def test_deletion_starts_a_grace_period(client: TestClient, sign_in: SignIn) -> None:
    confirmed(client, sign_in)
    add_interview(client)

    response = client.request("DELETE", "/api/me", json={"password": PASSWORD}, headers=ORIGIN)

    assert response.status_code == 202
    due = datetime.fromisoformat(response.json()["deletion_due_at"])
    assert timedelta(days=6, hours=23) < due - datetime.now(UTC) <= timedelta(days=7)
    assert sql("SELECT count(*) FROM sessions") == [(0,)]
    assert {s for (s,) in sql("SELECT status FROM reminders")} == {"cancelled"}
    [(to, params)] = outbox("deletion_notice")
    assert to == "jordan@uni.ca" and params["final_date"]


def test_during_the_grace_period_only_restore_or_sign_out(
    client: TestClient, sign_in: SignIn
) -> None:
    confirmed(client, sign_in)
    add_interview(client)
    client.request("DELETE", "/api/me", json={"password": PASSWORD}, headers=ORIGIN)

    assert log_in(client).status_code == 200  # signing in still works
    assert client.get("/api/me").json()["deletion_due_at"] is not None
    blocked = client.get("/api/searches")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "deletion_pending"

    restored = client.post("/api/me/restore", headers=ORIGIN)

    assert restored.json()["deletion_due_at"] is None
    assert client.get("/api/searches").status_code == 200
    assert {s for (s,) in sql("SELECT status FROM reminders")} == {"pending"}  # planned again


def test_restore_without_a_pending_deletion_is_409(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    assert client.post("/api/me/restore", headers=ORIGIN).status_code == 409


def test_housekeeping_deletes_the_account_after_7_days(db: Conn) -> None:
    gone = add_user(db, "gone@uni.ca", deletion_requested_at=datetime.now(UTC) - timedelta(days=8))
    kept = add_user(db, "kept@uni.ca", deletion_requested_at=datetime.now(UTC) - timedelta(days=6))

    assert auth_service.delete_expired(db)["users"] == 1
    ids = [row[0] for row in db.execute("SELECT id FROM users ORDER BY id").fetchall()]
    assert gone not in ids and kept in ids

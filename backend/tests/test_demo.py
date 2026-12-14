"""The shared demo account: its sample data, its refill, and what visitors can't change."""

import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import service as auth_service
from app.auth.rate_limits import check_login_limit
from app.config import DEMO_EMAIL, DEMO_PASSWORD, get_settings
from app.demo import service as demo_service
from app.demo.sample import STAGE_WEIGHTS
from app.errors import ApiError
from app.main import app

ORIGIN = {"Origin": "https://testserver"}
Conn = psycopg.Connection[tuple[Any, ...]]


def sql(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def seed() -> int:
    """The demo account with fresh sample data, committed. Returns its id."""
    with psycopg.connect(str(get_settings().database_url)) as conn:
        demo_service.ensure_demo_account(conn)
    [(user_id,)] = sql("SELECT id FROM users WHERE email = %s", (DEMO_EMAIL,))
    return int(user_id)


@pytest.fixture
def demo(client: TestClient) -> Iterator[int]:
    """The seeded demo account, signed in on `client`. The client fixture empties the tables."""
    user_id = seed()
    response = client.post(
        "/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}, headers=ORIGIN
    )
    assert response.status_code == 200
    yield user_id


# the sample data


def test_the_sample_data_is_the_old_apps(demo: int) -> None:
    searches = sql(
        "SELECT name, term_season, term_year, archived_at IS NOT NULL, "
        "(SELECT count(*) FROM applications a WHERE a.search_id = s.id) "
        "FROM searches s WHERE user_id = %s ORDER BY term_year DESC",
        (demo,),
    )
    year = demo_service.recruiting_year(datetime.now(UTC))

    assert searches == [
        (f"Summer {year}", "summer", year, False, 40),
        (f"Summer {year - 1}", "summer", year - 1, True, 8),
    ]
    stages = {
        stage for (stage,) in sql("SELECT stage FROM applications WHERE user_id = %s", (demo,))
    }
    assert stages <= set(STAGE_WEIGHTS)


def test_every_application_has_a_consistent_history(demo: int) -> None:
    applications = sql(
        "SELECT id, stage, applied_on, stage_changed_at FROM applications WHERE user_id = %s",
        (demo,),
    )
    for application_id, stage, applied_on, stage_changed_at in applications:
        history = sql(
            "SELECT from_stage, to_stage, happened_on, recorded_at FROM stage_changes "
            "WHERE application_id = %s ORDER BY recorded_at, id",
            (application_id,),
        )
        assert history[0][:3] == (None, "applied", applied_on)
        for before, after in zip(history, history[1:], strict=False):
            assert after[0] == before[1]  # each change starts where the last one ended
            assert after[3] >= before[3]
        assert history[-1][1] == stage
        assert history[-1][3] == stage_changed_at


def test_the_coming_week_has_events_with_reminders(demo: int) -> None:
    events = sql(
        "SELECT e.id, e.kind, coalesce(e.starts_at::date, e.due_on), a.stage FROM events e "
        "JOIN applications a ON a.id = e.application_id WHERE a.user_id = %s",
        (demo,),
    )
    today = datetime.now(UTC).date()

    assert 1 <= len(events) <= demo_service.UPCOMING_EVENTS
    for event_id, kind, day, stage in events:
        assert today <= day <= today + timedelta(days=8)
        assert (kind, stage) in {
            ("online_assessment", "online_assessment"),
            ("interview", "interviewing"),
        }
        assert sql("SELECT count(*) FROM reminders WHERE event_id = %s", (event_id,))[0][0] >= 1


def test_the_account_is_ready_to_use_and_gets_no_reminder_emails(demo: int) -> None:
    [(verified, onboarded, reminders, name)] = sql(
        "SELECT email_verified_at IS NOT NULL, onboarded_at IS NOT NULL, reminder_emails, "
        "display_name FROM users WHERE id = %s",
        (demo,),
    )

    assert (verified, onboarded, reminders, name) == (True, True, False, "Demo User")


def test_a_reset_with_the_same_seed_gives_the_same_data(committed_db: Conn) -> None:
    user_id = auth_service.save_demo_user(committed_db)
    now = datetime(2026, 12, 14, 12, tzinfo=UTC)

    def snapshot() -> list[tuple[Any, ...]]:
        demo_service.reset_sample_data(committed_db, user_id, random.Random(7), now)  # noqa: S311
        return committed_db.execute(
            "SELECT company, role, stage, applied_on FROM applications ORDER BY applied_on, company"
        ).fetchall()

    assert snapshot() == snapshot()


# the refill


def test_the_data_is_refilled_only_when_most_of_it_is_gone(committed_db: Conn) -> None:
    assert demo_service.ensure_demo_account(committed_db) is True
    assert demo_service.ensure_demo_account(committed_db) is False  # 40 left

    committed_db.execute(
        "UPDATE applications SET deleted_at = now() WHERE id IN "
        "(SELECT id FROM applications ORDER BY id LIMIT 39)"
    )

    assert demo_service.ensure_demo_account(committed_db) is True
    [(left,)] = committed_db.execute(
        "SELECT count(*) FROM applications WHERE deleted_at IS NULL"
    ).fetchall()
    assert left == 48


def test_the_account_is_repaired_at_startup(committed_db: Conn) -> None:
    user_id = auth_service.save_demo_user(committed_db)
    committed_db.execute(
        "UPDATE users SET password_hash = 'x', reminder_emails = true, "
        "deletion_requested_at = now(), display_name = 'Hacked' WHERE id = %s",
        (user_id,),
    )

    assert auth_service.save_demo_user(committed_db) == user_id
    [(hash_, reminders, deleting, name)] = committed_db.execute(
        "SELECT password_hash, reminder_emails, deletion_requested_at, display_name "
        "FROM users WHERE id = %s",
        (user_id,),
    ).fetchall()
    assert (reminders, deleting, name) == (False, None, "Demo User")
    assert hash_ != "x"


@pytest.fixture
def demo_on(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APPTRACKER_DEMO_ACCOUNT", "true")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("APPTRACKER_DEMO_ACCOUNT")
    get_settings.cache_clear()


def test_the_api_creates_it_at_startup_when_turned_on(demo_on: None, client: TestClient) -> None:
    with TestClient(app, base_url="https://testserver"):
        pass

    [(count,)] = sql(
        "SELECT count(*) FROM applications a JOIN users u ON u.id = a.user_id WHERE u.email = %s",
        (DEMO_EMAIL,),
    )
    assert count == 48


# what visitors can't change


def test_me_says_it_is_the_demo(client: TestClient, demo: int) -> None:
    assert client.get("/api/me").json()["is_demo"] is True


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PATCH", "/api/me", {"display_name": "Someone"}),
        ("POST", "/api/me/password", {"current_password": DEMO_PASSWORD, "new_password": "x" * 20}),
        ("POST", "/api/me/email", {"new_email": "me@uni.ca", "password": DEMO_PASSWORD}),
        ("DELETE", "/api/me", {"password": DEMO_PASSWORD}),
        ("POST", "/api/me/sessions/revoke-all", None),
    ],
)
def test_the_shared_account_cant_be_changed(
    client: TestClient, demo: int, method: str, path: str, body: dict[str, str] | None
) -> None:
    response = client.request(method, path, json=body, headers=ORIGIN)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "demo_account"
    assert client.get("/api/me").status_code == 200  # still signed in, nothing changed


def test_visitors_see_only_their_own_device(client: TestClient, demo: int) -> None:
    other = TestClient(app, base_url="https://testserver", client=("198.51.100.9", 5000))
    other.post(
        "/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}, headers=ORIGIN
    )

    sessions = client.get("/api/me/sessions").json()

    assert [s["current"] for s in sessions] == [True]
    [(others,)] = sql("SELECT id FROM sessions WHERE host(ip) = '198.51.100.9'")
    response = client.delete(f"/api/me/sessions/{others}", headers=ORIGIN)
    assert response.status_code == 403


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/auth/password-reset/request", {"email": DEMO_EMAIL}),
        ("/api/auth/register", {"email": DEMO_EMAIL, "password": "a long enough passphrase"}),
    ],
)
def test_no_email_is_ever_sent_to_it(
    client: TestClient, demo: int, path: str, body: dict[str, str]
) -> None:
    response = client.post(path, json=body, headers=ORIGIN)

    assert response.status_code == 202  # the same answer as for anyone (decision 9)
    assert sql("SELECT count(*) FROM email_outbox") == [(0,)]


def test_failed_sign_ins_elsewhere_cant_lock_it_for_everyone(committed_db: Conn) -> None:
    for i in range(12):
        for email in (DEMO_EMAIL, "jordan@uni.ca"):
            auth_service.failed_sign_in(committed_db, email, f"198.51.100.{i}")

    check_login_limit(committed_db, DEMO_EMAIL, "203.0.113.7")  # doesn't raise
    with pytest.raises(ApiError):
        check_login_limit(committed_db, "jordan@uni.ca", "203.0.113.7")

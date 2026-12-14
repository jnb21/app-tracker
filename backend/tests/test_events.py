"""Events, their reminders, the Upcoming panel and the worker's reminder queue
(data-model.md, sections 9 and 10)."""

import threading
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.email.service import render_body
from app.email.worker import run as run_worker
from app.events.service import plan_reminders, queue_due_reminders
from tests.conftest import SignIn
from tests.db_helpers import Conn, insert
from tests.test_email_sending import FakeSender

ORIGIN = {"Origin": "https://testserver"}
TORONTO = ZoneInfo("America/Toronto")


def sql(statement: str, params: tuple[object, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        cursor = conn.execute(statement, params)
        return cursor.fetchall() if cursor.description else []


def at(day: date, hour: int, zone: ZoneInfo = TORONTO) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=zone)


# ① planning: the times alone

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def test_a_timed_event_is_reminded_48h_before_and_at_8_on_the_day() -> None:
    interview = at(date(2026, 12, 20), 14)

    assert plan_reminders(interview, None, "America/Toronto", NOW) == [
        ("before_48h", interview - timedelta(hours=48)),
        ("morning_of", at(date(2026, 12, 20), 8)),
    ]


def test_an_event_before_8_gets_no_morning_reminder() -> None:
    early = at(date(2026, 12, 20), 7)

    assert [kind for kind, _ in plan_reminders(early, None, "America/Toronto", NOW)] == [
        "before_48h"
    ]


def test_an_all_day_event_is_reminded_at_8_two_days_before_and_on_the_day() -> None:
    assert plan_reminders(None, date(2026, 12, 20), "America/Vancouver", NOW) == [
        ("before_48h", at(date(2026, 12, 18), 8, ZoneInfo("America/Vancouver"))),
        ("morning_of", at(date(2026, 12, 20), 8, ZoneInfo("America/Vancouver"))),
    ]


def test_8am_follows_daylight_saving_time() -> None:
    """March 14, 2027: clocks jump forward in Toronto, so 8:00 is 12:00 UTC, not 13:00."""
    [_, (_, morning)] = plan_reminders(None, date(2027, 3, 14), "America/Toronto", NOW)

    assert morning.astimezone(UTC).hour == 12


def test_reminders_already_past_are_left_out() -> None:
    tomorrow = at(date(2026, 12, 14), 14)  # 31 h away: 48 h before has passed

    assert [kind for kind, _ in plan_reminders(tomorrow, None, "America/Toronto", NOW)] == [
        "morning_of"
    ]
    assert plan_reminders(NOW - timedelta(days=1), None, "America/Toronto", NOW) == []


# the API


@pytest.fixture
def app_id(client: TestClient, sign_in: SignIn) -> int:
    sign_in()
    search = client.post(
        "/api/searches", json={"term_season": "summer", "term_year": 2027}, headers=ORIGIN
    ).json()["id"]
    body = {"company": "Shopify", "role": "Backend Intern"}
    response = client.post(f"/api/searches/{search}/applications", json=body, headers=ORIGIN)
    return int(response.json()["id"])


def search_of(app_id: int) -> int:
    return int(sql("SELECT search_id FROM applications WHERE id = %s", (app_id,))[0][0])


def add(client: TestClient, app_id: int, **body: Any) -> Any:
    return client.post(f"/api/applications/{app_id}/events", json=body, headers=ORIGIN)


def in_days(days: int, hour: int = 14) -> datetime:
    return at(datetime.now(TORONTO).date() + timedelta(days=days), hour)


def test_adding_an_event_plans_its_reminders(client: TestClient, app_id: int) -> None:
    interview = in_days(5)

    response = add(client, app_id, kind="interview", starts_at=interview.isoformat(),
                   link="https://meet.example.com/abc")  # fmt: skip

    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["link"]) == ("scheduled", "https://meet.example.com/abc")
    assert [(r["kind"], r["status"]) for r in body["reminders"]] == [
        ("before_48h", "pending"),
        ("morning_of", "pending"),
    ]
    assert datetime.fromisoformat(body["reminders"][0]["send_at"]) == interview - timedelta(
        hours=48
    )


def test_a_past_event_can_be_logged_without_reminders(client: TestClient, app_id: int) -> None:
    body = add(client, app_id, kind="online_assessment", due_on="2026-11-02").json()

    assert body["reminders"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "interview"},  # no time
        {"kind": "interview", "starts_at": "2027-01-05T14:00:00-05:00", "due_on": "2027-01-05"},
        {"kind": "interview", "starts_at": "2027-01-05T14:00:00"},  # no time zone
        {"kind": "party", "due_on": "2027-01-05"},
        {"kind": "other", "due_on": "2027-01-05", "link": "javascript:alert(1)"},
    ],
)
def test_an_invalid_event_is_refused(client: TestClient, app_id: int, body: Any) -> None:
    assert add(client, app_id, **body).status_code == 422


def test_rescheduling_replaces_pending_reminders_and_keeps_sent_ones(
    client: TestClient, app_id: int
) -> None:
    event = add(client, app_id, kind="interview", starts_at=in_days(5).isoformat()).json()
    sql("UPDATE reminders SET status = 'queued' WHERE kind = 'before_48h'")  # already sent

    moved = client.patch(
        f"/api/events/{event['id']}", json={"starts_at": in_days(9).isoformat()}, headers=ORIGIN
    ).json()

    reminders = {r["kind"]: r for r in moved["reminders"]}
    assert reminders["before_48h"]["status"] == "queued"  # kept, not sent twice
    assert reminders["morning_of"]["status"] == "pending"
    assert datetime.fromisoformat(reminders["morning_of"]["send_at"]) == in_days(9, hour=8)


def test_switching_to_an_all_day_event(client: TestClient, app_id: int) -> None:
    event = add(client, app_id, kind="online_assessment", starts_at=in_days(5).isoformat()).json()
    day = str(datetime.now(TORONTO).date() + timedelta(days=6))

    moved = client.patch(f"/api/events/{event['id']}", json={"due_on": day}, headers=ORIGIN).json()

    assert (moved["starts_at"], moved["due_on"]) == (None, day)


def test_cancelling_stops_reminders_and_rescheduling_brings_them_back(
    client: TestClient, app_id: int
) -> None:
    event = add(client, app_id, kind="interview", starts_at=in_days(5).isoformat()).json()
    url = f"/api/events/{event['id']}"

    cancelled = client.patch(url, json={"status": "cancelled"}, headers=ORIGIN).json()
    back = client.patch(url, json={"status": "scheduled"}, headers=ORIGIN).json()

    assert {r["status"] for r in cancelled["reminders"]} == {"cancelled"}
    assert {r["status"] for r in back["reminders"]} == {"pending"}


def test_deleting_an_event_deletes_its_reminders(client: TestClient, app_id: int) -> None:
    event = add(client, app_id, kind="interview", starts_at=in_days(5).isoformat()).json()

    assert client.delete(f"/api/events/{event['id']}", headers=ORIGIN).status_code == 204
    assert sql("SELECT count(*) FROM reminders") == [(0,)]


def test_events_are_listed_soonest_first(client: TestClient, app_id: int) -> None:
    add(client, app_id, kind="interview", starts_at=in_days(9).isoformat())
    add(client, app_id, kind="online_assessment", due_on=str(in_days(3).date()))

    events = client.get(f"/api/applications/{app_id}/events").json()

    assert [e["kind"] for e in events] == ["online_assessment", "interview"]


def test_the_upcoming_panel(client: TestClient, app_id: int) -> None:
    add(client, app_id, kind="interview", starts_at=in_days(2).isoformat(), title="Final round")
    add(client, app_id, kind="online_assessment", due_on=str(in_days(1).date()))
    add(client, app_id, kind="offer_deadline", due_on=str(in_days(20).date()))  # too far
    done = add(client, app_id, kind="other", due_on=str(in_days(3).date())).json()
    client.patch(f"/api/events/{done['id']}", json={"status": "done"}, headers=ORIGIN)

    upcoming = client.get(f"/api/searches/{search_of(app_id)}/events").json()
    later = client.get(f"/api/searches/{search_of(app_id)}/events", params={"days": 30}).json()

    assert [(e["kind"], e["company"]) for e in upcoming] == [
        ("online_assessment", "Shopify"),
        ("interview", "Shopify"),
    ]
    assert len(later) == 3


def test_someone_elses_events_are_404(client: TestClient, sign_in: SignIn, app_id: int) -> None:
    event = add(client, app_id, kind="interview", starts_at=in_days(5).isoformat()).json()
    sign_in("sam@uni.ca")

    for response in (
        client.get(f"/api/applications/{app_id}/events"),
        add(client, app_id, kind="other", due_on="2026-12-01"),
        client.patch(f"/api/events/{event['id']}", json={"title": "Mine"}, headers=ORIGIN),
        client.delete(f"/api/events/{event['id']}", headers=ORIGIN),
        client.get(f"/api/searches/{search_of(app_id)}/events"),
    ):
        assert response.status_code == 404


# ② the worker's queue


def due_reminder(
    db: Conn,
    *,
    starts_at: datetime | None = None,
    due_on: date | None = None,
    event_status: str = "scheduled",
    verified: bool = True,
    reminder_emails: bool = True,
    deleted: bool = False,
) -> int:
    """A user, application, event and a reminder whose time has come."""
    user = insert(db, "users", email="jordan@uni.ca", password_hash="x",
                  reminder_emails=reminder_emails,
                  email_verified_at=datetime.now(UTC) if verified else None)  # fmt: skip
    search = insert(db, "searches", user_id=user, kind="internship", name="Summer 2027",
                    term_season="summer", term_year=2027)  # fmt: skip
    application = insert(db, "applications", user_id=user, search_id=search, company="Shopify",
                         role="Backend Intern",
                         deleted_at=datetime.now(UTC) if deleted else None)  # fmt: skip
    if starts_at is None and due_on is None:
        starts_at = datetime.now(UTC) + timedelta(hours=47)
    event = insert(db, "events", application_id=application, kind="interview",
                   starts_at=starts_at, due_on=due_on, status=event_status,
                   link="https://meet.example.com/abc")  # fmt: skip
    return insert(db, "reminders", application_id=application, event_id=event,
                  kind="before_48h", send_at=datetime.now(UTC) - timedelta(minutes=1))  # fmt: skip


def status(db: Conn, reminder_id: int) -> str:
    row = db.execute("SELECT status FROM reminders WHERE id = %s", (reminder_id,)).fetchone()
    assert row is not None
    return str(row[0])


def test_a_due_reminder_becomes_an_email(committed_db: Conn) -> None:
    reminder = due_reminder(committed_db)

    assert queue_due_reminders(committed_db) == 1

    assert status(committed_db, reminder) == "queued"
    rows: list[tuple[Any, ...]] = committed_db.execute(
        "SELECT template, to_address, subject, params, reminder_id FROM email_outbox"
    ).fetchall()
    [(template, to, subject, params, linked)] = rows
    assert (template, to, linked) == ("reminder", "jordan@uni.ca", reminder)
    assert subject.startswith("Reminder: Interview with Shopify on ")
    body = render_body(template, params)
    assert "Interview with Shopify (Backend Intern)" in body
    assert "Link: https://meet.example.com/abc" in body


@pytest.mark.parametrize(
    ("setup", "expected"),
    [
        ({"event_status": "cancelled"}, "cancelled"),
        ({"deleted": True}, "cancelled"),
        ({"verified": False}, "skipped"),
        ({"reminder_emails": False}, "skipped"),
        ({"starts_at": datetime.now(UTC) - timedelta(hours=1)}, "missed"),
        ({"due_on": date(2026, 11, 1)}, "missed"),
    ],
)
def test_a_reminder_no_longer_worth_sending_gets_no_email(
    committed_db: Conn, setup: dict[str, Any], expected: str
) -> None:
    reminder = due_reminder(committed_db, **setup)

    queue_due_reminders(committed_db)

    assert status(committed_db, reminder) == expected
    assert committed_db.execute("SELECT count(*) FROM email_outbox").fetchone() == (0,)


def test_a_reminder_not_yet_due_waits(committed_db: Conn) -> None:
    reminder = due_reminder(committed_db)
    committed_db.execute("UPDATE reminders SET send_at = now() + interval '1 hour'")

    assert queue_due_reminders(committed_db) == 0
    assert status(committed_db, reminder) == "pending"


def test_the_worker_queues_and_sends_a_reminder(committed_db: Conn) -> None:
    due_reminder(committed_db)
    stop = threading.Event()

    class StopWhenSent(FakeSender):
        def send(self, to_address: str, subject: str, body: str) -> str:
            stop.set()
            return super().send(to_address, subject, body)

    sender = StopWhenSent()
    threading.Timer(5, stop.set).start()  # a safety net if nothing is sent

    run_worker(str(get_settings().database_url), sender, stop)

    [(to, subject, body)] = sender.sent
    assert to == "jordan@uni.ca"
    assert "Shopify" in subject and "Shopify" in body

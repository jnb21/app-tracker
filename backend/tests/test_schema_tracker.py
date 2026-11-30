"""The database itself enforces the tracker and email rules from docs/data-model.md.

Each test writes through the `db` fixture, whose changes are rolled back afterwards.
"""

import pytest
from psycopg import errors, sql

from tests.db_helpers import Conn, add_user, insert, rejects


def add_search(db: Conn, user_id: int, year: int = 2027) -> int:
    return insert(
        db,
        "searches",
        user_id=user_id,
        kind="internship",
        name="Summer",
        term_season="summer",
        term_year=year,
    )


def add_application(db: Conn, user_id: int, search_id: int, **columns: object) -> int:
    return insert(
        db,
        "applications",
        user_id=user_id,
        search_id=search_id,
        company="Shopify",
        role="Intern",
        **columns,
    )


def add_event(db: Conn, application_id: int) -> int:
    return insert(
        db, "events", application_id=application_id, kind="interview", starts_at="2030-01-01T14:00Z"
    )


def count(db: Conn, table: str) -> int:
    row = db.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))).fetchone()
    assert row is not None
    return int(str(row[0]))


# searches


def test_internship_search_needs_a_term_and_full_time_has_none(db: Conn) -> None:
    user_id = add_user(db)
    base = {"user_id": user_id, "name": "My search"}

    rejects(db, errors.CheckViolation, "searches", **base, kind="internship")
    rejects(
        db,
        errors.CheckViolation,
        "searches",
        **base,
        kind="full_time",
        term_season="fall",
        term_year=2027,
    )
    insert(db, "searches", **base, kind="full_time")


def test_one_internship_search_per_term(db: Conn) -> None:
    user_id = add_user(db)
    add_search(db, user_id, 2027)

    rejects(
        db,
        errors.UniqueViolation,
        "searches",
        user_id=user_id,
        kind="internship",
        name="Again",
        term_season="summer",
        term_year=2027,
    )


def test_term_year_starts_in_2016(db: Conn) -> None:
    user_id = add_user(db)
    add_search(db, user_id, 2016)

    rejects(
        db,
        errors.CheckViolation,
        "searches",
        user_id=user_id,
        kind="internship",
        name="Old",
        term_season="fall",
        term_year=2015,
    )


# applications


def test_application_cannot_point_to_someone_elses_search(db: Conn) -> None:
    jordan = add_user(db, "jordan@uni.ca")
    other = add_user(db, "other@uni.ca")
    others_search = add_search(db, other)

    rejects(
        db,
        errors.ForeignKeyViolation,
        "applications",
        user_id=jordan,
        search_id=others_search,
        company="Shopify",
        role="Intern",
    )


@pytest.mark.parametrize(
    "column, value",
    [("stage", "ghosted"), ("work_mode", "office"), ("posting_url", "shopify.com/jobs")],
)
def test_application_rejects_unknown_values(db: Conn, column: str, value: str) -> None:
    user_id = add_user(db)
    search_id = add_search(db, user_id)

    rejects(
        db,
        errors.CheckViolation,
        "applications",
        user_id=user_id,
        search_id=search_id,
        company="Shopify",
        role="Intern",
        **{column: value},
    )


def test_duplicate_keys_ignore_case_and_spaces(db: Conn) -> None:
    user_id = add_user(db)
    search_id = add_search(db, user_id)
    app_id = insert(
        db,
        "applications",
        user_id=user_id,
        search_id=search_id,
        company="  Shopify ",
        role="Backend INTERN",
    )

    row = db.execute(
        "SELECT company_key, role_key, stage FROM applications WHERE id = %s", (app_id,)
    ).fetchone()

    assert row == ("shopify", "backend intern", "applied")


def test_search_with_applications_cannot_be_deleted(db: Conn) -> None:
    user_id = add_user(db)
    search_id = add_search(db, user_id)
    add_application(db, user_id, search_id)

    with pytest.raises(errors.ForeignKeyViolation), db.transaction():
        db.execute("DELETE FROM searches WHERE id = %s", (search_id,))


def test_deleting_a_user_removes_everything_they_own(db: Conn) -> None:
    user_id = add_user(db)
    search_id = add_search(db, user_id)
    app_id = add_application(db, user_id, search_id)
    insert(db, "stage_changes", application_id=app_id, to_stage="applied", happened_on="2027-01-10")
    insert(db, "notes", application_id=app_id, body="Recruiter: Sam")
    event_id = add_event(db, app_id)
    reminder_id = insert(
        db,
        "reminders",
        application_id=app_id,
        event_id=event_id,
        kind="morning_of",
        send_at="2030-01-01T13:00Z",
    )
    insert(
        db,
        "email_outbox",
        user_id=user_id,
        reminder_id=reminder_id,
        template="reminder",
        to_address="jordan@uni.ca",
        subject="Interview today",
    )

    db.execute("DELETE FROM users WHERE id = %s", (user_id,))

    tables = [
        "searches",
        "applications",
        "stage_changes",
        "notes",
        "events",
        "reminders",
        "email_outbox",
    ]
    assert {table: count(db, table) for table in tables} == dict.fromkeys(tables, 0)


# stage_changes and notes


def test_stage_change_must_change_the_stage(db: Conn) -> None:
    user_id = add_user(db)
    app_id = add_application(db, user_id, add_search(db, user_id))
    insert(db, "stage_changes", application_id=app_id, to_stage="applied", happened_on="2027-01-10")

    rejects(
        db,
        errors.CheckViolation,
        "stage_changes",
        application_id=app_id,
        from_stage="applied",
        to_stage="applied",
        happened_on="2027-01-11",
    )


def test_note_cannot_be_blank(db: Conn) -> None:
    user_id = add_user(db)
    app_id = add_application(db, user_id, add_search(db, user_id))

    rejects(db, errors.CheckViolation, "notes", application_id=app_id, body="   ")


# events, reminders and email_outbox


def test_event_has_a_time_or_a_day_but_not_both(db: Conn) -> None:
    user_id = add_user(db)
    app_id = add_application(db, user_id, add_search(db, user_id))
    base = {"application_id": app_id, "kind": "online_assessment"}

    rejects(db, errors.CheckViolation, "events", **base)
    rejects(
        db,
        errors.CheckViolation,
        "events",
        **base,
        starts_at="2030-01-01T14:00Z",
        due_on="2030-01-01",
    )
    insert(db, "events", **base, due_on="2030-01-01")


def test_only_follow_up_reminders_have_no_event(db: Conn) -> None:
    user_id = add_user(db)
    app_id = add_application(db, user_id, add_search(db, user_id))
    base = {"application_id": app_id, "send_at": "2030-01-01T13:00Z"}

    rejects(db, errors.CheckViolation, "reminders", **base, kind="morning_of")
    rejects(
        db,
        errors.CheckViolation,
        "reminders",
        **base,
        kind="follow_up",
        event_id=add_event(db, app_id),
    )
    insert(db, "reminders", **base, kind="follow_up")


def test_one_reminder_of_each_kind_per_event(db: Conn) -> None:
    user_id = add_user(db)
    app_id = add_application(db, user_id, add_search(db, user_id))
    reminder = {
        "application_id": app_id,
        "event_id": add_event(db, app_id),
        "send_at": "2030-01-01T13:00Z",
    }
    insert(db, "reminders", **reminder, kind="morning_of")

    rejects(db, errors.UniqueViolation, "reminders", **reminder, kind="morning_of")


def test_one_email_per_reminder(db: Conn) -> None:
    user_id = add_user(db)
    app_id = add_application(db, user_id, add_search(db, user_id))
    reminder_id = insert(
        db,
        "reminders",
        application_id=app_id,
        event_id=add_event(db, app_id),
        kind="morning_of",
        send_at="2030-01-01T13:00Z",
    )
    email = {
        "user_id": user_id,
        "template": "reminder",
        "to_address": "jordan@uni.ca",
        "subject": "Today",
    }
    insert(db, "email_outbox", **email, reminder_id=reminder_id)

    rejects(db, errors.UniqueViolation, "email_outbox", **email, reminder_id=reminder_id)
    rejects(
        db, errors.CheckViolation, "email_outbox", **email
    )  # a reminder email needs its reminder

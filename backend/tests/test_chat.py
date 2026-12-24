"""The chat: lookups that only read the user's own applications, the loop, the limits (decision 17).

Claude is replaced by a scripted client: these tests are about our code, never about the model."""

import json
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from uuid import uuid4

import anthropic
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.models import CurrentUser
from app.chat import assistant as assistant_module
from app.chat import repository, service
from app.chat.assistant import Assistant
from app.chat.lookups import MAX_ROWS, Lookups
from app.config import DEMO_EMAIL
from app.db import Pool
from app.jobsearch import service as job_search_service
from tests.conftest import SignIn
from tests.db_helpers import Conn, add_user, insert
from tests.test_job_search import user_id_of
from tests.test_posting_agent import FakeClaude

ORIGIN = {"Origin": "https://testserver"}
NO_FILTER: dict[str, Any] = {
    "company": None, "role": None, "location": None, "search": None, "stages": [],
    "work_mode": None, "applied_from": None, "applied_to": None, "mentions": [],
    "mentions_all": False, "oldest_first": False,
}  # fmt: skip


def looks(name: str, **arguments: Any) -> tuple[list[dict[str, Any]], str]:
    call = {"type": "tool_use", "id": "toolu_1", "name": name, "input": arguments}
    return [{"type": "text", "text": "Let me look."}, call], "tool_use"


def finds(**filters: Any) -> tuple[list[dict[str, Any]], str]:
    return looks("find_applications", **{**NO_FILTER, **filters})


def says(answer: str, *ids: int) -> tuple[list[dict[str, Any]], str]:
    text = json.dumps({"answer": answer, "application_ids": ids})
    return [{"type": "text", "text": text}], "end_turn"


def add_application(db: Conn, user_id: int, company: str = "Acme", **columns: Any) -> int:
    row = db.execute("SELECT id FROM searches WHERE user_id = %s", (user_id,)).fetchone()
    search_id = row[0] if row else insert(
        db, "searches", user_id=user_id, kind="internship", name="Summer 2027",
        term_season="summer", term_year=2027,
    )  # fmt: skip
    values = {"role": "Developer", "stage": "applied", "applied_on": date(2026, 12, 1), **columns}
    return insert(
        db, "applications", user_id=user_id, search_id=search_id, company=company, **values
    )


# lookups


@pytest.fixture
def user(client: TestClient, sign_in: SignIn, committed_db: Conn) -> CurrentUser:
    sign_in("jordan@uni.ca")
    return CurrentUser(
        id=user_id_of(committed_db, "jordan@uni.ca"), email="jordan@uni.ca", display_name=None,
        mode="internship", time_zone="America/Toronto", phone=None, reminder_emails=True,
        email_verified_at=None, onboarded_at=None, deletion_requested_at=None, session_id=1,
    )  # fmt: skip


@pytest.fixture
def lookups(client: TestClient, user: CurrentUser) -> Lookups:
    pool: Pool = cast(FastAPI, client.app).state.pool
    return Lookups(pool, user, None, date(2026, 12, 24))


def found(lookups: Lookups, **filters: Any) -> tuple[int, str]:
    text, failed = lookups.run("find_applications", {**NO_FILTER, **filters})
    assert not failed, text
    return int(text.split("\n")[0].removeprefix("Total: ")), text


def test_filters(lookups: Lookups, committed_db: Conn) -> None:
    me = lookups.user.id
    add_application(committed_db, me, "Borealis", location="Montreal, QC", work_mode="hybrid")
    add_application(committed_db, me, "100% Remote", stage="rejected", applied_on=date(2026, 11, 1))
    add_application(committed_db, me, "Saved Inc", stage="saved", applied_on=None)

    assert found(lookups)[0] == 3
    assert found(lookups, company="boreal")[0] == 1
    assert found(lookups, company="0%")[0] == 1  # % isn't a wildcard
    assert found(lookups, company="_")[0] == 0
    assert found(lookups, company=" ")[0] == 3  # an empty filter isn't one
    assert found(lookups, location="montreal", work_mode="hybrid")[0] == 1
    assert found(lookups, search="2027")[0] == 3
    assert found(lookups, stages=["saved", "rejected"])[0] == 2
    assert found(lookups, applied_from="2026-11-01", applied_to="2026-11-30")[0] == 1
    text = found(lookups)[1]
    assert "By stage: 1 saved, 1 applied, 1 rejected" in text
    assert "| 2026-11-01, 53 days ago |" in text
    assert text.index("Borealis") < text.index("100% Remote")
    text = found(lookups, oldest_first=True)[1]
    assert text.index("100% Remote") < text.index("Borealis") < text.index("Saved Inc")


def test_words_in_descriptions(lookups: Lookups, committed_db: Conn) -> None:
    me = lookups.user.id
    for company, text in {
        "Cee": "We write C.",
        "Plus": "We write C++, and Java.",
        "Sharp": "C#/.NET and night shifts",
        "Script": "JavaScript only",
    }.items():
        add_application(committed_db, me, company, job_description=text)
    add_application(committed_db, me, "Empty")

    def companies(*mentions: str, every: bool = False) -> set[str]:
        _, text = found(lookups, mentions=mentions, mentions_all=every)
        return {c for c in ("Cee", "Plus", "Sharp", "Script", "Empty") if f"| {c} |" in text}

    assert companies("C++") == {"Plus"}
    assert companies("c#") == {"Sharp"}
    assert companies("Java") == {"Plus"}
    assert companies("night shift") == {"Sharp"}
    assert companies("Java", "JavaScript") == {"Plus", "Script"}
    assert companies("Java", "C++", every=True) == {"Plus"}
    text = found(lookups, mentions=["shift", "C#"])[1]
    assert text.count("mentioned in: C#/.NET and night shifts") == 1  # said once for both words
    assert "mentioned in: We write C++, and Java." in found(lookups, mentions=["c++"])[1]
    assert "Without a saved description: 1" in found(lookups)[1]


def test_the_total_counts_what_the_list_leaves_out(lookups: Lookups, committed_db: Conn) -> None:
    for n in range(MAX_ROWS + 2):
        add_application(committed_db, lookups.user.id, f"Company {n}")

    total, text = found(lookups)

    assert total == MAX_ROWS + 2
    assert "… and 2 more, not listed" in text
    assert len(lookups.seen) == MAX_ROWS


def test_reading_one_application(lookups: Lookups, committed_db: Conn) -> None:
    mine = add_application(committed_db, lookups.user.id, job_description="Fix toasters.")
    insert(committed_db, "stage_changes", application_id=mine, to_stage="applied",
           happened_on=date(2026, 12, 1))  # fmt: skip
    insert(committed_db, "notes", application_id=mine, body="my secret")
    # 02:30 on the 30th in UTC is still the evening of the 29th in Toronto.
    insert(committed_db, "events", application_id=mine, kind="interview",
           starts_at=datetime(2026, 12, 30, 2, 30, tzinfo=UTC))  # fmt: skip

    text, failed = lookups.run("read_application", {"application_id": mine})

    assert not failed
    assert "<job_description>\nFix toasters.\n</job_description>" in text
    assert "applied on 2026-12-01" in text
    assert "interview on Tuesday 2026-12-29 at 21:30 (scheduled)" in text
    assert "secret" not in text  # personal notes never reach the AI
    on_the_day, _ = lookups.run(
        "find_events", {"first_day": "2026-12-29", "last_day": "2026-12-29"}
    )
    after, _ = lookups.run("find_events", {"first_day": "2026-12-30", "last_day": None})
    assert (on_the_day.split("\n")[0], after) == ("Total: 1", "Total: 0")


def test_no_lookup_shows_someone_elses_data(lookups: Lookups, committed_db: Conn) -> None:
    other = add_user(committed_db, "other@uni.ca")
    theirs = add_application(committed_db, other, "Theirs", job_description="Python and secrets")
    insert(committed_db, "events", application_id=theirs, kind="interview", due_on="2026-12-29")
    while job_search_service.index_changed(committed_db):
        pass

    assert found(lookups, mentions=["python"])[0] == 0
    assert lookups.run("read_application", {"application_id": theirs}) == (
        "No application has this id.", True,
    )  # fmt: skip
    assert lookups.run("search_descriptions", {"text": "python secrets"})[0] == (
        "No job description is saved."
    )
    assert lookups.run("find_events", {"first_day": None, "last_day": None})[0] == "Total: 0"
    assert lookups.seen == set()


def test_a_bad_request_is_an_answer_too(lookups: Lookups) -> None:
    for name, arguments in [
        ("delete_application", {"application_id": 1}),
        ("find_applications", {"stages": "all"}),
        ("read_application", {"application_id": 2**70}),
        ("find_events", "tomorrow"),
        ("find_applications", {**NO_FILTER, "company": "\x00"}),
    ]:
        assert lookups.run(name, arguments)[1] or name == "read_application"


def test_lookups_cant_write(lookups: Lookups) -> None:
    with (
        pytest.raises(psycopg.errors.ReadOnlySqlTransaction),
        lookups.pool.connection() as conn,
    ):
        repository.be_read_only(conn)
        conn.execute("DELETE FROM applications")
    with lookups.pool.connection() as conn:  # only for that transaction, not the connection
        conn.execute("DELETE FROM applications")


# the loop


def ask_assistant(lookups: Lookups, *answers: Any) -> tuple[assistant_module.Answer, FakeClaude]:
    claude = FakeClaude(*answers)
    assistant = Assistant(cast(anthropic.Anthropic, claude), "claude-haiku-5-5")
    return assistant.answer("Which ones?", [], date(2026, 12, 24), lookups), claude


def test_only_applications_it_looked_up_are_sources(lookups: Lookups, committed_db: Conn) -> None:
    mine = add_application(committed_db, lookups.user.id)
    unseen = add_application(committed_db, lookups.user.id, "Unseen", stage="rejected")

    answer, claude = ask_assistant(
        lookups, finds(stages=["applied"]), says(" Acme. ", mine, unseen, 999, mine)
    )

    assert (answer.text, answer.application_ids) == ("Acme.", [mine])
    assert (answer.input_tokens, answer.output_tokens) == (200, 20)
    assert claude.last_result()["content"].startswith("Total: 1")
    assert "Today is Thursday 2026-12-24" in claude.requests[0]["system"]


@pytest.mark.parametrize(
    "reply",
    [
        anthropic.APIConnectionError(request=cast(Any, None)),
        ([{"type": "text", "text": "not JSON"}], "end_turn"),
        ([], "refusal"),
        ([], "end_turn"),
        says("  "),
    ],
)
def test_no_answer(lookups: Lookups, reply: Any) -> None:
    assert ask_assistant(lookups, reply)[0].text is None


def test_the_loop_ends(lookups: Lookups, monkeypatch: pytest.MonkeyPatch) -> None:
    steps = assistant_module.MAX_STEPS
    answer, claude = ask_assistant(lookups, *[finds()] * (steps + 1))
    assert (answer.text, len(claude.requests)) == (None, steps)

    monkeypatch.setattr(assistant_module, "MAX_SECONDS", -1)
    answer, claude = ask_assistant(lookups, finds())
    assert (answer.text, len(claude.requests)) == (None, 0)


# the routes


def use(client: TestClient, *answers: Any) -> FakeClaude:
    claude = FakeClaude(*answers)
    assistant = Assistant(cast(anthropic.Anthropic, claude), "claude-haiku-5-5")
    cast(FastAPI, client.app).state.chat.assistant = assistant
    return claude


def ask(client: TestClient, conversation: str, question: str = "How many?") -> Any:
    body = {"conversation_id": conversation, "question": question}
    return client.post("/api/chat/questions", json=body, headers=ORIGIN)


def read(client: TestClient, conversation: str) -> list[dict[str, Any]]:
    """The conversation, once its last question is no longer pending."""
    for _ in range(100):
        questions: list[dict[str, Any]] = client.get(
            f"/api/chat/conversations/{conversation}"
        ).json()
        if not questions or questions[-1]["status"] != "pending":
            return questions
        time.sleep(0.02)
    raise AssertionError("still pending")


def test_a_conversation(client: TestClient, user: CurrentUser, committed_db: Conn) -> None:
    mine = add_application(committed_db, user.id)
    claude = use(client, finds(), says("One.", mine), says("Acme."))
    conversation = str(uuid4())

    response = ask(client, conversation)
    assert (response.status_code, response.json()["status"]) == (202, "pending")
    [question] = read(client, conversation)
    assert (question["status"], question["answer"]) == ("ready", "One.")
    [source] = question["sources"]
    assert (source["application_id"], source["company"]) == (mine, "Acme")

    ask(client, conversation, "Which one?")
    assert read(client, conversation)[-1]["answer"] == "Acme."
    [message] = claude.requests[-1]["messages"]
    assert "Student: How many?\nYou: One.\n" in message["content"]
    assert message["content"].endswith("Question: Which one?")

    committed_db.execute("DELETE FROM applications WHERE id = %s", (mine,))
    assert read(client, conversation)[0]["sources"] == []


def test_a_conversation_is_private(client: TestClient, sign_in: SignIn) -> None:
    sign_in("one@uni.ca")
    use(client, says("Private."), says("Hello."))
    conversation = str(uuid4())
    ask(client, conversation)
    read(client, conversation)

    sign_in("two@uni.ca")
    assert read(client, conversation) == []
    claude = use(client, says("Hello."))
    ask(client, conversation)  # the same id doesn't give Claude the other user's questions
    read(client, conversation)
    assert claude.requests[0]["messages"][0]["content"] == "How many?"


def test_a_failure_is_shown(client: TestClient, user: CurrentUser) -> None:
    use(client, RuntimeError("a bug"))
    conversation = str(uuid4())
    ask(client, conversation)
    [question] = read(client, conversation)
    assert (question["status"], question["answer"]) == ("failed", None)


def test_a_lost_question_is_shown_as_failed(
    client: TestClient, user: CurrentUser, committed_db: Conn
) -> None:
    conversation = uuid4()
    insert(committed_db, "chat_questions", user_id=user.id, conversation_id=conversation,
           question="?", created_at=datetime.now(UTC) - timedelta(minutes=5))  # fmt: skip
    assert read(client, str(conversation))[0]["status"] == "failed"


def test_refused_requests(client: TestClient, sign_in: SignIn) -> None:
    assert ask(client, str(uuid4())).status_code == 401
    assert client.get(f"/api/chat/conversations/{uuid4()}").status_code == 401
    sign_in("jordan@uni.ca")
    assert ask(client, str(uuid4())).json()["error"]["code"] == "chat_unavailable"  # no API key
    use(client)
    assert ask(client, "1").status_code == 422
    assert ask(client, str(uuid4()), "  ").status_code == 422
    assert ask(client, str(uuid4()), "a" * 1001).status_code == 422


def test_limits(client: TestClient, committed_db: Conn, sign_in: SignIn,
                monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    def code() -> int:
        return int(ask(client, str(uuid4())).status_code)

    def add(email: str, count: int, **columns: Any) -> None:
        for _ in range(count):
            insert(committed_db, "chat_questions", user_id=user_id_of(committed_db, email),
                   conversation_id=uuid4(), question="?", **columns)  # fmt: skip

    use(client, *[says("Hi.")] * 5)
    for email, count, status in [
        ("one@uni.ca", service.MAX_PENDING, "pending"),
        (DEMO_EMAIL, service.DEMO_PER_DAY, "failed"),
        ("two@uni.ca", service.PER_DAY, "failed"),
    ]:
        sign_in(email)
        add(email, count - 1, status=status)
        assert code() == 202
        add(email, 1, status=status)
        assert code() == 429

    committed_db.execute("UPDATE chat_questions SET created_at = now() - interval '2 days'")
    assert code() == 202
    monkeypatch.setattr(service, "PER_30_DAYS", 10)
    assert code() == 429


def test_old_questions_are_deleted(db: Conn) -> None:
    me = add_user(db)
    for days in (31, 29):
        insert(db, "chat_questions", user_id=me, conversation_id=uuid4(), question="?",
               created_at=datetime.now(UTC) - timedelta(days=days))  # fmt: skip
    assert service.delete_expired(db) == {"chat_questions": 1}

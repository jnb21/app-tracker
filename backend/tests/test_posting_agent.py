"""The agent that reads postings: the page as lines, the loop, the checks on its answer, the limits.

Claude is replaced by a scripted client: these tests are about our code, never about the model."""

import json
import time
from collections.abc import Callable
from typing import Any, cast

import anthropic
import httpx2
import psycopg
import pytest
from anthropic.types import Message
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import DEMO_EMAIL, get_settings
from app.postings import agent as agent_module
from app.postings import fetcher, service
from app.postings.agent import Answer, LineRange, PostingAgent, check, copy_lines
from app.postings.page import MAX_CHARACTERS, Line, read_lines, read_links
from app.postings.schemas import ExtractedPosting
from tests.conftest import SignIn
from tests.db_helpers import Conn, add_user, insert
from tests.test_postings import JOB_POSTING, LONG_DESCRIPTION, import_and_wait, page_with

URL = "https://jobs.example.com/1"
BOARD = "https://boards.example.com/acme/1"

# Like jobs.apple.com: the posting is only in a script's data, as JSON inside a JSON string.
DATA = {
    "job": {
        "postingTitle": "Test Engineer",
        "team": "Acme Robotics",
        "city": "Montreal",
        "country": "Canada",
        "jobSummary": "Help us test robots.",
        "minimumQualifications": "<ul><li>Python and SQL</li><li>Curiosity</li></ul>",
        "url": "https://cdn.example.com/a-very-long-address-that-nobody-wants-to-read",
    }
}
SCRIPT_PAGE = f"""<html><head><title>Careers</title><style>p {{}}</style></head><body>
    <nav><a href="/all">All jobs</a></nav><p>Loading&hellip;</p>
    <script>window.state = JSON.parse({json.dumps(json.dumps(DATA))}); start();</script>
    </body></html>"""


# the page as lines


def test_text_inside_a_scripts_data_is_found_with_its_field() -> None:
    lines = read_lines(SCRIPT_PAGE)

    assert lines[:3] == [Line("Careers"), Line("All jobs"), Line("Loading…")]
    assert Line("Help us test robots.", "jobSummary") in lines
    assert Line("Python and SQL", "minimumQualifications") in lines
    assert not any("cdn.example.com" in line.text for line in lines)


def test_a_page_is_cut_to_its_limit() -> None:
    lines = read_lines("".join(f"<p>line number {n} of many</p>" for n in range(20_000)))

    assert 1_000 < len(lines) < 20_000
    assert sum(line.size for line in lines) <= MAX_CHARACTERS


@pytest.mark.parametrize(
    "script",
    [
        "x = {broken",
        "x = " + "[" * 1_000_000,  # nested too deep for Python's parser
        "=[" * 900_000,  # looks like data a million times
        'x = ["' + "<a " * 600_000 + '"]',  # tags that never close
    ],
    ids=["broken", "deep", "many", "tags"],
)
def test_strange_scripts_dont_block_or_break(script: str) -> None:
    started = time.monotonic()

    lines = read_lines(f"<p>Hello there</p><script>{script}</script>")

    assert lines[0] == Line("Hello there")
    assert time.monotonic() - started < 10  # it took minutes before these were bounded


def test_links_are_absolute_with_frames_first() -> None:
    html = """<a href="/jobs/2#apply">Next job</a><a href="mailto:a@b.ca">Mail</a>
        <a href="javascript:x()">Run</a><iframe src="//boards.example.com/acme/1"></iframe>"""

    assert list(read_links(html, URL).items()) == [
        (BOARD, "frame"),
        ("https://jobs.example.com/jobs/2", "Next job"),
    ]


# checking the answer


def answer(**fields: Any) -> dict[str, Any]:
    nothing = dict.fromkeys(["company", "role", "location", "work_mode", "work_mode_line"])
    return {"page_type": "job_posting", **nothing, "description_lines": [], **fields}


def test_only_what_the_pages_say_is_kept() -> None:
    lines = [Line("Acme Robotics"), Line("Montreal", "city"), Line("Canada", "country")]

    found = check(
        Answer(
            **answer(
                company="Acme  Robotics",
                role="Chief Wizard",  # not on the page
                location="Montreal, Canada",  # each part is
                work_mode="remote",
                work_mode_line=99,  # no such line
            )
        ),
        lines,
    )

    assert (found.company, found.role) == ("Acme Robotics", None)
    assert (found.location, found.work_mode) == ("Montreal, Canada", None)


def test_a_value_must_match_whole_words() -> None:
    assert check(Answer(**answer(company="Acme")), [Line("Acmeology Inc")]).company is None


def test_lines_are_copied_once_with_their_fields_as_headings() -> None:
    lines = [Line("Summary.", "jobSummary"), Line("A", "minimumQualifications"), Line("B", "x")]
    ranges = [LineRange(first=1, last=2), LineRange(first=2, last=2), LineRange(first=-5, last=0)]

    assert copy_lines(ranges, lines) == "Job summary\nSummary.\n\nMinimum qualifications\nA"
    assert copy_lines([LineRange(first=1, last=10**12)], lines[:1]) == "Summary."
    assert copy_lines([LineRange(first=7, last=3)], lines) is None


# the loop, with Claude's answers written in advance


class FakeClaude:
    """Gives the answers in order, and keeps what it was sent."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []
        self.messages = self

    def create(self, **request: Any) -> Message:
        self.requests.append({**request, "messages": list(request["messages"])})
        reply = self.answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        content, stop_reason = reply
        return Message.model_validate(
            {
                "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
                "content": content, "stop_reason": stop_reason, "stop_sequence": None,
                "usage": {"input_tokens": 100, "output_tokens": 10},
            }
        )  # fmt: skip

    def last_result(self) -> dict[str, Any]:
        """What the agent was told by its last tool call."""
        return cast(dict[str, Any], self.requests[-1]["messages"][-1]["content"][0])


def opens(url: str) -> tuple[list[dict[str, Any]], str]:
    text = {"type": "text", "text": "Let me read it."}  # not JSON: must not break the run
    call = {"type": "tool_use", "id": "toolu_1", "name": "fetch_page", "input": {"url": url}}
    return [text, call], "tool_use"


def says(**fields: Any) -> tuple[list[dict[str, Any]], str]:
    return [{"type": "text", "text": json.dumps(answer(**fields))}], "end_turn"


def agent_with(claude: FakeClaude) -> PostingAgent:
    return PostingAgent(cast(anthropic.Anthropic, claude), "claude-haiku-5-5")


def number_of(text: str, html: str = SCRIPT_PAGE) -> int:
    return [line.text for line in read_lines(html)].index(text) + 1


def test_a_posting_hidden_in_a_script_is_read() -> None:
    first, last = number_of("Help us test robots."), number_of("Curiosity")
    claude = FakeClaude(
        opens(URL),
        says(
            company="Acme Robotics",
            role="Test Engineer",
            location="Montreal, Canada",
            description_lines=[{"first": first, "last": last}],
        ),
    )

    reading = agent_with(claude).read(URL, SCRIPT_PAGE)

    assert reading.posting == ExtractedPosting(
        source="agent",
        company="Acme Robotics",
        role="Test Engineer",
        location="Montreal, Canada",
        job_description="Job summary\nHelp us test robots.\n\n"
        "Minimum qualifications\nPython and SQL\nCuriosity",
    )
    assert (reading.outcome, reading.input_tokens, reading.output_tokens) == ("posting", 200, 20)
    assert f"{first}|jobSummary: Help us test robots." in claude.last_result()["content"]


def test_a_frame_on_the_page_can_be_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = {BOARD: "<h1>Test Engineer</h1><p>Test the robots.</p>"}
    monkeypatch.setattr(fetcher, "fetch", pages.__getitem__)
    claude = FakeClaude(
        opens(URL),
        opens(BOARD),
        says(role="Test Engineer", description_lines=[{"first": 3, "last": 3}]),  # 1 is "Careers"
    )

    reading = agent_with(claude).read(URL, f'<p>Careers</p><iframe src="{BOARD}"></iframe>')

    assert reading.posting is not None
    assert (reading.posting.role, reading.posting.job_description) == (
        "Test Engineer",
        "Test the robots.",
    )


def test_an_address_from_nowhere_is_never_fetched(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(url: str) -> str:
        raise AssertionError(f"fetched {url}")

    monkeypatch.setattr(fetcher, "fetch", refuse)
    claude = FakeClaude(opens(URL), opens("https://evil.example/?data=secret"), says())

    agent_with(claude).read(URL, SCRIPT_PAGE)

    assert claude.last_result()["is_error"] is True


def test_the_number_of_pages_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    fetched: list[str] = []

    def fetch(url: str) -> str:
        fetched.append(url)
        return "<p>Hi</p>"

    monkeypatch.setattr(fetcher, "fetch", fetch)
    links = [f"https://jobs.example.com/{n}" for n in range(2, 5)]
    html = "".join(f'<a href="{link}">job</a>' for link in links)
    claude = FakeClaude(opens(URL), *(opens(link) for link in links), says(page_type="other"))

    agent_with(claude).read(URL, html)

    assert fetched == links[: agent_module.MAX_PAGES - 1]  # the first page was already there
    assert claude.last_result()["is_error"] is True


@pytest.mark.parametrize(
    "ending",
    [
        ([{"type": "text", "text": "{not json"}], "end_turn"),
        ([], "end_turn"),
        ([], "refusal"),
        ([{"type": "text", "text": '{"page_'}], "max_tokens"),
        anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.example")),
    ],
)
def test_a_run_that_goes_wrong_gives_no_posting_but_counts(ending: Any) -> None:
    reading = agent_with(FakeClaude(opens(URL), ending)).read(URL, SCRIPT_PAGE)

    assert (reading.posting, reading.outcome) == (None, "unfinished")
    assert reading.input_tokens >= 100


def test_a_run_that_never_answers_is_stopped() -> None:
    claude = FakeClaude(*[opens(URL)] * 20)

    assert agent_with(claude).read(URL, SCRIPT_PAGE).posting is None
    assert len(claude.requests) == agent_module.MAX_STEPS


def test_a_slow_run_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_module, "MAX_SECONDS", -1)

    assert agent_with(FakeClaude()).read(URL, SCRIPT_PAGE).posting is None


# joining what the page's data and the agent found


def test_the_pages_own_data_wins_but_never_with_a_teaser() -> None:
    data = ExtractedPosting(source="job_posting", company="Acme", job_description="Short.")
    read = ExtractedPosting(
        source="agent", company="ACME Inc", role="Tester", job_description=LONG_DESCRIPTION
    )

    joined = service.combine(data, read)

    assert (joined.company, joined.role, joined.source) == ("Acme", "Tester", "agent")
    assert joined.job_description == LONG_DESCRIPTION.strip()


def test_the_agent_wins_over_the_pages_tags() -> None:
    tags = ExtractedPosting(source="page_tags", role="Tester - Jobs at Acme")
    read = ExtractedPosting(source="agent", role="Tester")

    assert service.combine(tags, read).role == "Tester"


# an import, from the route to the database


@pytest.fixture
def use_agent(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeClaude]:
    def use(html: str, *answers: Any) -> FakeClaude:
        claude = FakeClaude(*answers)
        monkeypatch.setattr(fetcher, "fetch", lambda url: html)
        cast(FastAPI, client.app).state.importer.agent = agent_with(claude)
        return claude

    return use


def usage() -> list[tuple[Any, ...]]:
    with psycopg.connect(str(get_settings().database_url)) as conn:
        return conn.execute(
            "SELECT agent_started_at IS NOT NULL, input_tokens, output_tokens FROM postings"
        ).fetchall()


def test_the_agent_completes_an_import(
    client: TestClient, sign_in: SignIn, use_agent: Callable[..., FakeClaude]
) -> None:
    sign_in()
    line = number_of("Help us test robots.")
    use_agent(
        SCRIPT_PAGE,
        opens(URL),
        says(role="Test Engineer", description_lines=[{"first": line, "last": line}]),
    )

    posting = import_and_wait(client, URL)

    assert (posting["status"], posting["role"]) == ("ready", "Test Engineer")
    assert posting["job_description"] == "Help us test robots."
    assert usage() == [(True, 200, 20)]


def test_a_complete_page_never_costs_anything(
    client: TestClient, sign_in: SignIn, use_agent: Callable[..., FakeClaude]
) -> None:
    sign_in()
    claude = use_agent(page_with({**JOB_POSTING, "description": LONG_DESCRIPTION}))

    assert import_and_wait(client, URL)["status"] == "ready"
    assert claude.requests == []
    assert usage() == [(False, None, None)]


def test_a_page_that_isnt_a_posting_is_reported(
    client: TestClient, sign_in: SignIn, use_agent: Callable[..., FakeClaude]
) -> None:
    sign_in()
    use_agent("<title>All our jobs</title>", opens(URL), says(page_type="job_list"))

    posting = import_and_wait(client, URL)

    assert (posting["status"], posting["failure"]) == ("failed", "not_a_posting")


def test_an_empty_shell_doesnt_fill_in_the_sites_slogan(
    client: TestClient, sign_in: SignIn, use_agent: Callable[..., FakeClaude]
) -> None:
    sign_in()
    shell = "<title>Acme - Work that matters</title><script src='/app.js'></script>"
    use_agent(shell, opens(URL), says(page_type="unreadable", company="Acme"))

    posting = import_and_wait(client, URL)

    assert (posting["status"], posting["company"], posting["role"]) == ("ready", "Acme", None)
    assert posting["description_quality"] == "missing"


def test_without_an_answer_the_pages_data_is_used(
    client: TestClient, sign_in: SignIn, use_agent: Callable[..., FakeClaude]
) -> None:
    sign_in()
    use_agent("<title>Tester</title>", opens(URL), ([], "refusal"))

    posting = import_and_wait(client, URL)

    assert (posting["status"], posting["role"]) == ("ready", "Tester")


def test_at_the_limit_an_import_works_without_the_agent(
    client: TestClient,
    sign_in: SignIn,
    use_agent: Callable[..., FakeClaude],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sign_in()
    monkeypatch.setattr(service, "AGENT_RUNS_PER_DAY", 0)
    claude = use_agent("<title>Tester</title>")

    assert import_and_wait(client, URL)["role"] == "Tester"
    assert claude.requests == []


# the limits


def add_runs(db: Conn, user_id: int, count: int, ago: str = "1 hour") -> None:
    db.execute(
        """
        INSERT INTO postings (user_id, url, agent_started_at)
        SELECT %s, 'https://x.com', now() - %s::interval FROM generate_series(1, %s)
        """,
        (user_id, ago, count),
    )


def new_import(db: Conn, user_id: int) -> int:
    return int(insert(db, "postings", user_id=user_id, url="https://x.com"))


@pytest.mark.parametrize(
    ("email", "limit"),
    [
        ("jordan@uni.ca", service.AGENT_RUNS_PER_DAY),
        (DEMO_EMAIL, service.DEMO_AGENT_RUNS_PER_DAY),
    ],
)
def test_runs_are_limited_per_user_and_day(db: Conn, email: str, limit: int) -> None:
    user_id = add_user(db, email)
    add_runs(db, user_id, limit, ago="25 hours")  # yesterday's don't count
    add_runs(db, user_id, limit - 1)

    assert service.start_agent_run(db, new_import(db, user_id)) is True
    assert service.start_agent_run(db, new_import(db, user_id)) is False


def test_runs_are_limited_for_everyone_together(db: Conn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "AGENT_RUNS_PER_30_DAYS", 3)
    add_runs(db, add_user(db, "a@uni.ca"), 3, ago="20 days")

    assert service.start_agent_run(db, new_import(db, add_user(db, "b@uni.ca"))) is False

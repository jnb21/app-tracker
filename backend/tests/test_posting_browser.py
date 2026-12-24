"""The browser for pages drawn by a script, against a small local server: no test ever reaches
Cloudflare."""

import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.postings import browser as browser_module
from app.postings.browser import CloudflareBrowser, RenderError
from tests.conftest import SignIn
from tests.test_posting_agent import (  # noqa: F401  (use_agent is a fixture)
    URL,
    FakeClaude,
    opens,
    says,
    usage,
    use_agent,
)
from tests.test_postings import JOB_POSTING, LONG_DESCRIPTION, import_and_wait, page_with

SHELL = "<title>Acme - Work that matters</title><script src='/app.js'></script>"
DRAWN = "<title>Acme</title><h1>Test Engineer</h1><p>Test the robots.</p>"


def answer(html: object, status: int = 200) -> bytes:
    return json.dumps({"success": True, "result": html, "meta": {"status": status}}).encode()


class FakeCloudflare:
    """Gives the replies in order (the last one again and again), and keeps what it received."""

    def __init__(self) -> None:
        self.replies: list[tuple[int, dict[str, str], bytes]] = [(200, {}, answer(DRAWN))]
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append(
                    {"path": self.path, "headers": dict(self.headers), "json": json.loads(body)}
                )
                reply = fake.replies.pop(0) if len(fake.replies) > 1 else fake.replies[0]
                status, headers, content = reply
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/{{account}}/content"

    def browser(self) -> CloudflareBrowser:
        return CloudflareBrowser("acc1", "test-token", self.url)


@pytest.fixture
def cloudflare() -> Iterator[FakeCloudflare]:
    fake = FakeCloudflare()
    threading.Thread(target=fake.server.serve_forever, daemon=True).start()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def test_the_page_comes_back_with_its_scripts_run(cloudflare: FakeCloudflare) -> None:
    assert cloudflare.browser().render(URL) == DRAWN

    [request] = cloudflare.requests
    assert request["path"] == "/acc1/content"
    assert request["headers"]["Authorization"] == "Bearer test-token"
    assert request["json"]["url"] == URL
    assert "userAgent" not in request["json"]  # we never pretend to be someone's browser


def test_one_request_too_many_waits_and_tries_again(
    cloudflare: FakeCloudflare, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    monkeypatch.setattr("app.postings.browser.time.sleep", waits.append)
    cloudflare.replies.insert(0, (429, {"Retry-After": "7"}, b""))

    assert cloudflare.browser().render(URL) == DRAWN
    assert waits == [7]


@pytest.mark.parametrize(
    ("reply", "asked"),
    [
        ((429, {}, b""), 1),  # the day's free time is used up
        ((429, {"Retry-After": "3600"}, b""), 1),
        ((429, {"Retry-After": "0"}, b""), 2),
        ((401, {}, b""), 1),  # a wrong token
        ((422, {}, b""), 1),  # the page didn't load
        ((200, {}, answer(DRAWN, status=403)), 1),  # the site refused the browser
        ((200, {}, answer(None)), 1),
        ((200, {}, b"[]"), 1),
        ((200, {}, b"not json"), 1),
    ],
)
def test_anything_else_is_an_error_without_the_token(
    cloudflare: FakeCloudflare, reply: tuple[int, dict[str, str], bytes], asked: int
) -> None:
    cloudflare.replies = [reply]

    with pytest.raises(RenderError) as error:
        cloudflare.browser().render(URL)

    assert "test-token" not in str(error.value)
    assert len(cloudflare.requests) == asked


def test_a_page_too_large_is_refused(
    cloudflare: FakeCloudflare, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser_module, "MAX_BYTES", 10)

    with pytest.raises(RenderError):
        cloudflare.browser().render(URL)


def test_cloudflare_being_unreachable_is_an_error(cloudflare: FakeCloudflare) -> None:
    cloudflare.server.server_close()
    with pytest.raises(RenderError):
        CloudflareBrowser("acc1", "test-token", "http://127.0.0.1:1/x").render(URL)


# an import, from the route to the database


@pytest.fixture
def use_browser(client: TestClient, cloudflare: FakeCloudflare) -> FakeCloudflare:
    cast(FastAPI, client.app).state.importer.browser = cloudflare.browser()
    return cloudflare


EMPTY = (opens(URL), says(page_type="unreadable"))


def test_a_posting_drawn_by_a_script_is_read(
    client: TestClient,
    sign_in: SignIn,
    use_agent: Callable[..., FakeClaude],  # noqa: F811
    use_browser: FakeCloudflare,
) -> None:
    sign_in()
    found = says(role="Test Engineer", description_lines=[{"first": 3, "last": 3}])
    use_agent(SHELL, *EMPTY, opens(URL), found)

    posting = import_and_wait(client, URL)

    assert (posting["role"], posting["job_description"]) == ("Test Engineer", "Test the robots.")
    assert usage() == [(True, 400, 40)]  # one run, with the tokens of both tries


def test_job_data_added_by_a_script_needs_no_second_try(
    client: TestClient,
    sign_in: SignIn,
    use_agent: Callable[..., FakeClaude],  # noqa: F811
    use_browser: FakeCloudflare,
) -> None:
    sign_in()
    full = page_with({**JOB_POSTING, "description": LONG_DESCRIPTION})
    use_browser.replies = [(200, {}, answer(full))]
    use_agent(SHELL, *EMPTY)

    posting = import_and_wait(client, URL)

    assert (posting["company"], posting["description_quality"]) == ("Shopify", "full")


def test_when_the_browser_fails_the_page_stays_unreadable(
    client: TestClient,
    sign_in: SignIn,
    use_agent: Callable[..., FakeClaude],  # noqa: F811
    use_browser: FakeCloudflare,
) -> None:
    sign_in()
    use_browser.replies = [(429, {}, b"")]
    use_agent(SHELL, *EMPTY)

    posting = import_and_wait(client, URL)

    assert (posting["status"], posting["role"]) == ("ready", None)
    assert posting["description_quality"] == "missing"


def test_a_page_that_can_be_read_never_uses_the_browser(
    client: TestClient,
    sign_in: SignIn,
    use_agent: Callable[..., FakeClaude],  # noqa: F811
    use_browser: FakeCloudflare,
) -> None:
    sign_in()
    use_agent(DRAWN, opens(URL), says(role="Test Engineer"))

    assert import_and_wait(client, URL)["role"] == "Test Engineer"
    assert use_browser.requests == []


def test_a_page_that_refused_us_isnt_tried_in_the_browser(
    client: TestClient, sign_in: SignIn, use_browser: FakeCloudflare
) -> None:
    sign_in()

    assert import_and_wait(client, "http://10.0.0.5/")["status"] == "failed"
    assert use_browser.requests == []

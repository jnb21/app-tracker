"""Autofill: the safe fetcher (SSRF) and reading a posting's fields without AI."""

import json
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import errors
from pydantic import ValidationError

from app.config import get_settings
from app.postings import fetcher, importer, service
from app.postings.extract import extract
from app.postings.schemas import ExtractedPosting
from tests.conftest import SignIn
from tests.db_helpers import Conn, add_user, insert, rejects

ORIGIN = {"Origin": "https://testserver"}

JOB_POSTING = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "Backend Developer Intern",
    "hiringOrganization": {"@type": "Organization", "name": "Shopify"},
    "jobLocation": {
        "@type": "Place",
        "address": {"addressLocality": "Toronto", "addressRegion": "ON"},
    },  # fmt: skip
    "jobLocationType": "TELECOMMUTE",
    "description": "<p>Build <b>things</b>.</p><ul><li>Python</li><li>SQL</li></ul>",
}


LONG_DESCRIPTION = "You will build and test services. " * 20

# What jobs.apple.com answered in December 2026: no JobPosting, only a teaser in the page's tags.
TEASER_PAGE = """<html><head><title>Software Developer in Test (SDET) - Jobs at Apple</title>
    <meta property="og:title" content="Software Developer in Test (SDET) - Jobs at Apple">
    <meta property="og:description" content="Apply for a Software Developer in Test (SDET) job at
    Apple. Read about the role and find out if it's right for you."></head></html>"""


def page_with(data: object) -> str:
    return (
        f'<html><head><script type="application/ld+json">{json.dumps(data)}</script></head></html>'
    )


# reading the fields


def test_a_job_posting_gives_every_field() -> None:
    posting = extract(page_with(JOB_POSTING))

    assert posting.company == "Shopify"
    assert posting.role == "Backend Developer Intern"
    assert posting.location == "Toronto, ON"
    assert posting.work_mode == "remote"
    assert posting.job_description == "Build things.\n\n- Python\n- SQL"


def test_a_job_posting_inside_a_graph_is_found() -> None:
    graph = {"@graph": [{"@type": "WebPage"}, {**JOB_POSTING, "@type": ["JobPosting"]}]}

    assert extract(page_with(graph)).role == "Backend Developer Intern"


def test_without_a_job_posting_the_page_tags_are_used() -> None:
    html = """<html><head><title>Ignored</title>
        <meta property="og:title" content="Data Intern &amp; Analyst">
        <meta property="og:site_name" content="Acme">
        <meta name="description" content="Crunch numbers."></head></html>"""

    posting = extract(html)

    assert (posting.role, posting.company, posting.job_description) == (
        "Data Intern & Analyst",
        "Acme",
        "Crunch numbers.",
    )
    assert (posting.location, posting.work_mode) == (None, None)


def test_broken_json_ld_and_long_values_are_handled() -> None:
    html = '<script type="application/ld+json">{not json</script>' + page_with(
        {**JOB_POSTING, "title": "x" * 500}
    )

    assert extract(html).role == "x" * 200  # cut to the database's limit


def test_an_empty_page_gives_nothing() -> None:
    posting = extract("<html></html>")

    assert (posting.company, posting.role, posting.job_description) == (None, None, None)


# the fetcher refuses anything that isn't a public web page


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",  # cloud credentials
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://0.0.0.0/",
        "file:///etc/passwd",
        "ftp://example.com/",
        "http://example.com:22/",
        "http://user:pass@example.com/",
    ],
)
def test_private_addresses_and_other_schemes_are_refused(url: str) -> None:
    with pytest.raises(fetcher.FetchError):
        fetcher.fetch(url)


# fetching, against a local server (127.0.0.1 is allowed only in these tests)


class Pages(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (the stdlib's name)
        if self.path == "/job":
            self.reply(200, "text/html; charset=utf-8", page_with(JOB_POSTING).encode())
        elif self.path == "/full":
            data = {**JOB_POSTING, "description": LONG_DESCRIPTION}
            self.reply(200, "text/html; charset=utf-8", page_with(data).encode())
        elif self.path == "/teaser":
            self.reply(200, "text/html; charset=utf-8", TEASER_PAGE.encode())
        elif self.path == "/empty":
            self.reply(200, "text/html", b"<html></html>")
        elif self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/job")
            self.end_headers()
        elif self.path == "/to-private":
            self.send_response(302)
            self.send_header("Location", "http://10.0.0.5/admin")
            self.end_headers()
        elif self.path == "/loop":
            self.send_response(302)
            self.send_header("Location", "/loop")
            self.end_headers()
        elif self.path == "/pdf":
            self.reply(200, "application/pdf", b"%PDF")
        elif self.path == "/huge":
            self.reply(200, "text/html", b"x" * (fetcher.MAX_BYTES + 1))
        else:
            self.reply(404, "text/html", b"no")

    def reply(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    port = httpd.server_address[1]
    monkeypatch.setattr(fetcher, "is_public", lambda address: address == "127.0.0.1")
    monkeypatch.setattr(fetcher, "ALLOWED_PORTS", {80, 443, port})
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()


def test_a_page_is_fetched(server: str) -> None:
    assert "Backend Developer Intern" in fetcher.fetch(f"{server}/job")


def test_a_redirect_is_followed(server: str) -> None:
    assert "Shopify" in fetcher.fetch(f"{server}/moved")


@pytest.mark.parametrize("path", ["/to-private", "/loop", "/pdf", "/huge", "/missing"])
def test_a_bad_answer_is_refused(server: str, path: str) -> None:
    with pytest.raises(fetcher.FetchError):
        fetcher.fetch(f"{server}{path}")


# the shape every way of reading a posting must return


@pytest.mark.parametrize(
    "fields",
    [
        {"source": "page_tags", "salary": "100k"},  # an unknown field
        {"source": "page_tags", "work_mode": "sometimes"},
        {"source": "page_tags", "company": "   "},  # blank isn't a value: it must be null
        {"source": "page_tags", "role": "x" * 201},
        {"company": "Apple"},  # where it came from is required
    ],
)
def test_a_bad_extraction_is_refused(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ExtractedPosting(**fields)


# the database's own rules


def test_an_import_is_pending_ready_or_failed_never_in_between(db: Conn) -> None:
    base = {"user_id": add_user(db), "url": "https://example.com/job"}
    now = datetime.now(UTC)

    insert(db, "postings", **base)
    insert(db, "postings", **base, status="ready", source="page_tags", finished_at=now)
    insert(db, "postings", **base, status="failed", failure="interrupted", finished_at=now)
    rejects(db, errors.CheckViolation, "postings", **base, status="ready", source="page_tags")
    rejects(db, errors.CheckViolation, "postings", **base, status="ready", finished_at=now)
    rejects(db, errors.CheckViolation, "postings", **base, status="failed", finished_at=now)
    rejects(db, errors.CheckViolation, "postings", user_id=base["user_id"], url="ftp://x.com")


def test_imports_go_after_30_days(db: Conn) -> None:
    user_id = add_user(db)
    for days in (31, 29):
        created_at = datetime.now(UTC) - timedelta(days=days)
        insert(db, "postings", user_id=user_id, url="https://x.com", created_at=created_at)

    assert service.delete_expired(db) == {"postings": 1}


# the routes


def start(client: TestClient, url: str) -> dict[str, Any]:
    response = client.post("/api/postings", json={"url": url}, headers=ORIGIN)
    assert response.status_code == 202, response.text
    return dict(response.json())


def import_and_wait(client: TestClient, url: str) -> dict[str, Any]:
    posting = start(client, url)
    deadline = time.monotonic() + 10
    while posting["status"] == "pending":
        assert time.monotonic() < deadline, "the import never finished"
        time.sleep(0.02)
        posting = client.get(f"/api/postings/{posting['id']}").json()
    return posting


def test_an_import_starts_pending(client: TestClient, sign_in: SignIn, server: str) -> None:
    sign_in()

    posting = start(client, f"{server}/full")

    assert posting["status"] == "pending"
    assert (posting["missing"], posting["description_quality"]) == ([], None)


def test_a_full_posting_fills_the_form(client: TestClient, sign_in: SignIn, server: str) -> None:
    sign_in()

    posting = import_and_wait(client, f"{server}/full")

    del posting["id"]
    assert posting == {
        "url": f"{server}/full",
        "status": "ready",
        "failure": None,
        "company": "Shopify",
        "role": "Backend Developer Intern",
        "location": "Toronto, ON",
        "work_mode": "remote",
        "job_description": LONG_DESCRIPTION.strip(),
        "missing": [],
        "description_quality": "full",
    }


@pytest.mark.parametrize(
    ("path", "missing", "quality"),
    [
        ("/job", [], "summary_only"),  # a JobPosting, but its description is one line
        ("/teaser", ["company", "location", "work_mode"], "summary_only"),
        ("/empty", ["company", "role", "location", "work_mode", "job_description"], "missing"),
    ],
)
def test_what_the_page_lacks_is_reported(
    client: TestClient, sign_in: SignIn, server: str, path: str, missing: list[str], quality: str
) -> None:
    sign_in()

    posting = import_and_wait(client, f"{server}{path}")

    assert posting["status"] == "ready"
    assert (posting["missing"], posting["description_quality"]) == (missing, quality)


def test_a_long_teaser_is_still_not_the_full_description(
    client: TestClient, sign_in: SignIn, server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in()
    long_teaser = f'<meta name="description" content="{LONG_DESCRIPTION}">'
    monkeypatch.setattr(fetcher, "fetch", lambda url: long_teaser)

    assert import_and_wait(client, f"{server}/any")["description_quality"] == "summary_only"


def test_a_private_address_fails_without_details(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    posting = import_and_wait(client, "http://169.254.169.254/")

    assert posting["status"] == "failed"
    assert set(posting) == {
        "id", "url", "status", "failure", "company", "role", "location", "work_mode",
        "job_description", "missing", "description_quality",
    }  # fmt: skip


def test_an_unexpected_error_ends_the_import(
    client: TestClient, sign_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(html: str) -> ExtractedPosting:
        raise RuntimeError("a bug")

    sign_in()
    monkeypatch.setattr(fetcher, "fetch", lambda url: "<html></html>")
    monkeypatch.setattr(importer, "extract", broken)

    assert import_and_wait(client, "https://example.com/job")["status"] == "failed"


def test_a_page_with_text_postgres_refuses_still_ends(
    client: TestClient, sign_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in()
    page = page_with({**JOB_POSTING, "title": "Intern\x00"})  # Postgres text can't hold NUL
    monkeypatch.setattr(fetcher, "fetch", lambda url: page)

    assert import_and_wait(client, "https://example.com/job")["status"] == "failed"


def pending_since(minutes: int) -> int:
    """A pending import nobody is working on, for the only user."""
    with psycopg.connect(str(get_settings().database_url)) as conn:
        row = conn.execute(
            """
            INSERT INTO postings (user_id, url, created_at)
            SELECT id, 'https://example.com/job', now() - make_interval(mins => %s) FROM users
            RETURNING id
            """,
            (minutes,),
        ).fetchone()
        assert row is not None
        return int(row[0])


def test_a_lost_import_is_reported_as_failed(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    recent, lost = pending_since(2), pending_since(4)

    assert client.get(f"/api/postings/{recent}").json()["status"] == "pending"
    assert client.get(f"/api/postings/{lost}").json()["status"] == "failed"


def test_too_many_imports_at_once_are_refused(client: TestClient, sign_in: SignIn) -> None:
    sign_in()
    for _ in range(service.MAX_PENDING):
        pending_since(0)

    response = client.post("/api/postings", json={"url": "https://x.com"}, headers=ORIGIN)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "10"


def test_lost_imports_dont_count_towards_the_limit(
    client: TestClient, sign_in: SignIn, server: str
) -> None:
    sign_in()
    for _ in range(service.MAX_PENDING):
        pending_since(4)

    assert import_and_wait(client, f"{server}/full")["status"] == "ready"


def test_an_import_is_private_to_its_user(client: TestClient, sign_in: SignIn, server: str) -> None:
    sign_in("jordan@uni.ca")
    posting = import_and_wait(client, f"{server}/full")
    sign_in("someone@else.ca")

    assert client.get(f"/api/postings/{posting['id']}").status_code == 404


def test_imports_need_a_session(client: TestClient) -> None:
    response = client.post("/api/postings", json={"url": "https://x.com"}, headers=ORIGIN)

    assert response.status_code == 401
    assert client.get("/api/postings/1").status_code == 401

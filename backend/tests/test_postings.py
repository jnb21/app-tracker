"""Autofill: the safe fetcher (SSRF) and reading a posting's fields without AI."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app.postings import fetcher
from app.postings.extract import extract
from tests.conftest import SignIn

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
    assert posting.description == "Build things.\n\n- Python\n- SQL"


def test_a_job_posting_inside_a_graph_is_found() -> None:
    graph = {"@graph": [{"@type": "WebPage"}, {**JOB_POSTING, "@type": ["JobPosting"]}]}

    assert extract(page_with(graph)).role == "Backend Developer Intern"


def test_without_a_job_posting_the_page_tags_are_used() -> None:
    html = """<html><head><title>Ignored</title>
        <meta property="og:title" content="Data Intern &amp; Analyst">
        <meta property="og:site_name" content="Acme">
        <meta name="description" content="Crunch numbers."></head></html>"""

    posting = extract(html)

    assert (posting.role, posting.company, posting.description) == (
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

    assert (posting.company, posting.role, posting.description) == (None, None, None)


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


# the route


def test_preview_fills_the_form(client: TestClient, sign_in: SignIn, server: str) -> None:
    sign_in()

    response = client.post("/api/postings/preview", json={"url": f"{server}/job"}, headers=ORIGIN)

    assert response.status_code == 200
    assert response.json() == {
        "posting_url": f"{server}/job",
        "company": "Shopify",
        "role": "Backend Developer Intern",
        "location": "Toronto, ON",
        "work_mode": "remote",
        "job_description": "Build things.\n\n- Python\n- SQL",
    }


def test_preview_of_a_private_address_gives_no_details(client: TestClient, sign_in: SignIn) -> None:
    sign_in()

    response = client.post(
        "/api/postings/preview", json={"url": "http://169.254.169.254/"}, headers=ORIGIN
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "posting_unavailable"
    assert "169.254" not in response.text


def test_preview_needs_a_session(client: TestClient) -> None:
    response = client.post("/api/postings/preview", json={"url": "https://x.com"}, headers=ORIGIN)

    assert response.status_code == 401

"""Search over job descriptions: splitting, indexing, merging, and staying within one user's data.

The embedding model is replaced by one that knows three subjects: how well the real one searches is
measured in evals/."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.email.worker import Indexing
from app.embeddings import DIMENSIONS, Embedder, EmbeddingError
from app.jobsearch import service
from app.jobsearch.chunks import LONGEST, TARGET, split
from app.jobsearch.models import Passage
from tests.conftest import SignIn
from tests.db_helpers import Conn, add_user, insert

ORIGIN = {"Origin": "https://testserver"}
SUBJECTS = (("python", "code"), ("phone", "customers"), ("night", "shift"))


class FakeEmbedder(Embedder):
    def __init__(self, *, fails: bool = False) -> None:
        self.fails = fails
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str], timeout: float = 20) -> list[list[float]]:
        self.calls.append(texts)
        if self.fails:
            raise EmbeddingError("Cloudflare HTTP 429")
        return [
            [0.1 + any(w in t.lower() for w in words) for words in SUBJECTS]
            + [0.0] * (DIMENSIONS - len(SUBJECTS))
            for t in texts
        ]


# splitting


def test_a_heading_starts_a_passage_and_nothing_is_lost() -> None:
    tasks = "\n".join(f"- Task number {n} of the job" for n in range(8))
    text = f"What you will do\n{tasks}\n\nWhat we offer:\n- Free lunch"

    chunks = split(text)

    assert chunks[-1] == "What we offer:\n- Free lunch"
    assert "\n".join(chunks).split() == text.split()


def test_one_long_line_is_split_at_sentences() -> None:
    text = " ".join(f"Sentence number {n} says something about the job." for n in range(60))

    chunks = split(text)

    assert all(len(c) <= TARGET and c.endswith("job.") for c in chunks)
    assert " ".join(chunks) == text


def test_text_without_sentences_still_fits() -> None:
    chunks = split("x" * 5_000)

    assert "".join(chunks) == "x" * 5_000
    assert max(map(len, chunks)) == LONGEST


@pytest.mark.parametrize("text", ["", " \n\n "])
def test_an_empty_description_has_no_passages(text: str) -> None:
    assert split(text) == []


# indexing


def add_application(db: Conn, user_id: int, description: str | None, company: str = "Acme") -> int:
    row = db.execute("SELECT id FROM searches WHERE user_id = %s", (user_id,)).fetchone()
    search_id = row[0] if row else insert(
        db, "searches", user_id=user_id, kind="internship", name="Summer 2027",
        term_season="summer", term_year=2027,
    )  # fmt: skip
    return insert(
        db, "applications", user_id=user_id, search_id=search_id, company=company, role="Tester",
        job_description=description,
    )  # fmt: skip


def index(db: Conn, embedder: Embedder | None = None) -> None:
    indexing = Indexing(embedder or FakeEmbedder())
    while indexing.step(db):
        pass


def chunks_of(db: Conn, application_id: int) -> list[tuple[object, ...]]:
    return db.execute(
        "SELECT id, content, embedding IS NOT NULL FROM job_chunks "
        "WHERE application_id = %s ORDER BY position",
        (application_id,),
    ).fetchall()


def change(db: Conn, application_id: int, assignment: str) -> None:
    db.execute(
        f"UPDATE applications SET {assignment}, updated_at = updated_at + interval '1 minute' "  # noqa: S608
        "WHERE id = %s",
        (application_id,),
    )


def test_an_existing_description_is_indexed(db: Conn) -> None:
    application_id = add_application(db, add_user(db), "Write Python code.")

    index(db)

    [(_, content, embedded)] = chunks_of(db, application_id)
    assert (content, embedded) == ("Write Python code.", True)


def test_only_a_new_text_is_embedded_again(db: Conn) -> None:
    application_id = add_application(db, add_user(db), "Write Python code.")
    index(db)
    before = chunks_of(db, application_id)
    embedder = FakeEmbedder()

    change(db, application_id, "location = 'Laval'")
    index(db, embedder)
    assert (chunks_of(db, application_id), embedder.calls) == (before, [])

    change(db, application_id, "job_description = 'Answer the phone.'")
    index(db, embedder)
    assert [c[1] for c in chunks_of(db, application_id)] == ["Answer the phone."]
    assert embedder.calls == [["Answer the phone."]]


def test_a_removed_description_is_no_longer_found(db: Conn) -> None:
    application_id = add_application(db, add_user(db), "Write Python code.")
    index(db)

    change(db, application_id, "job_description = NULL")
    index(db)

    assert chunks_of(db, application_id) == []


def test_when_cloudflare_fails_the_text_is_stored_and_the_worker_goes_on(db: Conn) -> None:
    application_id = add_application(db, add_user(db), "Write Python code.")
    embedder = FakeEmbedder(fails=True)
    indexing = Indexing(embedder)

    while indexing.step(db):
        pass
    assert indexing.step(db) is False

    assert [c[2] for c in chunks_of(db, application_id)] == [False]
    assert len(embedder.calls) == 1  # paused, not called every few seconds


def test_an_unexpected_error_doesnt_stop_the_worker(
    db: Conn, monkeypatch: pytest.MonkeyPatch
) -> None:
    def bug(conn: Conn) -> bool:
        raise RuntimeError("a bug")

    monkeypatch.setattr(service, "index_changed", bug)

    assert Indexing(None).step(db) is False


# merging


def test_a_passage_in_both_lists_comes_first_and_no_posting_fills_the_results() -> None:
    def passage(chunk: int, application: int) -> Passage:
        return Passage(chunk, application, "Acme", "Tester", "applied", f"text {chunk}")

    a, b, c, d = passage(1, 1), passage(2, 1), passage(3, 1), passage(4, 2)

    assert service.merge([[d], [a, b, c, d]]) == [d, a, b]


# the route


def search(client: TestClient, q: str, **params: Any) -> dict[str, Any]:
    response = client.get("/api/job-descriptions/search", params={"q": q, **params})
    assert response.status_code == 200, response.text
    return dict(response.json())


def user_id_of(db: Conn, email: str) -> int:
    row = db.execute("SELECT id FROM users WHERE email = %s", (email,)).fetchone()
    assert row is not None
    return int(str(row[0]))


def use(client: TestClient, embedder: Embedder | None) -> None:
    cast(FastAPI, client.app).state.embedder = embedder


def companies(found: dict[str, Any]) -> list[str]:
    return [m["company"] for m in found["matches"]]


def test_search_by_meaning(client: TestClient, sign_in: SignIn, committed_db: Conn) -> None:
    sign_in("jordan@uni.ca")
    use(client, FakeEmbedder())
    user_id = user_id_of(committed_db, "jordan@uni.ca")
    add_application(committed_db, user_id, "Write Python programs.", "Borealis")
    phone = add_application(committed_db, user_id, "Answer the phone.", "Northgate")
    index(committed_db)

    found = search(client, "talking to customers")  # no word in common

    assert found["by_meaning"] is True
    assert found["matches"][0] == {
        "application_id": phone, "company": "Northgate", "role": "Tester", "stage": "applied",
        "passages": ["Answer the phone."],
    }  # fmt: skip


@pytest.mark.parametrize("embedder", [None, FakeEmbedder(fails=True)], ids=["off", "failing"])
def test_without_cloudflare_exact_words_still_work(
    client: TestClient, sign_in: SignIn, committed_db: Conn, embedder: Embedder | None
) -> None:
    sign_in("jordan@uni.ca")
    use(client, embedder)
    user_id = user_id_of(committed_db, "jordan@uni.ca")
    add_application(committed_db, user_id, "Write Python programs.", "Borealis")
    add_application(committed_db, user_id, "Answer the phone.", "Northgate")
    index(committed_db, FakeEmbedder(fails=True))

    found = search(client, "a program in Python & <C> :* 'x")  # another ending, odd characters

    assert (companies(found), found["by_meaning"]) == (["Borealis"], False)
    assert companies(search(client, "the")) == []


def test_only_ones_own_applications_are_found(
    client: TestClient, sign_in: SignIn, committed_db: Conn
) -> None:
    sign_in("jordan@uni.ca")
    use(client, FakeEmbedder())
    user_id = user_id_of(committed_db, "jordan@uni.ca")
    other_id = add_user(committed_db, "someone@else.ca")
    add_application(committed_db, other_id, "Write Python code.", "Theirs")
    mine = add_application(committed_db, user_id, "Write Python code.", "Mine")
    deleted = add_application(committed_db, user_id, "Write Python code.", "Deleted")
    index(committed_db)
    committed_db.execute("UPDATE applications SET deleted_at = now() WHERE id = %s", (deleted,))

    assert companies(search(client, "python")) == ["Mine"]

    row = committed_db.execute(
        "SELECT search_id FROM applications WHERE id = %s", (mine,)
    ).fetchone()
    assert row is not None
    assert companies(search(client, "python", search_id=row[0])) == ["Mine"]
    assert companies(search(client, "python", search_id=2**60)) == []


@pytest.mark.parametrize("q", ["", " a ", "x" * 301])
def test_the_text_has_limits(client: TestClient, sign_in: SignIn, q: str) -> None:
    sign_in()
    assert client.get("/api/job-descriptions/search", params={"q": q}).status_code == 422


def test_search_needs_a_session(client: TestClient) -> None:
    assert client.get("/api/job-descriptions/search", params={"q": "python"}).status_code == 401


# calling Cloudflare


@pytest.fixture
def cloudflare() -> Iterator[tuple[str, dict[str, Any]]]:
    """A local server that answers what the test puts in `state`."""
    state: dict[str, Any] = {"status": 200, "body": b""}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            state["sent"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["token"] = self.headers["Authorization"]
            self.send_response(state["status"])
            self.end_headers()
            self.wfile.write(state["body"])

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/{{account}}", state
    server.shutdown()
    server.server_close()


def test_embedding_texts(cloudflare: tuple[str, dict[str, Any]]) -> None:
    url, state = cloudflare
    vectors = [[1.0] + [0.0] * (DIMENSIONS - 1), [0.5] * DIMENSIONS]
    state["body"] = json.dumps({"result": {"data": vectors}}).encode()

    assert Embedder("account", "secret", url).embed(["a", "b"]) == vectors
    assert (state["sent"], state["token"]) == ({"text": ["a", "b"]}, "Bearer secret")


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (429, b"{}"),
        (200, b"<html>"),
        (200, b"[]"),
        (200, json.dumps({"result": {"data": []}}).encode()),  # one is missing
        (200, json.dumps({"result": {"data": [[1.0, 2.0]]}}).encode()),  # another model's size
    ],
)
def test_a_bad_answer_is_one_kind_of_error(
    cloudflare: tuple[str, dict[str, Any]], status: int, body: bytes
) -> None:
    url, state = cloudflare
    state.update(status=status, body=body)

    with pytest.raises(EmbeddingError) as error:
        Embedder("account", "secret", url).embed(["a"])
    assert "secret" not in str(error.value)


def test_only_https() -> None:
    with pytest.raises(ValueError, match="https"):
        Embedder("account", "secret", "file:///etc/passwd")

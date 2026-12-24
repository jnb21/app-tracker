"""Measures the search over job descriptions with the real embedding model.

    uv run python -m evals.run_search

Run it after changing how descriptions are split, the model, or the limits in the service. It isn't
part of the tests: it needs the network and a Cloudflare token. Everything it writes goes to the
test database and is rolled back."""

import sys

import psycopg
from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import ENV_FILE, get_settings
from app.db import one
from app.embeddings import embedder_from
from app.jobsearch import service
from app.jobsearch.models import Passage
from app.migrate import migrate
from evals.postings import POSTINGS, QUESTIONS


class TestSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APPTRACKER_", env_file=ENV_FILE, extra="ignore")
    test_database_url: PostgresDsn


def add_postings(conn: service.Conn) -> int:
    def add(query: str, *values: object) -> int:
        return int(one(conn.execute(query, values).fetchone())[0])

    user_id = add(
        "INSERT INTO users (email, password_hash) VALUES ('evals@example.com', '-') RETURNING id"
    )
    search_id = add(
        "INSERT INTO searches (user_id, kind, name, term_season, term_year) "
        "VALUES (%s, 'internship', 'Evals', 'summer', 2027) RETURNING id",
        user_id,
    )
    for company, (role, text) in POSTINGS.items():
        add(
            "INSERT INTO applications (user_id, search_id, company, role, job_description) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            user_id, search_id, company, role, text,
        )  # fmt: skip
    return user_id


def rank(found: list[Passage], companies: set[str], text: str) -> int:
    """The position of the first right application, as the user sees them; 0 if it's missing."""
    seen: list[str] = []
    for passage in found:
        if passage.company not in seen:
            seen.append(passage.company)
        if passage.company in companies and text in passage.content:
            return len(seen)
    return 0


def main() -> int:
    embedder = embedder_from(get_settings())
    if embedder is None:
        print("Needs APPTRACKER_CLOUDFLARE_ACCOUNT_ID and APPTRACKER_CLOUDFLARE_AI_TOKEN")
        return 2
    url = str(TestSettings().test_database_url)  # type: ignore[call-arg]
    migrate(url)
    with psycopg.connect(url) as conn:
        try:
            user_id = add_postings(conn)
            while service.index_changed(conn):
                pass
            while service.embed_waiting(conn, embedder):
                pass

            questions = [question for question, _, _ in QUESTIONS]
            vectors = embedder.embed(questions)
            hits = {"words only": [0, 0], "meaning and words": [0, 0]}
            for (question, companies, text), vector in zip(QUESTIONS, vectors, strict=True):
                ranks = {}
                for name, used in zip(hits, (None, vector), strict=True):
                    found = service.best(conn, user_id, None, question, used)
                    ranks[name] = rank(found, companies, text)
                    hits[name][0] += ranks[name] == 1
                    hits[name][1] += 1 <= ranks[name] <= 3
                print(f"{question:60} {ranks}")
            for name, (first, top) in hits.items():
                print(f"{name:18} first: {first}/{len(QUESTIONS)}  top 3: {top}/{len(QUESTIONS)}")
        finally:
            conn.rollback()
    return 0 if hits["meaning and words"][1] >= 0.85 * len(QUESTIONS) else 1


if __name__ == "__main__":
    sys.exit(main())

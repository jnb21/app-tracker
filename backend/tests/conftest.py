"""Shared test setup: points the app at the test database before anything else runs."""

import os
from collections.abc import Callable, Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.auth.cookies import COOKIE_NAME
from app.auth.passwords import hash_password
from app.auth.service import start_session
from app.config import ENV_FILE, get_settings
from app.migrate import migrate


class TestDatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APPTRACKER_", env_file=ENV_FILE, extra="ignore")

    test_database_url: PostgresDsn


test_db_url = TestDatabaseSettings().test_database_url  # type: ignore[call-arg]

# Tests empty their database. Refuse to run against anything not named *_test.
# (The message names only the database, never the full URL: it contains the password.)
test_db_name = (test_db_url.path or "").lstrip("/")
if not test_db_name.endswith("_test"):
    raise RuntimeError(
        f"APPTRACKER_TEST_DATABASE_URL must name a *_test database, not {test_db_name!r}"
    )

os.environ["APPTRACKER_DATABASE_URL"] = str(test_db_url)
os.environ["APPTRACKER_ENVIRONMENT"] = "test"
os.environ["APPTRACKER_KEEP_AWAKE_URL"] = ""
os.environ["APPTRACKER_PUBLIC_ORIGIN"] = "https://testserver"
# Tests never call Claude or Cloudflare, even if .env has their keys: these override them.
os.environ["APPTRACKER_ANTHROPIC_API_KEY"] = ""
os.environ["APPTRACKER_CLOUDFLARE_API_TOKEN"] = ""
os.environ["APPTRACKER_CLOUDFLARE_AI_TOKEN"] = ""
get_settings.cache_clear()


# Every table except schema_migrations, emptied after each test that commits through the app.
DATA_TABLES = (
    "users", "sessions", "auth_tokens", "rate_limit_events", "searches", "applications",
    "stage_changes", "notes", "events", "reminders", "email_outbox",
    "postings", "key_points", "key_point_runs", "job_indexes", "job_chunks", "chat_questions",
)  # fmt: skip
EMPTY_DATA_TABLES = sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(
    sql.SQL(", ").join(map(sql.Identifier, DATA_TABLES))
)


@pytest.fixture
def client() -> Iterator[TestClient]:
    """The real app. Requests commit, so every data table is emptied after the test."""
    from app.main import app

    # https, because the session cookie is Secure and is never sent over plain http.
    # "with" runs the lifespan: the pool opens and closes.
    # client=: requests appear to come from this address (rate limits need a real IP).
    with TestClient(
        app, base_url="https://testserver", client=("203.0.113.7", 50000)
    ) as test_client:
        yield test_client
    with psycopg.connect(str(test_db_url)) as conn:
        conn.execute(EMPTY_DATA_TABLES)


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Bring the test database up to date once, before the first test."""
    migrate(str(test_db_url))


@pytest.fixture
def db() -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    """A connection whose changes are all rolled back after the test, leaving no data behind."""
    with psycopg.connect(str(test_db_url)) as conn:
        yield conn
        conn.rollback()


@pytest.fixture
def committed_db() -> Iterator[psycopg.Connection[tuple[Any, ...]]]:
    """An autocommit connection, for code that runs its own transactions (the worker).
    Its writes are real commits, so every data table is emptied after the test."""
    with psycopg.connect(str(test_db_url), autocommit=True) as conn:
        yield conn
        conn.execute(EMPTY_DATA_TABLES)


SignIn = Callable[..., str]


@pytest.fixture
def sign_in(client: TestClient) -> SignIn:
    """Create a user with a session and put the session cookie on the client."""

    def sign_in_as(email: str = "jordan@uni.ca", persistent: bool = True) -> str:
        with psycopg.connect(str(get_settings().database_url)) as conn:
            row = conn.execute(
                "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id",
                (email, hash_password("correct horse battery staple")),
            ).fetchone()
            assert row is not None
            _, token = start_session(conn, int(str(row[0])), persistent, "pytest", "127.0.0.1")
        client.cookies.set(COOKIE_NAME, token)
        return token

    return sign_in_as

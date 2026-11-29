"""Shared test setup: points the app at the test database before anything else runs."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import ENV_FILE, get_settings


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
get_settings.cache_clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:  # "with" runs the lifespan: the pool opens and closes
        yield test_client

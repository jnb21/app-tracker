import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app.config import get_settings
from app.db import get_pool
from app.email import worker as worker_module
from app.email.senders import ConsoleSender
from app.email.worker import BackgroundWorker
from app.main import app


def test_health_ok_when_database_answers(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "worker": "separate"}


class UnreachablePool:
    def connection(self, timeout: float | None = None) -> Iterator[None]:
        raise PoolTimeout("database unreachable")


def test_health_503_when_database_is_down(client: TestClient) -> None:
    app.dependency_overrides[get_pool] = UnreachablePool
    try:
        response = client.get("/api/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "database": "unreachable",
        "worker": "separate",
    }


# the worker inside the API (APPTRACKER_WORKER_IN_API, Render's free plan)


@pytest.fixture
def worker_in_api(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APPTRACKER_WORKER_IN_API", "true")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("APPTRACKER_WORKER_IN_API")
    get_settings.cache_clear()


def test_the_api_runs_the_worker_and_stops_it_on_shutdown(worker_in_api: None) -> None:
    with TestClient(app, base_url="https://testserver") as client:
        worker: BackgroundWorker = app.state.worker
        response = client.get("/api/health")

    assert response.json() == {"status": "ok", "database": "ok", "worker": "ok"}
    assert worker.alive is False  # shutdown stopped it


def test_health_503_when_the_worker_has_crashed(
    worker_in_api: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(*args: object) -> None:
        raise RuntimeError("a bug")

    monkeypatch.setattr(worker_module, "run", crash)
    with TestClient(app, base_url="https://testserver") as client:
        worker: BackgroundWorker = app.state.worker
        worker.thread.join(2)
        response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "ok", "worker": "stopped"}


def test_a_stopping_worker_finishes_promptly() -> None:
    worker = BackgroundWorker(
        "postgresql://nobody@127.0.0.1:1/none?connect_timeout=1", ConsoleSender()
    )
    worker.start()
    started = time.monotonic()

    worker.stop()

    assert worker.alive is False
    assert time.monotonic() - started < 5

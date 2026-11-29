from collections.abc import Iterator

from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app.db import get_pool
from app.main import app


def test_health_ok_when_database_answers(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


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
    assert response.json() == {"status": "unavailable", "database": "unreachable"}

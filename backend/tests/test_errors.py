"""Every error the API returns has the same shape, and unexpected errors reveal nothing internal."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout
from pydantic import BaseModel

from app.errors import ApiError, register_error_handlers


class Body(BaseModel):
    email: str
    age: int


@pytest.fixture
def error_client() -> Iterator[TestClient]:
    """A small app with one route per kind of error, using the real handlers."""
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/expected")
    def expected() -> None:
        raise ApiError(409, "already_exists", "That already exists.", headers={"X-Example": "1"})

    @app.post("/input")
    def takes_input(body: Body) -> None:
        pass

    @app.get("/database-down")
    def database_down() -> None:
        raise PoolTimeout("couldn't get a connection after 5.00 sec")

    @app.get("/bug")
    def bug() -> None:
        raise RuntimeError("secret internal detail: password=hunter2")

    # Return 500s as responses, the way a real client sees them, instead of re-raising them.
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def test_api_error_keeps_its_status_code_and_headers(error_client: TestClient) -> None:
    response = error_client.get("/expected")

    assert response.status_code == 409
    assert response.json() == {
        "error": {"code": "already_exists", "message": "That already exists."}
    }
    assert response.headers["X-Example"] == "1"


def test_invalid_input_lists_each_field(error_client: TestClient) -> None:
    response = error_client.post("/input", json={"age": "not a number"})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_input"
    assert {f["field"] for f in error["fields"]} == {"email", "age"}


def test_unknown_url_is_404_in_the_same_shape(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_database_unavailable_is_503(error_client: TestClient) -> None:
    response = error_client.get("/database-down")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"


def test_unexpected_error_is_500_and_reveals_nothing(error_client: TestClient) -> None:
    response = error_client.get("/bug")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Something went wrong on our side."}
    }
    assert "hunter2" not in response.text

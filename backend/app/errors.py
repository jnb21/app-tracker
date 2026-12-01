"""One error format for the whole API: {"error": {"code": "...", "message": "..."}} (decision 9).

Routes raise ApiError for expected problems. Everything else is turned into the same shape here,
so the frontend handles every error the same way and internal details never leak.
"""

import logging
from typing import Any

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """An expected problem a route reports to the client, e.g. ApiError(404, "not_found", "…")."""

    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers


def error_response(
    status: int, code: str, message: str, headers: dict[str, str] | None = None, **extra: Any
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, **extra}},
        headers=headers,
    )


async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.message, exc.headers)


async def handle_invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    """A request whose body or parameters don't match what the route expects."""
    fields = [
        {"field": ".".join(str(part) for part in error["loc"][1:]), "problem": error["msg"]}
        for error in exc.errors()
    ]
    return error_response(
        422, "invalid_input", "Some fields are missing or invalid.", fields=fields
    )


async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
    """Errors raised by the framework itself, such as an unknown URL (404)."""
    codes = {404: "not_found", 405: "method_not_allowed"}
    return error_response(
        exc.status_code, codes.get(exc.status_code, "http_error"), str(exc.detail)
    )


async def handle_database_unavailable(
    request: Request, exc: PoolTimeout | psycopg.OperationalError
) -> JSONResponse:
    logger.error("Database unavailable during %s %s: %r", request.method, request.url.path, exc)
    return error_response(
        503, "database_unavailable", "The service is temporarily unavailable. Try again shortly."
    )


async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    """A bug. The details go to the server log, never to the client."""
    logger.exception("Unexpected error during %s %s", request.method, request.url.path)
    return error_response(500, "internal_error", "Something went wrong on our side.")


def register_error_handlers(app: FastAPI) -> None:
    # app.exception_handler(...) accepts handlers typed with their exact exception class.
    app.exception_handler(ApiError)(handle_api_error)
    app.exception_handler(RequestValidationError)(handle_invalid_input)
    app.exception_handler(HTTPException)(handle_http_error)
    app.exception_handler(PoolTimeout)(handle_database_unavailable)
    app.exception_handler(psycopg.OperationalError)(handle_database_unavailable)
    app.exception_handler(Exception)(handle_unexpected)

"""The Postgres connection pool, and the get_db dependency that lends a connection to a request."""

from collections.abc import Iterator
from typing import cast

from fastapi import Request
from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

Pool = ConnectionPool[Connection[TupleRow]]


def open_pool(conninfo: str) -> Pool:
    """Open the pool at startup. Fails within 10 seconds if the database can't be reached."""
    pool: Pool = ConnectionPool(conninfo, min_size=1, max_size=10, timeout=5, open=False)
    pool.open(wait=True, timeout=10)
    return pool


def get_pool(request: Request) -> Pool:
    return cast(Pool, request.app.state.pool)


def get_db(request: Request) -> Iterator[Connection[TupleRow]]:
    """Lend a connection for one request, inside a transaction.

    The transaction commits if the route finishes normally and rolls back if it raises.
    """
    with get_pool(request).connection() as conn:
        yield conn


def one[T](row: T | None) -> T:
    """The row of a query that always returns one (INSERT … RETURNING, an aggregate).

    Fails loudly if it somehow didn't, instead of carrying a None further.
    """
    if row is None:
        raise RuntimeError("expected the query to return a row, but it returned none")
    return row

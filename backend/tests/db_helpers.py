"""Small helpers for tests that write to the database through the `db` fixture."""

import psycopg
import pytest
from psycopg import sql

Conn = psycopg.Connection[tuple[object, ...]]

TOKEN = b"\x01" * 32  # a stand-in for a SHA-256 hash: exactly 32 bytes


def insert(db: Conn, table: str, **values: object) -> int:
    """Insert one row and return its id."""
    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, values)),
        sql.SQL(", ").join(sql.Placeholder() * len(values)),
    )
    row = db.execute(statement, list(values.values())).fetchone()
    assert row is not None
    return int(str(row[0]))


def add_user(db: Conn, email: str = "jordan@uni.ca", **columns: object) -> int:
    return insert(db, "users", email=email, password_hash="$argon2id$stand-in", **columns)


def rejects(db: Conn, error: type[Exception], table: str, **values: object) -> None:
    """Inserting this row fails with `error`. A savepoint keeps the test's transaction usable."""
    with pytest.raises(error), db.transaction():
        insert(db, table, **values)

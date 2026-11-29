"""The migration runner, tested against real Postgres.

Each test gets its own empty schema, so the tables its migrations create can't clash with
anything else in the test database.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.config import get_settings
from app.migrate import LOCK_ID, MigrationError, migrate


@pytest.fixture
def conninfo() -> Iterator[str]:
    """A connection string whose default schema is a fresh, empty one."""
    base = str(get_settings().database_url)
    schema = f"migrate_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        yield make_conninfo(base, options=f"-c search_path={schema}")
    finally:
        with psycopg.connect(base, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def write(directory: Path, name: str, text: str) -> None:
    (directory / name).write_text(text)


def query(conninfo: str, statement: sql.SQL | sql.Composed) -> list[tuple[object, ...]]:
    with psycopg.connect(conninfo) as conn:
        return conn.execute(statement).fetchall()


def applied_versions(conninfo: str) -> list[object]:
    return [
        row[0]
        for row in query(
            conninfo, sql.SQL("SELECT version FROM schema_migrations ORDER BY version")
        )
    ]


def table_exists(conninfo: str, table: str) -> bool:
    rows = query(conninfo, sql.SQL("SELECT to_regclass({})").format(sql.Literal(table)))
    return rows[0][0] is not None


def test_applies_migrations_in_order_and_records_them(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id int);")
    write(tmp_path, "002_add_a_thing.sql", "INSERT INTO things VALUES (1);")

    done = migrate(conninfo, tmp_path)

    assert done == ["001_create_things.sql", "002_add_a_thing.sql"]
    assert applied_versions(conninfo) == [1, 2]
    assert query(conninfo, sql.SQL("SELECT id FROM things")) == [(1,)]


def test_second_run_applies_nothing(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id int);")
    migrate(conninfo, tmp_path)

    assert migrate(conninfo, tmp_path) == []


def test_only_new_migrations_run_later(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id int);")
    migrate(conninfo, tmp_path)
    write(tmp_path, "002_create_others.sql", "CREATE TABLE others (id int);")

    assert migrate(conninfo, tmp_path) == ["002_create_others.sql"]
    assert applied_versions(conninfo) == [1, 2]


def test_failing_migration_leaves_nothing_behind(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id int);")
    write(tmp_path, "002_half_done.sql", "CREATE TABLE others (id int); SELECT 1 / 0;")

    with pytest.raises(MigrationError, match="002_half_done.sql failed and was rolled back"):
        migrate(conninfo, tmp_path)

    assert applied_versions(conninfo) == [1]
    assert table_exists(conninfo, "things")
    assert not table_exists(conninfo, "others")  # created by line 1 of 002, then rolled back


def test_edited_migration_is_refused(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id int);")
    migrate(conninfo, tmp_path)
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id bigint);")

    with pytest.raises(MigrationError, match="001_create_things.sql was edited after it ran"):
        migrate(conninfo, tmp_path)


def test_missing_applied_file_is_refused(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id int);")
    migrate(conninfo, tmp_path)
    (tmp_path / "001_create_things.sql").unlink()

    with pytest.raises(MigrationError, match="was applied, but its file is missing"):
        migrate(conninfo, tmp_path)


def test_new_migration_older_than_applied_ones_is_refused(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "002_create_things.sql", "CREATE TABLE things (id int);")
    migrate(conninfo, tmp_path)
    write(tmp_path, "001_create_others.sql", "CREATE TABLE others (id int);")

    with pytest.raises(MigrationError, match="older than migrations that already ran"):
        migrate(conninfo, tmp_path)


@pytest.mark.parametrize("name", ["1_short_number.sql", "001-dash.sql", "001_Capitals.sql"])
def test_badly_named_file_is_refused(conninfo: str, tmp_path: Path, name: str) -> None:
    write(tmp_path, name, "SELECT 1;")

    with pytest.raises(MigrationError, match="expected a name like"):
        migrate(conninfo, tmp_path)


def test_duplicate_version_numbers_are_refused(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_one.sql", "SELECT 1;")
    write(tmp_path, "001_two.sql", "SELECT 1;")

    with pytest.raises(MigrationError, match=r"share the version number\(s\) \[1\]"):
        migrate(conninfo, tmp_path)


def test_waits_for_another_runner_then_gives_up(conninfo: str, tmp_path: Path) -> None:
    write(tmp_path, "001_create_things.sql", "CREATE TABLE things (id int);")

    with psycopg.connect(conninfo, autocommit=True) as other_runner:
        other_runner.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))

        with pytest.raises(MigrationError, match="another process"):
            migrate(conninfo, tmp_path, lock_wait=0.5)

    assert not table_exists(conninfo, "things")

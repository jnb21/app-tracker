"""Applies the SQL files in app/migrations/ in order (decision 3 in docs/decisions.md).

Run by hand with `uv run python -m app.migrate`. The API also runs it at startup.
"""

import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import errors

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

# Any number works, as long as every process uses the same one: it means "migrations are running".
LOCK_ID = 7_301_000_001

FILE_NAME = re.compile(r"(\d{3})_[a-z0-9_]+\.sql")

CREATE_HISTORY_TABLE = b"""
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     integer     PRIMARY KEY,
    name        text        NOT NULL,
    checksum    bytea       NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now()
)
"""


class MigrationError(Exception):
    """A problem that must stop the app from starting."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: bytes
    checksum: bytes


def discover(directory: Path) -> list[Migration]:
    """Read every NNN_name.sql file, sorted by version, and check their names."""
    migrations = []
    for path in sorted(directory.glob("*.sql")):
        match = FILE_NAME.fullmatch(path.name)
        if match is None:
            raise MigrationError(f"{path.name}: expected a name like 001_create_users.sql")
        sql = path.read_bytes()
        migrations.append(Migration(int(match[1]), path.name, sql, hashlib.sha256(sql).digest()))

    versions = [m.version for m in migrations]
    duplicates = sorted({v for v in versions if versions.count(v) > 1})
    if duplicates:
        raise MigrationError(f"two migration files share the version number(s) {duplicates}")
    return migrations


def migrate(conninfo: str, directory: Path = MIGRATIONS_DIR, lock_wait: float = 60) -> list[str]:
    """Apply every migration that hasn't run yet. Returns the names of the ones applied now."""
    migrations = discover(directory)

    with psycopg.connect(conninfo, autocommit=True) as conn:
        # Wait at most `lock_wait` seconds for another process that is migrating.
        conn.execute(
            "SELECT set_config('lock_timeout', %s, false)", (f"{int(lock_wait * 1000)}ms",)
        )
        try:
            conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        except errors.LockNotAvailable as e:
            raise MigrationError("another process has been running migrations for too long") from e
        conn.execute("SELECT set_config('lock_timeout', '0', false)")

        try:
            conn.execute(CREATE_HISTORY_TABLE)
            applied = {
                version: (name, checksum)
                for version, name, checksum in conn.execute(
                    "SELECT version, name, checksum FROM schema_migrations"
                )
            }
            check_applied(applied, migrations)

            newest_applied = max(applied, default=0)
            done = []
            for migration in migrations:
                if migration.version in applied:
                    continue
                if migration.version < newest_applied:
                    raise MigrationError(
                        f"{migration.name} is older than migrations that already ran: "
                        "renumber it after the newest one"
                    )
                apply(conn, migration)
                done.append(migration.name)
            return done
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))


def check_applied(applied: dict[int, tuple[str, bytes]], migrations: list[Migration]) -> None:
    """Every migration that ran must still exist, unchanged."""
    files = {m.version: m for m in migrations}
    for version, (name, checksum) in sorted(applied.items()):
        migration = files.get(version)
        if migration is None:
            raise MigrationError(f"{name} was applied, but its file is missing")
        if migration.checksum != checksum:
            raise MigrationError(
                f"{migration.name} was edited after it ran. "
                "Never edit an applied migration: add a new one instead."
            )


def apply(conn: psycopg.Connection[tuple[object, ...]], migration: Migration) -> None:
    """Run one file and record it, in a single transaction: all of it applies, or none of it."""
    try:
        with conn.transaction():
            conn.execute(migration.sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                (migration.version, migration.name, migration.checksum),
            )
    except psycopg.Error as e:
        raise MigrationError(f"{migration.name} failed and was rolled back: {e}") from e


def main() -> None:
    from app.config import get_settings

    try:
        done = migrate(str(get_settings().database_url))
    except MigrationError as e:
        sys.exit(f"Migration error: {e}")
    print("\n".join(f"Applied {name}" for name in done) or "Already up to date.")


if __name__ == "__main__":
    main()

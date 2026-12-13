# App Tracker

A tracker for students' internship applications: fast to add to, easy to read at 400–500 applications a term, with email reminders so no interview or online assessment is missed.

This is a from-scratch rebuild. Its purpose, decisions and data model are in `docs/`:
- [`docs/purpose.md`](docs/purpose.md): what the app is for, who it serves, and its scope
- [`docs/decisions.md`](docs/decisions.md): architecture decisions and their trade-offs
- [`docs/data-model.md`](docs/data-model.md): the database tables and the reasoning behind them
- [`docs/hld.md`](docs/hld.md) and [`docs/lld.md`](docs/lld.md): the high-level and low-level design
- [`docs/tasks.md`](docs/tasks.md): the roadmap, task by task

## Local setup

You need [uv](https://docs.astral.sh/uv/) and Docker.

```bash
cp .env.example .env          # local settings (git-ignored)
docker compose up -d          # Postgres on 127.0.0.1:5440
cd backend
uv sync                       # creates backend/.venv from uv.lock
uv run uvicorn app.main:app --reload
```

In a second terminal, from `backend/`, start the worker. It sends queued emails; locally it only prints them, so confirmation links can be opened from its log:

```bash
uv run python -m app.email.worker
```

Then open http://localhost:8000/api/health or the API docs at http://localhost:8000/docs.

## Checks

From `backend/`:

```bash
uv run pytest                 # tests
uv run ruff check .           # lint
uv run ruff format --check .  # formatting
uv run mypy app tests         # types
```

GitHub Actions runs these same checks, against a fresh Postgres, on every pull request and every push to `main` (`.github/workflows/ci.yml`).

## Database

| | |
| --- | --- |
| Start / stop | `docker compose up -d` / `docker compose down` (data is kept) |
| Open a SQL shell | `docker compose exec db psql -U apptracker -d apptracker` |
| Databases | `apptracker` for development, `apptracker_test` for tests (tests empty it) |
| Wipe all local data | `docker compose down -v`, which deletes the volume. Data is gone for good. |

## Migrations

The schema is built from the numbered SQL files in `backend/app/migrations/` (rules in that folder's README).
The API applies new ones automatically at startup. To run them by hand, from `backend/`:

```bash
uv run python -m app.migrate
```

The applied ones are recorded in the `schema_migrations` table, with a checksum of each file. **Never edit a migration that has run**: the app refuses to start if one changed. Add a new migration instead.

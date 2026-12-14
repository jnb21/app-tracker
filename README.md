# App Tracker

A tracker for students' internship applications: fast to add to, easy to read at 400–500 applications a term, with email reminders so no interview or online assessment is missed.

**Live:** https://apptracker.fyi

**Try it without signing up:** click **Try the demo account** on the sign-in page, or sign in with `demo@example.com` / `Demo-2027-tracker`. It's shared by everyone, so its profile, password and email can't be changed, and its sample data (40 applications, plus last year's archived search) is refilled when the API starts and most of it is gone. `cd backend && uv run python -m app.demo` resets it by hand. `APPTRACKER_DEMO_ACCOUNT=true` turns it on (Docker and Render have it on).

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
docker compose up -d db       # Postgres on 127.0.0.1:5440
cd backend
uv sync                       # creates backend/.venv from uv.lock
uv run uvicorn app.main:app --reload
```

In a second terminal, from `backend/`, start the worker. It sends queued emails; locally it only prints them, so confirmation links can be opened from its log:

```bash
uv run python -m app.email.worker
```

Then open http://localhost:8000/api/health or the API docs at http://localhost:8000/docs.

In a third terminal, start the frontend (you also need [Node.js](https://nodejs.org/) 26):

```bash
cd frontend
npm ci                        # installs exactly what package-lock.json lists
npm run dev                   # http://localhost:5173, with /api sent to the API on :8000
```

Open **http://localhost:5173**, not `127.0.0.1:5173`: the API accepts changes only from the address in `APPTRACKER_PUBLIC_ORIGIN` (`http://localhost:5173` by default), its protection against CSRF. To confirm a new account, open the link the worker printed.

After changing the API, regenerate the frontend's types with `npm run api:types` (from `frontend/`).

## Run the whole app in Docker

The production-style way: four containers, built from this repo.

```bash
cp .env.example .env          # once
docker compose up -d --build  # then open http://localhost:8090
docker compose logs -f worker # emails are printed here: open the confirmation link from it
docker compose down           # stop (the database is kept)
```

| Container | Image | What it runs |
| --- | --- | --- |
| `db` | `pgvector/pgvector` | Postgres, on `127.0.0.1:5440` |
| `api` | `backend/Dockerfile` | The API. It runs the migrations when it starts |
| `worker` | the same backend image | Reminders, sending the outbox, hourly housekeeping |
| `web` | `frontend/Dockerfile` | Caddy: serves the built frontend on `127.0.0.1:8090` and sends `/api` to the API |

To develop with `uv` and Vite instead (the sections above), start only the database: `docker compose up -d db`. The Docker stack and the development servers share the same database.

Sign-in uses a `Secure` cookie. Chrome and Firefox accept it on `http://localhost`; Safari may not, so test locally in Chrome or Firefox (production is HTTPS).

## Checks

From `backend/`:

```bash
uv run pytest                 # tests
uv run ruff check .           # lint
uv run ruff format --check .  # formatting
uv run mypy app tests         # types
```

From `frontend/`:

```bash
npm run typecheck             # types
npm run lint                  # lint
npm run format:check          # formatting
npm run build                 # production build
```

GitHub Actions runs these same checks (the backend against a fresh Postgres) on every pull request and every push to `main` (`.github/workflows/ci.yml`).

## Database

| | |
| --- | --- |
| Start / stop | `docker compose up -d db` / `docker compose down` (data is kept) |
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

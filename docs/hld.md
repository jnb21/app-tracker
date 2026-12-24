# App Tracker: high-level design (HLD)

The system seen from above: its parts, how they connect, how data flows between them, and how it runs in production. It starts from the old job-tracker's architecture (the app on apptracker.fyi) and adapts it to the decisions in [`decisions.md`](decisions.md). The details of each part are in [`lld.md`](lld.md), and the tables in [`data-model.md`](data-model.md).

## 1. What the system does

A web app where students track 400–500 internship applications per term ([`purpose.md`](purpose.md)). Its four core jobs:
1. Add an application fast, by pasting the posting's link.
2. See where everything stands at a glance.
3. Move an application through its stages, with a dated history.
4. Never miss an interview or assessment: email reminders.

## 2. Context

```mermaid
flowchart LR
    student([Student, in a browser])
    subgraph apptracker [App Tracker]
        system[apptracker.fyi]
    end
    ses[Amazon SES<br/>sends email]
    sites[Job sites<br/>posting pages]
    claude[Claude API<br/>later: autofill and AI]
    s3[(Amazon S3<br/>nightly backups)]

    student -- HTTPS --> system
    system -- reminder, confirmation<br/>and reset emails --> ses
    ses -- email --> student
    system -- fetch a posting --> sites
    system -. later .-> claude
    system -- pg_dump --> s3
```

## 3. The parts (containers)

```mermaid
flowchart TB
    browser([Browser: React app])

    subgraph ec2 [One EC2 server, Docker Compose]
        caddy[Caddy<br/>HTTPS, static files, routing]
        api[API<br/>FastAPI]
        worker[Worker<br/>reminders and email]
        db[(Postgres 19<br/>+ pgvector)]
        agent[Agent<br/>later: AI features]
    end

    ses[Amazon SES]
    s3[(Amazon S3)]

    browser -- "HTTPS :443" --> caddy
    caddy -- "/ → built frontend files" --> caddy
    caddy -- "/api/* → :8000" --> api
    api --> db
    worker --> db
    worker --> ses
    agent -. later .-> api
    db -- nightly backup --> s3
```

| Part | Job | Talks to | Status |
| --- | --- | --- | --- |
| **Browser app** | React + TypeScript, built to static files | Caddy only, same origin | To build |
| **Caddy** | HTTPS certificates, serves the built frontend, sends `/api/*` to the API, security headers | API | To adapt from the old app |
| **API** | Every user request: accounts, searches, applications, notes, events | Postgres | **Built:** accounts, tracker, notes, events, autofill (steps 5–8) |
| **Worker** | Turns due reminders into emails, sends the outbox through SES, hourly housekeeping | Postgres, SES | **Built:** reminders, sending (console sender), housekeeping. SES in step 11 |
| **Postgres** | All data. Migrations run at API startup | — | **Built**: 18 migrations |
| **Agent** | Reads postings the page's own data doesn't cover; answers questions about the user's applications, read-only (decisions 13 and 17) | Claude's API and job sites. Never the database directly: the API, which it runs inside, does the chatbot's lookups and checks its answers | **Built:** reading postings, the chatbot |
| **S3** | Nightly `pg_dump` backups | — | To adapt from the old app |

Only Caddy is reachable from the internet (ports 80 and 443). The API, the worker and Postgres are on Docker's private network.

## 4. From the old architecture to the new one

| Old job-tracker | App Tracker | Why (decision) |
| --- | --- | --- |
| 8 containers: Caddy, nginx web, API, internal API, agent, agent worker, Postgres | **4 to start:** Caddy, API, worker, Postgres. The agent comes back with the AI features | Simple over clever. Each part has to earn its place |
| nginx container serving the frontend and proxying `/api` and `/agent` | **Caddy does both**: it serves the built files and proxies `/api` | One proxy instead of two in a row |
| JWT access tokens + rotating refresh tokens, plus cookie sessions | **Server-side cookie sessions only** | 4 |
| bcrypt | **Argon2id** | 4 |
| Email sent directly with Resend | **Postgres outbox + worker + SES** | 5 |
| No reminders | **Reminders** planned from events, sent by the worker | 5, core job 4 |
| CORS between origins | **Same origin**: no CORS. CSRF checked with the `Origin` header | 4 |
| Raw SQL with psycopg2, hand-written migration runner | Raw SQL with **psycopg 3** + a connection pool; the runner with **checksums and an advisory lock** | 2, 3 |
| Seasons | **Searches**: an internship term, or (later) a full-time hunt | purpose §2 |
| Internal API (`api-internal`) so the agent worker never gets the database URL | The email worker is our own code, so it reads the database directly. **The isolation idea is kept for the agent** when AI returns | 5 |
| Postgres 18, pgvector | Postgres 19, pgvector | — |
| Render, then one EC2 server | One EC2 server from the start | 1 |
| Nightly `pg_dump` to S3 | Same | — |

## 5. Main data flows

**A request from the browser.** The browser sends the `__Host-session` cookie → Caddy → API. `check_origin` refuses requests from other sites that change data. `current_user` finds the session. The route runs its SQL in one transaction, filtered by the user's id.

**Adding an application (core job 1).** The student pastes a link → the API starts an import and reads the posting page in the background, with the agent if the page's own data isn't enough → the form fills in, and says what's missing → saving inserts the application and its first history row in one transaction.

**A reminder (core job 4).** Saving an event plans its reminders (48 hours before, and the morning of, in the user's time zone). The worker checks every few seconds: due reminders become outbox emails, and outbox emails are sent through SES with retries. Missed or failed ones are shown in the app. Sequence diagrams for these are in [`lld.md`](lld.md).

## 6. Deployment

**For now (decision 12):** Render's free plan. The frontend is a static site, the API runs the worker inside it, the database is Render Postgres, and email goes through Resend. `render.yaml` describes it, and `deploy/render/README.md` is the runbook. The plan below is the target once the app has users.

- **One EC2 server** in ca-central-1, running Docker Compose (as the old app does). The production compose file lives in `deploy/aws/`.
- **Deploying:** build the images, run `docker compose up -d`. The API applies new migrations at startup, under the advisory lock.
- **The old app:** no data transfer for now. apptracker.fyi moves to the new app once it's ready (decision 8).
- **Backups:** nightly `pg_dump` to S3, kept as in the old app, and tested by actually restoring one.

## 7. Cross-cutting concerns

| Concern | How |
| --- | --- |
| **Security** | Sessions in a `__Host-` cookie (HttpOnly, Secure, SameSite=Lax), only hashes stored · CSRF `Origin` check on every change · ownership checked in every query, 404 rather than 403 · rate limits on sign-in and sign-up · no account enumeration · the database enforces its own rules with constraints · secrets only in environment variables |
| **Reliability** | Every email goes through the outbox: nothing lost on a crash, at most one email per reminder, failures visible · one transaction per request · the database answers `/api/health` (503 when down) |
| **Scale** | About 500 applications per user per term. Lists are paged and filtered in SQL, with indexes written for the actual queries. One server handles far more than the expected users |
| **Cost** | Under $20–30 a month (principle 6): one small EC2 server, SES at cents, Claude only where it pays off, with usage limits |
| **Quality** | CI runs lint, formatting, types and tests against a real Postgres on every PR. Nothing merges without review |

## 8. The future app

A second app will build on this one (purpose §8). It isn't designed yet. The foundation keeps **accounts** (`auth/`) and **application data** separate from the tracker's screens, so the future app can reuse them through the API, with its own way to start a session if it needs one (decision 4).

```mermaid
flowchart LR
    tracker[App Tracker frontend] --> api[API]
    future[Future app] -. reuses accounts and data .-> api
    api --> db[(Postgres)]
```

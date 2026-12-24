# App Tracker: tasks

The roadmap: the old job-tracker's features (the inventory in [`purpose.md`](purpose.md) §4), adapted to the design in [`hld.md`](hld.md) and [`lld.md`](lld.md), and split into tasks of about one PR each. ✅ done · 🔄 open PR · blank: to do.

## Steps 1–4: foundation ✅

| | Task | PR |
| --- | --- | --- |
| ✅ | Purpose, decisions, data model | #1 |
| ✅ | Backend skeleton (uv, FastAPI, settings, `/api/health`) | #2 |
| ✅ | Local Postgres 19 + pgvector in Docker | #3 |
| ✅ | Connection pool, `get_db`, health checks the database | #4 |
| ✅ | Migration runner | #5 |
| ✅ | Account tables (001–004) | #6 |
| ✅ | Tracker and email tables (005–011) | #7 |
| ✅ | CI on every PR | #8 |

## Step 5: accounts

| | Task | PR |
| --- | --- | --- |
| ✅ | One error format, 503 when the database is down (decisions 8, 9) | #9 |
| ✅ | Password hashing: Argon2id, legacy bcrypt | #10 |
| ✅ | Sessions, `current_user`, CSRF `Origin` check, `/me`, sign-out | #11 |
| ✅ | Sign-up with email confirmation (decision 10) | #12 |
| ✅ | Sign-in, resend the confirmation link | #14 |
| ✅ | HLD, LLD and this task list | #14 |
| ✅ | Move `auth/` and `email/` into the standard feature layout (decision 11). Behavior unchanged: the same 116 tests pass | #14 |

## Step 6: the email worker (core job 4 depends on it)

| | Task | PR |
| --- | --- | --- |
| ✅ | Console sender (dev and tests) and plain-text templates. The SES sender moved to step 11 | #16 |
| ✅ | Worker: send the outbox with retries, `FOR UPDATE SKIP LOCKED`, failures visible. Clear secret links from `params` once an email is sent | #17 |
| ✅ | Worker: hourly housekeeping (sessions, tokens, rate-limit rows, outbox). Purging accounts and applications comes with those features | #18 |

## Step 7: the tracker (core jobs 1–3)

| | Task |
| --- | --- |
| ✅ | Searches: create, list, rename, archive, delete when empty |
| ✅ | Onboarding survey (`mode`) and the first search |
| ✅ | Applications: create (duplicate warning), detail, edit, delete after a confirmation |
| ✅ | Applications list: filters, search (including notes), sort, pages |
| ✅ | Stages: move, history, undo the last move, correct a date |
| ✅ | Bulk stage changes and deletes |
| ✅ | Summary: counts per stage, "needs attention" (including no response in 30 days) |
| ✅ | Notes |
| ✅ | Autofill: fetch a posting link safely (time and size limits, public addresses only), extract the fields without AI |

## Step 8: events and reminders (core job 4)

| | Task |
| --- | --- |
| ✅ | Events: add, reschedule, done, cancel, the "Upcoming" panel |
| ✅ | Planning reminders (48 h before, the morning of, in the user's time zone) |
| ✅ | Worker: turn due reminders into emails (missed and skipped shown in the app) |

## Step 9: the rest of accounts (needs the worker)

| | Task |
| --- | --- |
| ✅ | Password reset |
| ✅ | Profile: name, phone, time zone, reminder emails |
| ✅ | Change email and change password |
| ✅ | Signed-in devices, sign out one or all |
| ✅ | Account deletion with the 7-day grace period, and restore; housekeeping deletes the account after 7 days |

## Step 10: the frontend

| | Task |
| --- | --- |
| ✅ | Vite + React + TypeScript skeleton, ESLint + Prettier, API types generated from OpenAPI, CI job |
| ✅ | Sign-up, confirm, sign-in, sign-out pages |
| ✅ | Main screen: searches, the applications list, the pipeline cards |
| ✅ | Add an application with autofill; detail view with history, notes and events |
| ✅ | Upcoming panel and reminder statuses |
| ✅ | Profile and settings |
| 🔄 | The demo account from the old app: "Try the demo account", the same sample data, locked settings |

## Step 11: production

| | Task |
| --- | --- |
| ✅ | Backend and frontend Dockerfiles; `compose.yaml` runs the whole app locally: Caddy (the frontend and `/api`), API, worker, Postgres |
| ✅ | Production compose file for EC2 (`deploy/aws/`): HTTPS, secrets, restart policies, CSP, and the runbook |
| ✅ | SES sender (`APPTRACKER_EMAIL_SENDER=ses`), credentials from the server's IAM role |
| 🔄 | Render for now (decision 12): `render.yaml`, the worker inside the API, the Resend sender, the runbook |
| | Render: create the database, Resend's domain (SPF, DKIM), the Blueprint, apptracker.fyi |
| | Upgrade the Render database to the paid plan before its free month ends (around January 8, 2027) |
| | Branch protection on `main` requiring CI |
| | Later, with users: AWS (`deploy/aws/`): SES out of the sandbox, backups, move apptracker.fyi |

## Step 12: reading postings with an agent, then RAG (decision 13)

| | Task |
| --- | --- |
| ✅ | Phase 1, no AI: `postings` table, background imports, validated schema, warning when the description is missing or only a summary |
| 🔄 | Phase 2: the agent, with our fetcher as its only tool |
| 🔄 | Phase 3: the browser for pages drawn by a script; test 10–15 real links, then add search if it helps |
| 🔄 | Key points of a description, with the full text behind a button (decision 14) |
| 🔄 | Phase 4: RAG, embeddings and semantic search over the descriptions (decision 15) |
| 🔄 | Phase 5: the read-only chatbot (decision 17) |
| | One budget for all AI costs: per user per day, and in total per month |

## Later (purpose §4)

Company logos · drafts of unfinished applications · moving an application to another term · Google sign-in · resume and cover letter per application · salary · CSV export and import · calendar export (`.ics`) · the full-time version · the future app.

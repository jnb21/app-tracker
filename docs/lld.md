# App Tracker: low-level design (LLD)

Inside each part from [`hld.md`](hld.md): the code modules, every API endpoint, the key flows step by step, and the state machines. The tables are in [`data-model.md`](data-model.md). ✅ marks what is built.

## 1. Backend modules

### Every feature folder has the same files, with the same roles

Organized by feature (decision 7). Inside a feature, each file has one job, and the job is the same in every feature: once you know how one feature works, you know them all.

```
app/<feature>/
├── routes.py       HTTP only: the APIRouter, dependencies (current_user, get_db), status codes
├── schemas.py      Pydantic request and response models: the API contract (and the TypeScript types)
├── service.py      The rules: checks, decisions, raising ApiError, calling repositories in order
├── repository.py   SQL only (decision 2): takes a connection, returns models, never raises ApiError
└── models.py       Frozen dataclasses for rows, filled by psycopg's class_row
```

A feature only has the files it needs, always with these names and roles. It may add **helper modules** for one well-defined job (for example `auth/passwords.py`). Those follow the same rules as `service.py`, except helpers that read the HTTP request (`cookies.py`, `dependencies.py`), which belong with `routes.py`.

```mermaid
flowchart LR
    routes[routes.py<br/>HTTP] --> schemas[schemas.py<br/>request and response]
    routes --> service[service.py<br/>rules]
    service --> repository[repository.py<br/>SQL]
    repository --> models[models.py<br/>rows]
    service --> models
    repository --> db[(Postgres)]
    service -. "another feature's service.py,<br/>never its repository.py" .-> other[other feature]
```

**The rules:**
1. **Calls go one way:** routes → service → repository. A repository never calls a service, and nothing calls a route.
2. **Only `routes.py` knows about HTTP** (requests, cookies, status codes). The others can be called from the worker or from tests the same way.
3. **Only `repository.py` contains SQL.** Values go through placeholders, and names through `psycopg.sql` (decision 2).
4. **A feature uses another feature through its `service.py`**, never through its repository. That keeps each table owned by one feature.
   - **The one exception: `demo/repository.py`** writes the demo account's sample rows (searches, applications, stage history, notes, events, reminders) directly. They're dated in the past, which no feature's service can do, and every query is limited to the demo account's rows. The account itself is created through `auth/service.py`.
5. **The transaction belongs to the request** (`get_db`). Services and repositories never commit, except for a write that must survive a failure (such as a failed sign-in), and that's done in the service with a comment saying why.

**Example: one request through the layers (sign-in)**

```mermaid
sequenceDiagram
    participant R as auth/routes.py
    participant S as auth/service.py
    participant P as auth/passwords.py
    participant Q as auth/repository.py

    R->>S: login(db, LoginRequest, network)
    S->>Q: recent_failures(email, network)
    S->>Q: find_account(email) → Account (models.py)
    S->>P: verify_password(hash, password)
    S->>Q: create_session(...) → token
    S-->>R: (CurrentUser, token)
    R->>R: set the cookie, return MeResponse (schemas.py)
```

### The modules

```
backend/app/
├── main.py            ✅ app, lifespan (migrate, then open the pool), app-wide check_origin, routers
├── config.py          ✅ settings from environment variables, checked at startup
├── db.py              ✅ connection pool, get_db (one transaction per request), one()
├── embeddings.py      ✅ turns texts into vectors with Cloudflare Workers AI
├── claude.py          ✅ the Claude client, or none without a key
├── text.py            ✅ comparing texts, to check quotes
├── keep_awake.py      ✅ calls the API's own address so a free host doesn't put it to sleep
├── errors.py          ✅ ApiError and the error handlers: {"error": {"code", "message"}}
├── migrate.py         ✅ migration runner (checksums, advisory lock)
├── migrations/        ✅ 001–018
├── auth/              ✅ accounts and sessions
│   ├── routes.py  schemas.py  service.py  repository.py  models.py
│   ├── + passwords.py     helper: Argon2id, the rules for new passwords
│   ├── + rate_limits.py   helper: the sign-up and sign-in limits (their SQL is in repository.py)
│   ├── + tokens.py        helper: random tokens and their SHA-256
│   ├── + cookies.py       helper: the session cookie (HTTP, used by routes only)
│   └── + dependencies.py  current_user, check_origin, client_network (HTTP, used by every feature's routes)
├── email/             ✅ the outbox. Other features call service.queue_email
│   ├── service.py  repository.py
│   ├── + senders.py       helper: console sender (dev and tests), SES sender (production)
│   ├── + templates/       plain-text templates, rendered when sent
│   └── + worker.py        the worker process: plan, queue, send, housekeeping
├── profile/           profile, onboarding survey, time zone, signed-in devices, account deletion
├── searches/          terms and full-time searches
├── applications/      applications, stages and history, bulk changes, summary
├── notes/             notes on applications
├── events/            events and the reminders they plan
├── demo/              the shared demo account: created or repaired at startup, sample data refilled
│   ├── service.py  repository.py  __main__.py (`python -m app.demo` resets it)
│   ├── + sample.py        helper: the sample companies, roles, notes and stage weights
├── jobsearch/         searching job descriptions by meaning (decision 15)
│   ├── routes.py  schemas.py  service.py  repository.py  models.py
│   └── + chunks.py        helper: splits a description into passages
├── chat/              questions about one's own applications (decision 17)
│   ├── routes.py  schemas.py  service.py  repository.py  models.py
│   ├── + lookups.py       helper: what Claude may look up, always read-only and for one user
│   ├── + assistant.py     helper: Claude looks things up, then answers
│   └── + runner.py        helper: answers in background threads
├── keypoints/         the key points of a job description (decision 14)
│   ├── routes.py  schemas.py  service.py  repository.py  models.py
│   ├── + reader.py        helper: Claude quotes the description, and the quotes are checked
│   └── + runner.py        helper: runs the reader in background threads
└── postings/          importing a posting link to fill the form (autofill, decision 13)
    ├── routes.py  schemas.py  service.py  repository.py  models.py
    ├── + importer.py      helper: reads pages in background threads, then stores the result
    ├── + fetcher.py       helper: fetches a page safely (public addresses only, time and size limits)
    ├── + extract.py       helper: reads the fields from the HTML, without AI
    ├── + page.py          helper: a page as numbered lines, for the agent
    ├── + agent.py         helper: Claude finds the posting on the page, and its answer is checked
    └── + browser.py       helper: opens a page drawn by a script in Cloudflare's browser
```

Each folder holds the standard files it needs (`email/` has no routes yet). `+` marks a feature's helper modules.

## 2. API endpoints

All under `/api`. Requests that change data need our `Origin` (decision 4). Errors use the shared format, with the codes listed in §6.

**Accounts and sessions**

| Method | Path | What it does | |
| --- | --- | --- | --- |
| GET | `/health` | Is the API up and the database reachable (200 or 503) | ✅ |
| POST | `/auth/register` | Sign up. Always 202 "check your inbox" (decision 10) | ✅ |
| POST | `/auth/verify-email` | Use the confirmation link once, then sign in | ✅ |
| POST | `/auth/verify-email/resend` | A new confirmation link. Always 202 | ✅ |
| POST | `/auth/login` | Sign in | ✅ |
| POST | `/auth/logout` | End this session | ✅ |
| POST | `/auth/password-reset/request` | Email a reset link. Always 202 | ✅ |
| POST | `/auth/password-reset/confirm` | Set a new password with the link, ending every session | ✅ |
| GET | `/me` | The signed-in user | ✅ |
| PATCH | `/me` | Display name, phone, time zone, reminder emails | ✅ |
| POST | `/me/onboarding` | The survey answer (`mode`) and the first search, once | ✅ |
| POST | `/me/email` | Change email: a link to the new address | ✅ |
| POST | `/auth/confirm-email-change` | Use that link | ✅ |
| POST | `/me/password` | Change password, ending the other sessions | ✅ |
| GET | `/me/sessions` | Signed-in devices | ✅ |
| DELETE | `/me/sessions/{id}`, POST `/me/sessions/revoke-all` | Sign out one device, or all of them | ✅ |
| DELETE | `/me` | Request deletion (7-day grace period) | ✅ |
| POST | `/me/restore` | Cancel a pending deletion | ✅ |

**Tracker**

| Method | Path | What it does | |
| --- | --- | --- | --- |
| GET, POST | `/searches` | List (newest term first, archived hidden) / create | ✅ |
| PATCH, DELETE | `/searches/{id}` | Rename or archive / delete (only when empty) | ✅ |
| GET | `/searches/{id}/summary` | Count per stage, plus "needs attention" | ✅ |
| POST | `/searches/{id}/applications` | Create (with the duplicate warning) and the first history row | ✅ |
| GET | `/searches/{id}/applications` | One filtered, sorted page (`stage`, `q`, `sort`, `cursor`, `limit`) | ✅ |
| GET, PATCH, DELETE | `/applications/{id}` | Detail (includes the job description) / edit / delete (for good; the page confirms first) | ✅ |
| POST | `/applications/{id}/key-points` | The key points of its job description. The first call starts finding them; call again while `pending` | ✅ |
| GET | `/job-descriptions/search?q=…&search_id=…` | The closest job descriptions, by meaning and exact words, with their best passages. The best ones, not all of them | ✅ |
| POST | `/chat/questions` | Ask about one's own applications. 202: the answer comes in the conversation | ✅ |
| GET | `/chat/conversations/{id}` | Its questions and answers. Call again while the last one is `pending` | ✅ |
| POST | `/applications/{id}/stage` | Move to a stage, recorded in the history | ✅ |
| POST | `/applications/{id}/stage/undo` | Undo the last move, within 10 minutes of it | ✅ |
| POST | `/applications/bulk` | Change the stage of, or delete, several at once | ✅ |
| GET | `/applications/{id}/history` | The dated stage history | ✅ |
| PATCH | `/stage-changes/{id}` | Correct when a move happened (`happened_on`) | ✅ |
| GET, POST | `/applications/{id}/notes` | List / add | ✅ |
| PATCH, DELETE | `/notes/{id}` | Edit / delete | ✅ |
| GET, POST | `/applications/{id}/events` | List / add (plans its reminders) | ✅ |
| GET | `/searches/{id}/events?days=7` | The "Upcoming" panel | ✅ |
| PATCH, DELETE | `/events/{id}` | Reschedule, mark done or cancel (replans or cancels reminders) / delete | ✅ |
| POST | `/postings` | Start importing a posting link (autofill): 202, `pending` | ✅ |
| GET | `/postings/{id}` | The import: its status, the fields found, what's missing, and whether the description is complete | ✅ |

## 3. Key flows

### Sign-up and confirming the email ✅

```mermaid
sequenceDiagram
    actor S as Student
    participant B as Browser
    participant A as API
    participant D as Postgres
    participant W as Worker
    participant E as SES

    S->>B: email, password
    B->>A: POST /auth/register
    A->>D: count recent sign-ups from this network
    A->>A: check the email, password rules, time zone. Hash the password
    A->>D: user (unconfirmed) + token hash + email in the outbox, one transaction
    A-->>B: 202 "check your inbox" (the same for every email)
    W->>D: claim the pending email
    W->>E: send the link
    E-->>S: confirmation email
    S->>B: click the link → page with a button
    B->>A: POST /auth/verify-email {token}
    A->>D: use the token once (UPDATE … RETURNING), mark the email confirmed, create a session
    A-->>B: 200 + Set-Cookie __Host-session
```

### Sign-in ✅

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant D as Postgres

    B->>A: POST /auth/login {email, password}
    A->>D: recent failures for this email (from this network / from anywhere)
    alt over a limit
        A-->>B: 429 + Retry-After
    end
    A->>D: find the account
    alt unknown email or wrong password
        A->>A: check the dummy hash (unknown email: same time)
        A->>D: record the failure and COMMIT it
        A-->>B: 401 "Email or password is incorrect"
    else unconfirmed email
        A-->>B: 403 email_not_confirmed
    else right password
        A->>D: clear failures. If the hash is outdated: store a new one. Create a session
        A-->>B: 200 + Set-Cookie
    end
```

### Adding an application and moving it

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant J as Job site
    participant C as Claude
    participant D as Postgres

    B->>A: POST /postings {url}
    A->>D: insert the import (pending), COMMIT
    A-->>B: 202 {id, status: pending}
    par in a background thread
        A->>J: fetch the page (time limit, size limit, public addresses only)
        opt the page's own data isn't enough, and no limit is reached
            A->>C: the link, then the page as numbered lines
            C-->>A: another page to read, or the fields and the description's line numbers
            Note over A,C: page empty? opened in Cloudflare's browser, then read again
            A->>A: keep only what the pages say, copy the lines
        end
        A->>D: ready + the fields found, or failed
    and until it's no longer pending
        B->>A: GET /postings/{id}
        A-->>B: {status, fields, missing, description_quality}
    end
    B->>B: fill in the form, warn if the description isn't complete
    B->>A: POST /searches/{id}/applications
    A->>D: same company + role in this search?
    alt duplicate and not confirmed
        A-->>B: 409 possible_duplicate (the form offers "Save anyway")
    else
        A->>D: application + first stage_changes row, one transaction
        A-->>B: 201
    end
    B->>A: POST /applications/{id}/stage {to: interviewing}
    A->>D: UPDATE stage + INSERT stage_changes, one transaction
    A-->>B: 200
```

### A reminder going out

```mermaid
sequenceDiagram
    participant A as API
    participant D as Postgres
    participant W as Worker
    participant E as SES

    A->>D: event + reminders (48 h before, morning of), one transaction
    loop every few seconds
        W->>D: due pending reminders, FOR UPDATE SKIP LOCKED
        W->>W: still worth sending? (event scheduled, email confirmed, not too late)
        W->>D: email in the outbox + reminder queued, one transaction
        W->>D: due pending emails, FOR UPDATE SKIP LOCKED
        W->>E: send
        alt sent
            W->>D: sent, clear params
        else temporary error
            W->>D: attempts + 1, retry later (1 min, 5 min, 30 min, 2 h)
        else permanent error, or 5th attempt
            W->>D: failed (shown in the app)
        end
    end
```

## 4. State machines

**An application's stage** (the `stage` domain). Any move is allowed: real searches skip steps. Every move is a `stage_changes` row.

```mermaid
stateDiagram-v2
    [*] --> saved
    [*] --> applied
    saved --> applied
    applied --> online_assessment
    applied --> interviewing
    online_assessment --> interviewing
    interviewing --> offer
    offer --> accepted
    applied --> rejected
    online_assessment --> rejected
    interviewing --> rejected
    offer --> rejected
    saved --> withdrawn
    applied --> withdrawn
    interviewing --> withdrawn
    offer --> withdrawn
```

**A reminder**

```mermaid
stateDiagram-v2
    [*] --> pending: event saved
    pending --> queued: due and still valid (its email is in the outbox)
    pending --> cancelled: event cancelled, rescheduled or deleted
    pending --> missed: too late when reached (shown in the app)
    pending --> skipped: email not confirmed, reminders off, or deletion pending
```

**An outbox email**

```mermaid
stateDiagram-v2
    [*] --> pending: queued
    pending --> sent: SES accepted it
    pending --> pending: temporary error, retried later
    pending --> failed: permanent error, or 5th attempt (shown in the app)
    pending --> cancelled: its event was cancelled first
```

**An import of a posting link**

```mermaid
stateDiagram-v2
    [*] --> pending: link submitted
    pending --> ready: page read (some fields can still be missing)
    pending --> failed: page unavailable, not a job posting, an error, or still pending after 5 minutes
```

## 5. Background jobs (the worker)

One process, `python -m app.email.worker`, the same codebase and image as the API.

| Job | How often | What |
| --- | --- | --- |
| Queue reminders | every ~5 s | Due `pending` reminders → outbox emails (§3) |
| Send emails | every ~5 s | Due `pending` outbox rows → SES, with retries |
| Housekeeping | hourly | The deletions listed in data-model.md: expired sessions and tokens, old rate-limit rows, applications left in the trash of an earlier version, accounts 7 days after a deletion request, old outbox rows, imports and chat questions after 30 days |
| Follow-ups | daily (later) | Full-time searches: "no response in 30 days" emails |

## 6. Error codes

| Status | Code | When |
| --- | --- | --- |
| 401 | `not_signed_in` | No valid session |
| 401 | `invalid_credentials` | Wrong email or password |
| 403 | `bad_origin` | A request that changes data, from another site |
| 403 | `wrong_password` | The current password, needed to change the password or email or to delete the account, is wrong |
| 403 | `deletion_pending` | The account is in its 7-day deletion grace period: only `/me`, restore and sign-out work |
| 403 | `email_not_confirmed` | Right password, email not confirmed yet |
| 400 | `invalid_link` | A link token that is unknown, used or expired |
| 400 | `invalid_cursor` | A page cursor that is malformed or made for another sort |
| 404 | `not_found` | Unknown URL, or something that isn't yours |
| 409 | `already_onboarded` | The welcome survey was already answered |
| 409 | `search_exists` | A search for this term already exists |
| 409 | `search_not_empty` | Deleting a search that has applications (archive it instead) |
| 409 | `same_stage` | Moving an application to the stage it's already at |
| 409 | `nothing_to_undo` | No move in the last 10 minutes (the first history row can't be undone) |
| 409 | `email_taken` | Confirming an email change after another account took that address |
| 409 | `not_pending_deletion` | Restoring an account that isn't being deleted |
| 409 | `possible_duplicate` | Same company and role in this search (send `confirm_duplicate` to save anyway) |
| 422 | `invalid_input` | Fields missing or of the wrong type (with `fields`) |
| 422 | `invalid_email`, `invalid_time_zone`, `password_too_short`, `password_too_long`, `password_too_common`, `password_is_email` | Specific validation problems |
| 422 | `date_in_future` | An applied date or a move dated after the user's today |
| 422 | `same_email` | Changing the email to the one already in use |
| 429 | `rate_limited` | Too many attempts, 5 posting links still being read, or a limit of the chat (with `Retry-After`) |
| 500 | `internal_error` | A bug. Details are only in the server log |
| 503 | `chat_unavailable` | There is no Claude API key, so questions can't be answered |
| 503 | `database_unavailable` | The database can't be reached |

## 7. Settings

All read by `config.py` with the `APPTRACKER_` prefix.

| Variable | Used for | |
| --- | --- | --- |
| `APPTRACKER_ENVIRONMENT` | `development`, `test` or `production` | ✅ |
| `APPTRACKER_DATABASE_URL` | Postgres. Required | ✅ |
| `APPTRACKER_PUBLIC_ORIGIN` | The site's address, for the Origin check and email links | ✅ |
| `APPTRACKER_KEEP_AWAKE_URL` | The API's public health address, called every 10 minutes on a free host. Optional | ✅ |
| `APPTRACKER_TEST_DATABASE_URL` | Tests only. Must name a `*_test` database | ✅ |
| `APPTRACKER_EMAIL_SENDER` | `console` or `ses` | worker |
| `APPTRACKER_EMAIL_FROM`, `AWS_REGION` | SES | worker |
| `APPTRACKER_ANTHROPIC_API_KEY` | Reading postings, key points and the chatbot. Optional: without it, they are off | ✅ |
| `APPTRACKER_AGENT_MODEL` | The Claude model for all three (`claude-haiku-5-5`) | ✅ |
| `APPTRACKER_CLOUDFLARE_ACCOUNT_ID`, `APPTRACKER_CLOUDFLARE_API_TOKEN` | The browser for pages drawn by a script. Optional, and only used with the agent | ✅ |
| `APPTRACKER_CLOUDFLARE_AI_TOKEN` | Search by meaning in job descriptions, used by the API and the worker. Optional: without it, exact words only | ✅ |

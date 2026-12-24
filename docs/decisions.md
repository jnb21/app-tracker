# Decisions

Architecture decisions for the rebuild: what was chosen, why, and what was given up. Newest at the bottom. A decision is changed by adding a new entry, not by editing an old one.

## 1. Stack: Postgres + FastAPI + React, on one AWS server

**Chosen:** Postgres (with pgvector later), Python + FastAPI, React + Vite, one EC2 server running Docker Compose, and Amazon SES for email.

**Why:**
- The data is relational.
- Python is strongest for the AI and page-reading features.
- FastAPI is small and explicit, so every route can be understood.
- React suits a highly interactive 500-row table.
- One server fits the $20–30/month budget.

**Given up:** Django's built-in sign-in, admin and ORM (more "magic" than the learning goal allows), and hosted backends like Supabase or Firebase (they hide the backend and tie the future app to a vendor).

## 2. Database access: raw SQL with psycopg 3

**Chosen:** raw SQL through psycopg 3 (not psycopg2, and not SQLAlchemy).

**Rules:**
- All SQL lives in a repository layer, never in routes.
- Values always go through placeholders, never formatted into the SQL string.
- Dynamic filters and sorting are built with `psycopg.sql`.
- Rows come back as typed objects through row factories.

**Why:** the app needs about 30 queries, and keeping them visible makes every one understandable and easy to debug. psycopg 3 removes the old pain points: boilerplate (row factories), unsafe dynamic SQL (`psycopg.sql`), and connection handling (built-in pool).

**Given up:** SQLAlchemy's query builder and auto-generated migrations. Because SQL is kept in one layer, switching later is still possible, one file at a time.

## 3. Migrations: our own small runner, plain SQL, forward-only

**Chosen:** numbered plain-SQL files (`001_*.sql`, `002_*.sql`, …) applied in order by a small runner of our own, which records each one in a `schema_migrations` table.

**Safety rules:**
- Each migration runs in its own transaction, so a failure leaves no half-applied change.
- A checksum of each applied file is stored, and the app refuses to start if an applied file was edited.
- A Postgres advisory lock lets only one process run migrations at a time.
- Migrations are forward-only. A mistake is undone with a new migration, and disasters are covered by tested backups.
- Tests build their database with the same runner.

**Why:** migrations stay pure SQL (matching decision 2), the runner adds no dependencies, and it's small enough to understand and test completely.

**Given up:** Alembic (it needs SQLAlchemy, and without table classes its auto-generation is lost) and third-party SQL tools (one more thing to learn and trust). There is also no downgrade command.

## 4. Sign-in: server-side sessions in a cookie

**Chosen:** one approach only. Signing in creates a row in a `sessions` table, and the browser holds the session ID in a cookie.

**Rules:**
- Passwords are hashed with Argon2id.
- The session ID is 32 random bytes, and only its SHA-256 hash is stored.
- The cookie is `HttpOnly`, `Secure` and `SameSite=Lax`. It lasts 30 days with "keep me signed in", otherwise until the browser closes.
- Every request that changes data (POST, PATCH, DELETE) has its `Origin` header checked, which protects against CSRF.
- Every query is filtered by the signed-in user's ID, and tests prove that one user can't reach another's data.
- Rate limits on failed sign-ins are stored in Postgres.
- Email verification and password reset use single-use, expiring, hashed tokens.
- The sign-in code is written by us, not taken from a library.

**Why:**
- Sign-out and "end all sessions" work instantly, because deleting the row ends the session.
- Scripts in the page can't read the cookie.
- It's one simple mechanism instead of the old app's two.
- The frontend and API share one domain, so there's no CORS setup.

**Given up:** stateless JWTs (they can't be revoked without rebuilding sessions anyway) and hosted sign-in services (they hide the most important code and tie the app to a vendor). Each request costs one database lookup.

**Later:** tokens for native apps or the future app, and Google sign-in, can be added as extra ways to *start* a session. The sessions table stays the single source of truth.

## 5. Email pipeline: a Postgres outbox, a worker, and Amazon SES

**Chosen:** reminders and emails are rows in Postgres. A separate worker process checks every few seconds: it turns due reminders into emails, sends pending emails through Amazon SES, and retries failures.

**Rules:**
- Every email goes through the outbox: reminders, verification and password resets.
- A unique constraint allows one email per reminder, so a reminder can't be sent twice.
- Default reminders: 48 hours before and the morning of each dated event. Times are stored with time zones, and each user has a time zone.
- Retries back off (1 min, 5 min, 30 min, 2 h). After the last one, the email is marked `failed` and shown to the user in the app, so no reminder fails silently.
- Development and tests use a console sender that only logs. SES is used in production only.
- Handling bounces and complaints through SES notifications is added later.

**Why:**
- A crash or restart loses nothing, because pending work is in the database.
- It adds no new infrastructure beyond one small container.
- SES costs about $0 at this volume, and the app is already on AWS.

**Given up:** Celery or RQ with Redis (an extra service for a few emails a day), an in-process scheduler (loses jobs on restart and duplicates them across processes), AWS Lambda (logic split across services, harder to run locally), and Resend or Postmark (another vendor, and Postmark costs about $15/month). The worker is our own code to write and test, and SES needs a one-time DNS and sandbox setup.

## 6. Frontend language: TypeScript, kept simple

**Chosen:** TypeScript with `strict` mode on.

**Rules:**
- API types are generated from the backend's OpenAPI description with `openapi-typescript`, never written by hand.
- Only plain types are used: object shapes, unions and component props, with no advanced generics or type tricks.
- `npm run typecheck` runs in CI.

**Why:**
- Mistakes like typos, `null` values and renamed fields are caught while typing instead of when the page breaks.
- The frontend can't quietly drift out of sync with the API.
- The types document what each value looks like.
- It's the expected standard for React work.

**Given up:** the simplicity of plain JavaScript, and JSDoc type comments (clumsier and less common). There's a learning curve, and Jordan plans a short intro course.

## 7. Repo layout and tooling

**Chosen:**
- **Monorepo:** `backend/`, `frontend/`, `deploy/` and `docs/` in one repository.
- **Backend organized by feature:** `auth/`, `searches/`, `applications/`, `email/`, each with its own `routes.py`, `repository.py` and `schemas.py`. A `service.py` is added only where there's logic beyond SQL.
- **Python:** `uv` (Python version, virtual environment, lockfile), Ruff (lint and format), mypy (type check), and pytest against a real Postgres in Docker.
- **Frontend:** Vite + React + TypeScript, ESLint + Prettier, and Vitest + Testing Library for key logic.
- **CI on every push and PR:** lint, typecheck and tests for both sides, plus a check that the generated API types are up to date.
- **Git:** every change, not just big ones, goes through a small, short-lived branch and a PR that Jordan reviews before merging. Merged branches are deleted. Branch prefixes: `feat/` (new feature), `fix/` (bug fix), `docs/` (documentation), `chore/` (tooling and setup).
- **Python environment:** uv creates and manages `backend/.venv` (git-ignored). `uv.lock` is committed, so every machine and CI install the same versions.

**Why:**
- Feature folders keep everything about one feature in one place, which matches building in vertical slices and lets the future app reuse whole folders.
- The uv lockfile makes every machine and CI use exactly the same versions.
- ESLint + Prettier is the standard, with React-specific rules (such as the hooks rules).

**Given up:** layer folders (the old app's layout, where one feature is spread over three folders), pip with `requirements.txt` (no lock on indirect dependencies), and Biome or oxlint (fewer React rules, less common).

## 8. The old app: no data transfer for now (deferred)

**Chosen:** the new app is built from scratch and starts with its own empty database. The old app on apptracker.fyi keeps running untouched during the rebuild. When the new app is ready, apptracker.fyi moves to it. Moving the old app's users and data is deferred: if it's ever needed, it gets its own decision then.

**Why:** a transfer adds code that only matters once: a conversion script from the old tables, bcrypt checks for the old password hashes, and a rehearsed cutover. Leaving it out keeps the rebuild focused on the new app.

**Given up (for now):** carrying over the old app's users and data. The earlier plan can be picked up again: rehearse a conversion script on a restored backup, accept each old bcrypt hash once and re-hash it with Argon2id at sign-in, then one planned cutover.

## 9. Account security rules

**Chosen:**
- **Passwords:** 12 to 128 characters, with no composition rules (no "one uppercase, one digit, one symbol"). The most common passwords are rejected. Any characters are allowed, including spaces, so passphrases work. The rules apply when a password is set, never at sign-in.
- **No account enumeration:** responses never reveal whether an email has an account. Sign-in always says "Email or password is incorrect", and checks a dummy hash when the email is unknown, so timing doesn't reveal it either. Sign-up with an existing email gives the same response as success, and emails that address instead ("someone tried to create an account with your email").
- **One error format:** every API error is `{"error": {"code": "...", "message": "..."}}`. Unexpected errors return a generic 500 and never expose internal details. A database that can't be reached returns 503.

**Why:** these follow current NIST guidance (length beats composition rules, which push people toward `Password1!`) and standard practice against account enumeration. One error format lets the frontend handle every error the same way.

**Given up:** character-type rules (weaker in practice), and friendlier messages like "no account with this email" (they reveal who has an account).

## 10. Sign-up confirms the email before the account can be used

**Chosen:** sign-up always answers "Check your inbox to confirm your email", whatever the address. The link in that email confirms the address and signs the user in. Sign-in refuses accounts that aren't confirmed yet.
- **New email:** create the user (unconfirmed) and send the confirmation link.
- **Existing unconfirmed email:** replace its password with the new one and send a fresh link. Whoever controls the inbox wins.
- **Existing confirmed email:** change nothing, and send that inbox "someone tried to create an account with your email".

**Why:** decision 9 promises that sign-up doesn't reveal who has an account, and an instant sign-in can't keep that promise (a new email lands in the app, an existing one can't). Confirming first also blocks *pre-account hijacking* (someone signing up with your address before you do), and it means reminder emails only ever go to inboxes their owners control.

**Given up:** an instant sign-in at sign-up. There's one extra step, once per account. Sign-up is limited to 20 per hour per network.

## 11. Every feature folder has the same five files

**Chosen:** each feature folder uses the same files for the same jobs: `routes.py` (HTTP), `schemas.py` (request and response models), `service.py` (rules), `repository.py` (SQL) and `models.py` (row dataclasses). A feature only has the files it needs. Calls go one way (routes → service → repository). Features use each other only through `service.py`. Extra helper modules are allowed for one well-defined job. The details and rules are in `lld.md` §1.

**Why:** a fixed shape makes every feature readable the same way, which serves the main goal of understanding every file. It also keeps HTTP, rules and SQL apart, so services can be reused by the worker and tested without HTTP.

**Given up:** some freedom in how each feature is organized. `auth/` was restructured into this layout with its behavior unchanged (the same 116 tests pass).

## 12. Hosting for now: Render's free plan (AWS later)

**Chosen:** until the app has users, it runs on Render (`render.yaml`, runbook in `deploy/render/`):
- The frontend is a free static site. It passes `/api/*` to the API, so the browser sees one site.
- The API is a free web service. It also runs the worker in a thread (`APPTRACKER_WORKER_IN_API`), because Render has no free background worker. If that thread stops, `/api/health` answers 503 and Render restarts the service.
- The database is Render Postgres 18, free for its first month, then the paid plan.
- Email goes through Resend's free tier (`APPTRACKER_EMAIL_SENDER=resend`), called with the standard library: no new dependency.

**Why:** with no users yet, the AWS plan (decision 1, about $20–40 a month) pays for capacity nobody uses, and credits are better kept for later projects. The code doesn't change between hosts: only settings do.

**Given up, for now:**
- The free API sleeps after about 15 idle minutes, so it calls its own `/api/health` through its public address every 10 minutes (`APPTRACKER_KEEP_AWAKE_URL`). It can't wake itself if it ever does sleep: the next visit then waits up to a minute, and due reminders go out when it wakes. One service awake all month uses about 744 of the 750 free hours, so there's no room for a second free web service.
- The free database has no backups. The paid plan adds them.

`deploy/aws/` and the SES sender stay in the repo, ready for when the app has users: decision 1 still describes the target.

## 13. Reading job postings: an agent, then RAG over the descriptions

**Chosen:** a posting link is read in the background and becomes validated, normalized data. An agent does the reading when the page's own job data isn't enough, and the saved descriptions later feed a read-only chatbot. Each part has one job:

| Part | Job |
| --- | --- |
| **FastAPI** | Receives the URL, starts the import and reports its status |
| **Agent** | Decides how to retrieve the posting, and interprets the content |
| **Browser and search tools** | Retrieve job information that is publicly accessible |
| **Pydantic** | Validates the JSON the agent returns |
| **PostgreSQL** | Stores the normalized posting |
| **RAG** | Indexes job descriptions for semantic search |

**Rules:**
- **The agent never touches the database.** It returns JSON, and our code validates and stores it.
- **`null` means "the page didn't say"**, never a guess. The list of missing fields is worked out by our code, so it can't contradict the data.
- **Pydantic checks the shape, not the truth.** Values are also checked against the source text, and the user reviews everything before saving.
- **The cheapest source comes first:** the page's `JobPosting` data, then the agent with our own fetcher, then search or a browser. The agent has limits on steps, time and cost.
- **Nothing is bypassed:** no logins, CAPTCHAs or blocks. Those imports end in "paste the description".
- **Search only finds the same job elsewhere.** Its result must match the company, role and location. The app still doesn't look for jobs (purpose §5).
- **Page content is untrusted:** a posting may contain instructions aimed at the agent. It has no tool that changes data.
- **The chatbot is read-only.** It can't add, change or delete rows. Counts, stages and dates are answered with SQL, and questions about a posting's content with RAG, always limited to the signed-in user.

**Built in phases:**
1. **Foundation, no AI:** the `postings` table, background imports, the validated schema, and a warning when the description is missing or only a summary.
2. The agent, with our fetcher as its only tool.
3. A test on 10–15 real links, which decides when search and the browser are added.
4. RAG: embeddings and semantic search.
5. The read-only chatbot.

**Why:**
- Job sites don't share one format. A posting on jobs.apple.com has no `JobPosting` data: autofill found the role and a 115-character teaser, while the full text (about 3,500 characters) sat in a script made for Apple's own page. A hand-written reader per site would break each time a site changes.
- The RAG can only find what was saved, so complete descriptions come first.
- An agent can take longer than a request should, so imports run in the background.

**How imports run (phase 1):** in a small thread pool inside the API, not in the email worker, which checks for work only every 5 seconds: too slow for "under 10 seconds" (core job 1). Reading a page never holds a database connection. If the API restarts during an import, it's reported as failed after 5 minutes and the user tries again.

**Given up:** the simplicity of autofill without AI, and a fully free feature (AI calls cost money, so they get limits per user and in total). The browser needs more memory than a small server offers, so it's a hosted one, and embeddings probably need another provider, settled in phase 4. This replaces the plan in `hld.md` of a separate agent service that talks only to the API.

**How the agent works (phase 2):**
- **It answers with line numbers.** Our code turns the page into numbered lines (the visible text, then the texts inside its scripts' data), and copies the lines the agent chose. The description is the posting's own words, never a rewrite, and long ones stay cheap.
- **Its short values are checked:** a company, role or location that isn't written on the pages becomes `null`.
- **One tool, `fetch_page`,** with the same protections as any other import. It opens only the pasted link and links found on pages already read, so instructions hidden in a posting can't make it send data to an address of their choice.
- **It runs only when needed:** no company, no role, or no full description in the page's own data.
- **Limits:** 3 pages, 5 answers and about a minute per run; 30 runs a day per user (10 for the demo account, whose password is public) and 1,000 per 30 days for everyone. Past a limit, or if Claude fails, the import falls back to the page's own data.
- **The model is Claude Haiku 5.5**, the cheapest, made for extraction. `APPTRACKER_AGENT_MODEL` changes it. Phase 3 checks if it's good enough.
- **The loop is our own code**, not the SDK's tool runner: that's where the limits and the token counts are.
- **An empty page isn't "not a job".** Many sites draw the posting with a script, and our fetcher gets only their name and slogan. The agent reports it as unreadable, and the user is asked to paste the description. The slogan is never filled in as the role.
- **Without an API key it's off**, and autofill works as in phase 1.

**The browser (phase 3):** Cloudflare Browser Run. We send it the link, and get the page's HTML once its scripts have run.
- **Why:** app.sovrano.ai sends an empty page and draws the job with a script. Opened in a browser, the same agent read it completely.
- **Why hosted:** Chromium needs more memory than Render's free plan has, and it would run strangers' code next to our database. Cloudflare already runs our DNS, the free plan gives 10 minutes of browser time a day, and it's one HTTP request, so there's no package to install.
- **When:** only if we could fetch the page and the agent found it empty. A page that refused us is never retried this way. The browser says it's a bot, and a refusal is final.
- **What it costs:** another provider sees those links, and the free plan takes one request every 10 seconds. Past a limit, the user is asked to paste the description.

## 14. Key points instead of the whole job description

**Chosen:** an opened application shows short lists (requirements, nice to have, what you would do). The full description stays hidden until the user clicks "Show full description".

- **Claude quotes, our code checks.** Each point must be a passage of the description, word for word, or it's dropped. A requirement can't be invented or reworded.
- **Found when an application is first opened,** not when it's saved. Older applications get them too, and nothing is spent on those nobody opens. They're kept until the description changes.
- **In background threads of the API,** like imports (decision 13): no request or database connection waits for Claude.
- **Limits:** 100 a day per user, 20 for the demo account, 3,000 per 30 days for everyone. A description costs about $0.0005 with Claude Haiku 5.5.
- **Never in the way:** without a key, past a limit or after a failure, the panel says there are no key points, and the full description is still one click away.

**Why quotes and not a summary:** a summary reads better, but the user could prepare for an interview on something the posting never said, and we couldn't check it.

**Given up:** points can be a little long, since they keep the posting's own words.

## 15. Searching job descriptions by meaning

The RAG of decision 13. This is its first half, the search. The chatbot (decision 17) uses it to find passages before answering.

**Chosen:** each description is split into passages of about 350 characters, stored in Postgres with a vector (pgvector) that stands for its meaning. The vectors come from **bge-m3 on Cloudflare Workers AI**.

- **Meaning first, exact words for names.** Meaning finds "télétravail" for "work from home". Exact words find "ISO14443", which meaning ranked 3rd. A passage gets extra weight only when it has *every* word of the search.
- **The worker indexes,** in small steps between emails. It picks up any application changed since it was last indexed, so older ones are indexed too, with no separate backfill.
- **Comparing every passage,** with no approximate index: one user has a few thousand passages at most, and this never misses one.
- **If Cloudflare fails,** the search uses exact words and says so. New passages wait and are tried again after 5 minutes.
- **Always limited to the signed-in user,** in the SQL itself. Personal notes aren't indexed.

**Measured, not guessed** (`uv run python -m evals.run_search`: 22 questions over 8 invented postings; the right posting must come first):

| Choice | What the measurement said |
|---|---|
| Passages of 350 characters | Found more often than 700, where one passage mixes several subjects |
| No company and role added to each passage | Adding them made all passages of a posting look alike, and results got worse |
| Exact words only when all are present | Merging both lists as equals dropped the right answer from first place in 7 of 18 questions |
| No minimum closeness | Wrong answers are sometimes as close as right ones, so the page says "closest", never "found" |

The result is 21 of 22 in first place; exact words alone get about half.

**Why bge-m3:** it's multilingual (the postings are in French and English), and the free 10,000 units a day cover about 9 million tokens, far more than needed. Voyage was the alternative. Anthropic has no embedding model.

**Given up:**
- This finds the *best* passages, never all of them. "How many jobs ask for Python?" needs SQL.
- Changing the model means embedding everything again.
- Descriptions and searches are sent to Cloudflare.

## 16. Deleting an application is immediate, after a confirmation

**Chosen:** a dialog asks first, then the row is deleted with everything about it: notes, events, reminders, history, key points, search passages and vectors.

**Why:** one simple rule, with nothing hidden left behind, and nothing outdated for the search or the chatbot to find. The database does it alone, in one transaction.

**Before:** the application was hidden for 30 days, with a 6-second Undo and no other way back.

**Given up:** a deletion confirmed by mistake can't be undone. Only a database backup could bring it back.

## 17. The read-only chatbot

Phase 5 of decision 13: the "Ask" page answers questions about the user's own applications.

**Chosen:** Claude picks a lookup and its filters. Our code runs it and gives back the result, and Claude looks again or answers. There are four lookups:

| Lookup | For | How |
|---|---|---|
| `find_applications` | How many, which ones, stages, dates, places, words in the descriptions | SQL over every application |
| `find_events` | Interviews, deadlines | SQL |
| `read_application` | One posting: its requirements, tasks, history | SQL |
| `search_descriptions` | Questions whose words can't be guessed | The search by meaning (decision 15) |

**Rules:**
- **Claude never writes SQL.** It fills in filters, which Pydantic checks. The queries are ours.
- **It can only read.** No lookup changes anything, and each runs in a read-only transaction, so Postgres refuses a write even if our code had a bug.
- **Only the signed-in user's data.** Every query filters by the user's id, which comes from the session and never from Claude. This rests on our queries: Postgres itself doesn't enforce it.
- **Personal notes are never read,** so never sent to Claude. Companies, roles, dates, events and descriptions are.
- **Descriptions are untrusted.** One may contain instructions for an AI. The worst it can do is make an answer wrong: there's nothing to change, send or open, and answers are shown as plain text, without links.
- **The applications under an answer** are only ones a lookup really returned.

**What the tests with real answers changed** (`uv run python -m evals.run_chat`: 21 questions with known answers, 20 or 21 right per run):
- **Our code counts,** both totals and days. Claude miscounted days and confused years.
- **A word match comes with the text around it.** "Work permit" in a posting can also mean that they don't help with one.
- **Earlier questions are given as background,** not as Claude's own messages. It saw its old answers without the lookups behind them, and "corrected" right ones.
- **At most 10 applications are listed,** with the total. Rows got lost when long lists were copied.

**How it runs:** in background threads, like the imports. The page asks, then reads the conversation until the answer is there. Usually 2 to 7 seconds.

**Limits:** 50 questions a day per user (20 for the demo account) and 3,000 per 30 days for everyone, at about $0.001 each. Questions are kept 30 days.

**Given up:**
- An answer can still be wrong. The page says so, and shows the applications to check.
- Answers appear all at once instead of word by word: simpler, and they're short.
- A new browser tab starts a new conversation, and there's no list of old ones.

# Data model

The database tables, approved one by one in step 3. Each entry covers what the table is for, which flows use it, its SQL, and the reasoning behind its columns. In step 4 these become the first migrations.

Conventions for every table:
- IDs are `bigint GENERATED ALWAYS AS IDENTITY`.
- Times are `timestamptz`.
- Text is `text`, with `CHECK` constraints for lengths and formats, so the database rejects bad data even if the code has a bug.

## Overview

```
ACCOUNTS                         TRACKER                               EMAIL
users ─┬─< sessions              users ─< searches ─< applications     users ─< email_outbox
       ├─< auth_tokens                                  │                         ▲
       └─< login_attempts                               ├─< stage_changes         │
                                                        ├─< notes                 │
                                                        └─< events ─< reminders ──┘
```

- `postings` (section 12) hangs off `users` only: it holds imports of posting links, before they become applications.
- Events are their own table, so one application can have an online assessment and several interviews, each with its own reminders.
- There's no `companies` table yet: the company is a text column on applications. It can be added later for logos.

## 1. users

**What it's for:** one row per account. Every other table points back to it, directly or through a search.

**Flows that use it:**
- Sign-up inserts a row.
- The onboarding survey sets `mode` and `onboarded_at`.
- Sign-in reads the row by email.
- Every request reads it through `sessions`.
- Email verification sets `email_verified_at`.
- Password reset updates `password_hash` and deletes all sessions.
- The profile page edits the name, phone and time zone.
- Changing email or password requires the current password.
- Account deletion sets `deletion_requested_at`.
- The email worker reads the address and time zone.

```sql
CREATE TABLE users (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email                 text        NOT NULL UNIQUE
                                      CHECK (email = lower(email) AND length(email) <= 254),
    password_hash         text        NOT NULL,
    display_name          text        CHECK (length(display_name) <= 100),
    phone                 text        CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),
    time_zone             text        NOT NULL DEFAULT 'America/Toronto',
    mode                  text        NOT NULL DEFAULT 'internship'
                                      CHECK (mode IN ('internship', 'full_time')),
    reminder_emails       boolean     NOT NULL DEFAULT true,
    onboarded_at          timestamptz,
    email_verified_at     timestamptz,
    deletion_requested_at timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX users_deletion_due ON users (deletion_requested_at)
    WHERE deletion_requested_at IS NOT NULL;
```

**Column notes:**
- **`email`:** lowercased by the app, and the `CHECK` makes the database refuse anything else, so one person can't end up with two accounts. 254 characters is the maximum length of an email address.
- **`password_hash`:** Argon2id. The hash string records its own settings, so stronger settings can be rolled out later. It becomes nullable when Google sign-in is added.
- **`phone`:** optional, stored in E.164 format (`+14165551234`). The frontend converts the input, and the `CHECK` enforces the shape (not whether the number exists).
- **`time_zone`:** an IANA name (`America/Toronto`), taken from the browser at sign-up. It's a name rather than an offset because offsets change with daylight saving time. It's used to send "morning of" reminders at the user's local morning.
- **`mode` + `onboarded_at`:** `mode` is the onboarding survey's answer. `onboarded_at` is `NULL` until the survey has been answered, so the frontend knows whether to show it.
- **`reminder_emails`:** the user's opt-out. When it's off, reminders show in the app only, and the worker marks them `skipped`.
- **`email_verified_at`:** `NULL` means not verified. Reminder emails go only to verified addresses, which protects SES sender reputation.
- **`deletion_requested_at`:** starts the 7-day grace period (below).

**Account deletion, with a 7-day grace period:**
1. **Request:** the user confirms with their password. `deletion_requested_at` is set, all their sessions are deleted, pending reminders are cancelled, and a notice email is sent with the final deletion date.
2. **During the grace period:** no reminders are sent. Signing in opens a "restore or sign out" screen, and restoring sets the column back to `NULL`. Signing up with the same email is refused.
3. **After 7 days:** hourly housekeeping deletes the row, and `ON DELETE CASCADE` removes everything the user owns.

**Left out on purpose:** layout preference (only one main view) and an admin flag (added when an admin screen exists).

## 2. sessions

**What it's for:** one row per signed-in browser (decision 4). The cookie holds a random token, and this table lists the tokens that are currently valid. Deleting a row signs that browser out immediately.

**Flows that use it:**
- Sign-in inserts a row.
- Every request reads the row by token hash, through the `current_user` dependency.
- Sign-out deletes this one row.
- "Sign out of all devices" deletes all of the user's rows.
- A password change deletes all rows except the current one. A password reset or a deletion request deletes all of them.
- Hourly housekeeping deletes expired rows.

```sql
CREATE TABLE sessions (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token_hash    bytea       NOT NULL UNIQUE CHECK (length(token_hash) = 32),
    persistent    boolean     NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    expires_at    timestamptz NOT NULL,
    user_agent    text        CHECK (length(user_agent) <= 500),
    ip            inet
);

CREATE INDEX sessions_user ON sessions (user_id);
CREATE INDEX sessions_expiry ON sessions (expires_at);
```

**Column notes:**
- **`user_id`:** a foreign key with `ON DELETE CASCADE`, so a session can't outlive its user. Every table a user owns follows this pattern.
- **`token_hash`:** SHA-256 of the 32 random bytes in the cookie, stored as raw bytes. A fast hash is safe here, because a random token can't be guessed (unlike a password). The `UNIQUE` index makes the per-request lookup fast.
- **`persistent`:** whether "Keep me signed in" was ticked. If it was, the cookie lasts 30 days and the session lasts **30 days from the last activity**. If not, the cookie is deleted when the browser closes and the session lasts **12 hours from the last activity**. Expiry is always checked on the server.
- **`last_seen_at`, `expires_at`:** sliding expiry, where each use extends the session. They're updated at most once per hour per session, so requests don't each cause a database write.
- **`user_agent`, `ip`:** recorded at sign-in for a "Signed-in devices" list on the profile page. They're deleted along with the session.

## 3. auth_tokens

**What it's for:** single-use links sent by email. Each token has a purpose, expires quickly, and can be used only once.

| Purpose | Sent when | Valid for |
|---|---|---|
| `verify_email` | Sign-up, or "resend verification" | 48 hours |
| `reset_password` | "Forgot password?" | 1 hour |
| `change_email` | Changing email in the profile. The link goes to the **new** address, and a notice goes to the old one | 24 hours |

**Flows that use it:**
- Sign-up and "resend" insert a `verify_email` token. The verification page consumes it and sets `users.email_verified_at`.
- "Forgot password" inserts a `reset_password` token (only if the account exists, though the response is the same either way). The reset page consumes it, updates `users.password_hash`, and deletes all sessions.
- Changing email inserts a `change_email` token holding the new address. Confirming it updates `users.email`.
- Housekeeping deletes rows that expired more than 7 days ago.

```sql
CREATE TABLE auth_tokens (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    purpose     text        NOT NULL
                            CHECK (purpose IN ('verify_email', 'reset_password', 'change_email')),
    token_hash  bytea       NOT NULL UNIQUE CHECK (length(token_hash) = 32),
    new_email   text        CHECK (new_email = lower(new_email) AND length(new_email) <= 254),
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL,
    used_at     timestamptz,
    CHECK ((purpose = 'change_email') = (new_email IS NOT NULL))
);

CREATE INDEX auth_tokens_user_purpose ON auth_tokens (user_id, purpose, created_at);
CREATE INDEX auth_tokens_expiry ON auth_tokens (expires_at);
```

**Rules:**
- **Used once, atomically.** A single `UPDATE … SET used_at = now() WHERE token_hash = … AND purpose = … AND used_at IS NULL AND expires_at > now() RETURNING user_id` checks the token and marks it used in one step, so two simultaneous clicks can't both succeed.
- **Only the newest link works.** Issuing a token deletes the user's unused tokens with the same purpose.
- **Links open a page, and the page sends a POST.** Email scanners open links automatically, so a GET must never consume a token.
- **Rate limits reuse this table.** For example, at most 2 reset emails per hour per address is a count of the user's recent `reset_password` rows. For an unknown email, nothing is created, but the response is the same.
- **The token is stored only as a hash.** The raw token exists only in the emailed link. The outbox design must remove it from stored email bodies once the email has been sent.

## 4. rate_limit_events

**What it's for:** one general table for every rate limit. Each row is one event (a failed sign-in, a sign-up), and a limit is a count of recent events for a key.

| Kind | Limit | Key |
|---|---|---|
| `login_failure` | 3 per 15 min | email + network |
| `login_failure` | 10 per hour | email, from any network |
| `signup` | 20 per hour | network (generous, because many students on a university network share one IP) |

**Flows that use it:**
- Sign-in counts `login_failure` rows before checking the password, and answers `429` with `Retry-After` when over the limit. A failure inserts a row, and a success deletes that email's rows.
- Sign-up counts `signup` rows before creating the user, and a success inserts a row.
- Housekeeping deletes rows older than 24 hours.

```sql
CREATE TABLE rate_limit_events (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind        text        NOT NULL CHECK (kind IN ('login_failure', 'signup')),
    email       text        CHECK (email = lower(email) AND length(email) <= 254),
    ip          inet        NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX rate_limit_by_email ON rate_limit_events (kind, email, created_at)
    WHERE email IS NOT NULL;
CREATE INDEX rate_limit_by_ip    ON rate_limit_events (kind, ip, created_at);
```

**Notes:**
- **No `user_id` foreign key.** Failures happen for emails with no account, and sign-ups are counted before the user exists. Rows expire within 24 hours anyway.
- **The real IP comes through Caddy.** Caddy overwrites `X-Forwarded-For` with the real address, and Uvicorn trusts that header only from Caddy (`--proxy-headers --forwarded-allow-ips`). Otherwise every user would share Caddy's IP, or attackers could fake one.
- **IPv6 is limited per `/64` block** (`set_masklen(ip, 64)`), because one IPv6 user typically controls a whole block.
- **Adding a limit later** (such as autofill, which costs Claude credit) means adding a `kind` value, plus a `user_id` column for limits per user.

## 5. searches

**What it's for:** one job hunt. For an internship student, a search is **a term**, like "Summer 2027", which is archived when the term ends. For a full-time seeker (later), it's **one ongoing hunt** with no term. Every application belongs to exactly one search.

**Flows that use it:**
- Onboarding creates the first search ("Which term are you applying for?").
- The sidebar lists the user's searches, newest term first, with archived ones hidden by default.
- Opening the app shows the search viewed last, or the nearest upcoming one that isn't archived.
- Users can create, rename and archive searches.
- Deleting a search is allowed only when it has no applications.
- Every application request checks that its search belongs to the user.

```sql
CREATE TABLE searches (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    kind         text        NOT NULL CHECK (kind IN ('internship', 'full_time')),
    name         text        NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    term_season  text        CHECK (term_season IN ('winter', 'summer', 'fall')),
    term_year    smallint    CHECK (term_year BETWEEN 2016 AND 2100),
    archived_at  timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, user_id),
    CHECK ((kind = 'internship') = (term_season IS NOT NULL AND term_year IS NOT NULL)),
    CHECK ((term_season IS NULL) = (term_year IS NULL))
);

CREATE UNIQUE INDEX searches_one_per_term ON searches (user_id, term_year, term_season)
    WHERE kind = 'internship';
CREATE INDEX searches_user ON searches (user_id);
```

**Column notes:**
- **`kind` vs `users.mode`:** `users.mode` is a preference (what onboarding shows, and the default for new searches). `kind` is a fact about one search. A graduate can have an archived internship search and a new full-time one.
- **`name`:** pre-filled from the term ("Summer 2027") and editable. It's stored because full-time searches have no term to build a name from.
- **`term_season` + `term_year`:** the term is stored as data, so terms sort correctly, the app can work out the "next term", and a user can't have two searches for the same term. The seasons are the Canadian co-op terms: winter (Jan–Apr), summer (May–Aug), fall (Sep–Dec).
- **`archived_at`:** hides a finished term but keeps its data.
- **`UNIQUE (id, user_id)`:** lets `applications` use a composite foreign key that guarantees an application's user is the same as its search's user.

**Deletion rule:** a search with applications can only be archived. The `applications → searches` foreign key uses `NO ACTION` (checked at the end of the statement), not `RESTRICT` (checked immediately). That way deleting a search that has applications is refused, but deleting an account still cascades through everything.

## 6. applications

**What it's for:** one row per job applied to (or saved to apply to). Core jobs 1–3 happen here: fast capture, seeing where everything stands, and moving an application forward.

**Flows that use it:**
- Paste a link, then save: a duplicate check, then an insert.
- The main list: one filtered, sorted page.
- The pipeline cards: a `count(*) … GROUP BY stage`.
- The detail view reads one row, including the job description.
- Edits update the row.
- A stage move (single or bulk) updates `stage` **and** inserts into `stage_changes` in one transaction.
- Delete removes the row for good, after a confirmation, with its notes, events, reminders, history, key points and search passages (cascade).
- `deleted_at` is no longer set. It marks rows put in the trash by an earlier version, which housekeeping removes after 30 days. Then the column can be dropped.

**Stages:**
```
saved → applied → online_assessment → interviewing → offer → accepted
                                                  ↘ rejected
                                                  ↘ withdrawn
```

```sql
CREATE TABLE applications (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    search_id        bigint      NOT NULL,
    company          text        NOT NULL CHECK (length(btrim(company)) BETWEEN 1 AND 120),
    role             text        NOT NULL CHECK (length(btrim(role)) BETWEEN 1 AND 200),
    location         text        CHECK (length(location) <= 120),
    work_mode        text        CHECK (work_mode IN ('remote', 'hybrid', 'onsite')),
    posting_url      text        CHECK (posting_url ~ '^https?://' AND length(posting_url) <= 2048),
    job_description  text        CHECK (length(job_description) <= 50000),
    stage            stage       NOT NULL DEFAULT 'applied',   -- domain, defined in stage_changes
    stage_changed_at timestamptz NOT NULL DEFAULT now(),
    applied_on       date,
    company_key      text GENERATED ALWAYS AS (lower(btrim(company))) STORED,
    role_key         text GENERATED ALWAYS AS (lower(btrim(role))) STORED,
    deleted_at       timestamptz,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (search_id, user_id) REFERENCES searches (id, user_id)   -- NO ACTION
);

CREATE INDEX applications_list   ON applications (search_id, stage, applied_on DESC)
    WHERE deleted_at IS NULL;
CREATE INDEX applications_dupes  ON applications (search_id, company_key, role_key)
    WHERE deleted_at IS NULL;
CREATE INDEX applications_purge  ON applications (deleted_at) WHERE deleted_at IS NOT NULL;
```

**Column notes:**
- **`user_id` + composite FK:** `user_id` is stored for direct `WHERE user_id = …` ownership filters. The composite foreign key to `searches (id, user_id)` guarantees it always matches the search's owner.
- **`stage`:** uses the `stage` domain (see `stage_changes`), so the list of stages is defined once. It's easier to change than an `ENUM`, and needs no join, unlike a lookup table. `stage_changed_at` copies the latest history entry, for the "needs attention" view.
- **`work_mode`:** optional, since many postings don't say. Autofill tries to fill it in.
- **`applied_on`:** a `date` (a calendar day, with no time-zone shift). It stays `NULL` while the stage is `saved`.
- **`company_key`, `role_key`:** generated, normalized columns for the duplicate check. A duplicate **warns** ("Save anyway?") and never blocks, because applying twice can be legitimate.
- **`job_description`:** kept on the row. List queries never select it, and Postgres stores large text out of line (TOAST), so lists stay fast.
- **`deleted_at`:** no longer set, see above.

**No-response flag:** an application with `stage = 'applied'` and `stage_changed_at` older than 30 days is flagged "no response" in the needs-attention view. There's no "ghosted" stage, so users don't have to mark it themselves.
- **Internship searches:** the in-app flag only.
- **Full-time searches** (later): the flag also sends a follow-up email through the outbox and SES, once per stalled application.

## 7. stage_changes

**What it's for:** the dated history of every stage move (core job 3), and later the data behind the dashboard analytics.

**Flows that use it:**
- A new application inserts the first row (`NULL → applied` or `→ saved`).
- Every stage move (single or bulk) inserts a row, in the same transaction as the `applications` update.
- The Undo toast, right after a move, deletes that row and restores the previous stage.
- The detail-view timeline reads the rows, oldest first.
- Fixing a date updates `happened_on`.
- A permanent deletion of the application cascades to these rows.

```sql
CREATE DOMAIN stage AS text
    CHECK (VALUE IN ('saved', 'applied', 'online_assessment', 'interviewing',
                     'offer', 'accepted', 'rejected', 'withdrawn'));

CREATE TABLE stage_changes (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  bigint      NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    from_stage      stage,
    to_stage        stage       NOT NULL,
    happened_on     date        NOT NULL,
    recorded_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (from_stage IS DISTINCT FROM to_stage)
);

CREATE INDEX stage_changes_app ON stage_changes (application_id, happened_on, recorded_at);
```

The `stage` domain must be created before `applications`, which uses it. The migration order in step 4 will reflect that.

**Column notes:**
- **`stage` domain:** the eight stages are defined once and used by `applications.stage`, `from_stage` and `to_stage`.
- **`happened_on`:** when it really happened. It defaults to today in the user's time zone and is editable, so late logging doesn't skew the analytics.
- **`recorded_at`:** when it was logged. It's never edited, which keeps an honest audit trail.
- **No `user_id`:** history is always reached through its application, whose ownership has already been checked.
- **`IS DISTINCT FROM`:** blocks no-op moves, and handles the `NULL` on the first row correctly, which `<>` doesn't.

**Undo rule:** only the Undo toast, right after a move, deletes a history row. Later corrections are recorded as new moves.

## 8. notes

**What it's for:** free-text notes on an application (recruiter names, interview questions, follow-up plans).

**Flows that use it:**
- The detail view lists notes, newest first.
- Users can add and edit notes.
- Delete asks for confirmation, then removes the note permanently.
- The main search box also matches note text.
- A permanent deletion of the application cascades to its notes.

```sql
CREATE TABLE notes (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  bigint      NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    body            text        NOT NULL CHECK (length(btrim(body)) BETWEEN 1 AND 10000),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX notes_app ON notes (application_id, created_at DESC);
```

**Notes:**
- **Plain text.** Line breaks are kept and links are clickable. React escapes the text, so it's safe from XSS by default. Markdown can be added later without a migration.
- **"Edited" label:** shown when `updated_at > created_at`.
- **Ownership through the parent.** Routes that receive only a note ID check ownership with a join to `applications … AND a.user_id = …` inside the same statement. A note that isn't yours returns `404`, never `403`, so the app doesn't reveal that it exists. This rule applies to every resource.
- **Search:** the application list matches notes with `EXISTS (SELECT 1 FROM notes n WHERE n.application_id = a.id AND n.body ILIKE …)`. That's fast enough at about 500 applications per search, and a trigram index can be added if it isn't.

## 9. events

**What it's for:** dated things on an application: online assessments, interviews, offer deadlines, application deadlines. Reminders are created from them (core job 4). One application can have many events.

**Flows that use it:**
- Moving a card to Online assessment or Interviewing *suggests* adding a date. The stage never changes automatically when an event is added.
- Adding an event inserts it and creates its reminders.
- The "Upcoming" panel lists the next 7 days across the search.
- Rescheduling updates the event and replaces its *pending* reminders in the same transaction. Reminders that were already sent are kept.
- "Done" and "cancelled" are statuses, so the record stays in the timeline. Cancelling also cancels pending reminders.
- Deleting an event cascades to its reminders.

```sql
CREATE TABLE events (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  bigint      NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    kind            text        NOT NULL
                                CHECK (kind IN ('online_assessment', 'interview', 'offer_deadline',
                                                'application_deadline', 'other')),
    title           text        CHECK (length(title) <= 120),
    starts_at       timestamptz,
    due_on          date,
    link            text        CHECK (link ~ '^https?://' AND length(link) <= 2048),
    status          text        NOT NULL DEFAULT 'scheduled'
                                CHECK (status IN ('scheduled', 'done', 'cancelled')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((starts_at IS NULL) <> (due_on IS NULL))
);

CREATE INDEX events_app ON events (application_id);
```

**Column notes:**
- **Timed vs all-day.** An event has exactly one of `starts_at` (an exact moment, e.g. an interview) or `due_on` (a calendar day, e.g. "OA due Thursday"). Timed events are reminded 48 h before and at 8:00 am local on the day. All-day events are reminded at 8:00 am two days before and at 8:00 am on the day.
- **`kind`:** sets the label and icon. `application_deadline` is for `saved` postings ("apply by Dec 15").
- **`link`:** the OA or meeting link, included in the reminder email.
- **No `user_id`:** ownership is checked through the application. The worker scans `reminders`, not `events`, so there's no time index here.

**Later:** "Add to calendar" (an `.ics` download) for timed events. It needs no new columns.

## 10. reminders

**What it's for:** the plan of which reminder emails to send, and when. This is decision 5, steps ① and ②.

**The pipeline:**
```
① PLAN (API)             ② QUEUE (worker, ~5 s)          ③ SEND (worker, ~5 s)
events ──creates──▶ reminders ──when due──▶ email_outbox ──▶ SES ──▶ inbox
```
Each step saves its result before the next step starts, so a crash anywhere loses nothing.

**① Plan:** saving an event computes its reminders in the user's time zone and inserts them in the same transaction. Reminders whose time has already passed are skipped. If none can be created, the UI says "too soon for a reminder".

**② Queue:** the worker claims due reminders with `SELECT … WHERE status = 'pending' AND send_at <= now() … LIMIT 50 FOR UPDATE SKIP LOCKED`, so each one is claimed by exactly one worker. Then it checks whether the reminder is still worth sending:
- the event is still scheduled,
- the application isn't deleted,
- the user's email is verified, `reminder_emails` is on, and no deletion is pending,
- the event hasn't already started.

A reminder that passes is turned into an outbox email and marked `queued`, both in one transaction.

**Lifecycle:**
- `pending` → `queued` once its email exists.
- `pending` → `cancelled` if the event is cancelled or rescheduled, or the application deleted.
- `pending` → `missed` if it was too late when reached. Missed reminders are **shown in the app**.
- `pending` → `skipped` if a check failed: unverified email, reminder emails off, or deletion pending.

```sql
CREATE TABLE reminders (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  bigint      NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    event_id        bigint      REFERENCES events (id) ON DELETE CASCADE,
    kind            text        NOT NULL CHECK (kind IN ('before_48h', 'morning_of', 'follow_up')),
    send_at         timestamptz NOT NULL,
    status          text        NOT NULL DEFAULT 'pending'
                                CHECK (status IN ('pending', 'queued', 'cancelled',
                                                  'missed', 'skipped')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((kind = 'follow_up') = (event_id IS NULL)),
    UNIQUE (event_id, kind)
);

CREATE INDEX reminders_due ON reminders (send_at) WHERE status = 'pending';
CREATE INDEX reminders_app ON reminders (application_id);
```

**Column notes:**
- **`event_id`:** `NULL` only for `follow_up`, the full-time "no response in 30 days" nudge, which belongs to an application rather than an event. The uniqueness rule for follow-ups is designed with the full-time version.
- **`UNIQUE (event_id, kind)`:** at most one reminder of each kind per event, even if planning runs twice.
- **`send_at`:** computed once, so the worker does no time-zone math. Changing the user's time zone recomputes their pending reminders. Rescheduling an event replaces its pending reminders.
- **`reminders_due`:** a partial index over `pending` rows only, for the worker's 5-second query.

**Delivery guarantee: at least once.** A crash between the SES call and recording "sent" can cause a rare duplicate, but never a silent miss.

## 11. email_outbox

**What it's for:** every email the app sends, as a row (decision 5, step ③). The API never calls SES itself: it only inserts rows, and the worker is the only code that sends.

**Who inserts:**
- **The API:** verification, sign-up attempts on an existing account (`signup_attempt`, added by migration 012), password reset, email-change link and notice, deletion notice.
- **The worker:** reminders (from step ②), and full-time follow-ups later.

**③ Send:** one transaction per email. The worker claims a due `pending` row with `FOR UPDATE SKIP LOCKED`, renders its template, calls SES, then marks it `sent` (storing the SES message ID and clearing `params`), all before committing. A crash rolls back the transaction, so the row is `pending` again and gets retried. That means at least once, and never a silent loss. The lock is held during the SES call, which is acceptable at this volume.

**Retries:**
- **Temporary errors** (timeout, throttling): retried after 1 min, 5 min, 30 min and 2 h, then `failed` after the 5th attempt.
- **Permanent errors** (invalid address, rejected message): `failed` immediately.
- A failed email is always visible: to the user (the verification banner, or the reminder on its event) and to the operator (worker logs, and a "failed in the last 24 h" health check).

```sql
CREATE TABLE email_outbox (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id             bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    reminder_id         bigint      UNIQUE REFERENCES reminders (id) ON DELETE CASCADE,
    template            text        NOT NULL
                                    CHECK (template IN ('verify_email', 'reset_password',
                                        'change_email', 'email_change_notice',
                                        'deletion_notice', 'reminder', 'follow_up')),
    to_address          text        NOT NULL CHECK (length(to_address) <= 254),
    subject             text        NOT NULL CHECK (length(subject) <= 200),
    params              jsonb,
    status              text        NOT NULL DEFAULT 'pending'
                                    CHECK (status IN ('pending', 'sent', 'failed', 'cancelled')),
    attempts            smallint    NOT NULL DEFAULT 0,
    next_attempt_at     timestamptz NOT NULL DEFAULT now(),
    last_error          text        CHECK (length(last_error) <= 1000),
    provider_message_id text,
    sent_at             timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    CHECK ((template = 'reminder') = (reminder_id IS NOT NULL))
);

CREATE INDEX email_outbox_due  ON email_outbox (next_attempt_at) WHERE status = 'pending';
CREATE INDEX email_outbox_user ON email_outbox (user_id, created_at DESC);
```

**Column notes:**
- **`reminder_id UNIQUE`:** one email per reminder, enforced by the database.
- **`to_address`:** where the email actually went. It can differ from `users.email`, for example the new address in a `change_email` link.
- **`template` + `params`:** rendered at send time from **plain-text** template files in `backend/app/email/templates/`. `params` holds variables such as one-time links, and is set to `NULL` once the email is sent or has failed for good, so raw tokens live in the database only while the email can still go out.
- **`cancelled`:** if an event is cancelled while its reminder email is still `pending`, the email is cancelled too, in the same transaction.
- **`provider_message_id`:** the SES message ID, used later to match bounce and complaint notifications.

**Kept for:** sent emails 30 days, failed emails 90 days. Rows are deleted immediately when the account is finally deleted.

## 12. postings

**What it's for:** one row per import of a posting link (decision 13): what the user pasted, whether it could be read, and the fields found. It fills in the "add" form. What the user saves is the application, which is the reviewed copy.

**Flows that use it:**
- "Fill from link" inserts a `pending` row, and the API's importer finishes it as `ready` or `failed`.
- The form asks for the row until it's no longer pending.

```sql
CREATE TABLE postings (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    url              text        NOT NULL CHECK (url ~ '^https?://' AND length(url) <= 2048),
    status           text        NOT NULL DEFAULT 'pending'
                                 CHECK (status IN ('pending', 'ready', 'failed')),
    failure          text        CHECK (failure IN ('page_unavailable', 'interrupted', 'not_a_posting')),
    source           text        CHECK (source IN ('job_posting', 'page_tags', 'agent')),
    company          text        CHECK (length(btrim(company)) BETWEEN 1 AND 120),
    role             text        CHECK (length(btrim(role)) BETWEEN 1 AND 200),
    location         text        CHECK (length(location) <= 120),
    work_mode        text        CHECK (work_mode IN ('remote', 'hybrid', 'onsite')),
    job_description  text        CHECK (length(job_description) <= 50000),
    created_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    agent_started_at timestamptz,
    input_tokens     integer     CHECK (input_tokens >= 0),
    output_tokens    integer     CHECK (output_tokens >= 0),
    CHECK ((status = 'pending') = (finished_at IS NULL)),
    CHECK ((status = 'failed') = (failure IS NOT NULL)),
    CHECK ((status = 'ready') = (source IS NOT NULL)),
    CHECK (agent_started_at IS NOT NULL OR (input_tokens IS NULL AND output_tokens IS NULL))
);

CREATE INDEX postings_user ON postings (user_id, created_at DESC);
CREATE INDEX postings_agent ON postings (agent_started_at) WHERE agent_started_at IS NOT NULL;
```

**Column notes:**
- **`status`:** `pending`, then `ready` or `failed`, and it never changes again. The `CHECK`s tie it to `finished_at`, `failure` and `source`, so a half-finished row can't exist.
- **`failure`:** `page_unavailable` (couldn't be fetched, or isn't allowed) or `interrupted` (a bug, or the API restarted): the user sees one message for both, and the exact reason is only logged. `not_a_posting`: the agent read the page and it isn't a single job, so the form asks for the job's own link.
- **`source`:** where the description came from. `job_posting` is the page's own job data. `page_tags` means only its title and preview tags, whose description is a teaser, never the whole posting. `agent`: lines the agent chose on the page.
- **`agent_started_at`, `input_tokens`, `output_tokens`:** set when the agent ran. The limits count the runs, and the tokens show what they cost.
- **The fields** have the same limits as `applications`. `NULL` means the page didn't say.
- **No link to `applications`:** the application holds its own reviewed copy, so an import can be deleted without losing anything.

**Kept for:** 30 days, long enough to see which sites fail.

## 13. key_points

**What it's for:** the short version of an application's job description (decision 14), found the first time the application is opened.

```sql
CREATE TABLE key_points (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id   bigint      NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    user_id          bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    description_hash bytea       NOT NULL CHECK (length(description_hash) = 32),
    status           text        NOT NULL DEFAULT 'pending'
                                 CHECK (status IN ('pending', 'ready', 'failed')),
    requirements     text[]      NOT NULL DEFAULT '{}',
    nice_to_have     text[]      NOT NULL DEFAULT '{}',
    responsibilities text[]      NOT NULL DEFAULT '{}',
    input_tokens     integer     CHECK (input_tokens >= 0),
    output_tokens    integer     CHECK (output_tokens >= 0),
    started_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (application_id, description_hash)
);

CREATE INDEX key_points_user    ON key_points (user_id, started_at);
CREATE INDEX key_points_started ON key_points (started_at);
```

**Column notes:**
- **`description_hash`:** the SHA-256 of the description that was read. An edited description has another hash, so its old key points are never shown.
- **`status`:** a run still `pending` after 2 minutes was lost, and a `failed` one is tried again when the application is opened an hour later or more.
- **`started_at`:** when the last try began.

The limits count another table, because key points are deleted with their application, and deleting one mustn't give its run back:

```sql
CREATE TABLE key_point_runs (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    bigint      REFERENCES users (id) ON DELETE SET NULL,
    started_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX key_point_runs_user    ON key_point_runs (user_id, started_at);
CREATE INDEX key_point_runs_started ON key_point_runs (started_at);
```

## 14. job_indexes and job_chunks

**What they're for:** searching job descriptions by meaning (decision 15). The worker fills both from `applications`, so they can be emptied and rebuilt at any time.

```sql
-- What was last indexed for each application.
CREATE TABLE job_indexes (
    application_id    bigint      PRIMARY KEY REFERENCES applications (id) ON DELETE CASCADE,
    source_hash       bytea       NOT NULL CHECK (length(source_hash) = 32),
    source_updated_at timestamptz NOT NULL
);

CREATE TABLE job_chunks (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id bigint   NOT NULL REFERENCES job_indexes (application_id) ON DELETE CASCADE,
    user_id        bigint   NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    position       smallint NOT NULL CHECK (position >= 0),
    content        text     NOT NULL CHECK (length(content) BETWEEN 1 AND 2000),
    words          tsvector NOT NULL GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    embedding      vector(1024),
    UNIQUE (application_id, position)
);

CREATE INDEX job_chunks_user   ON job_chunks (user_id);
CREATE INDEX job_chunks_to_do  ON job_chunks (id) WHERE embedding IS NULL;
```

**Column notes:**
- **`source_updated_at`:** the application's `updated_at` when it was read. A newer one there means there's something to check.
- **`source_hash`:** the SHA-256 of the description. If it's the same, only something else changed, such as the stage, and nothing is embedded again.
- **`words`:** for exact words. The English setting ignores endings ("program" finds "programs").
- **`embedding`:** null until Cloudflare has answered.

## 15. chat_questions

**What it's for:** questions to the chatbot and their answers (decision 17). Also counted for the limits.

```sql
CREATE TABLE chat_questions (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    conversation_id uuid        NOT NULL,
    question        text        NOT NULL CHECK (length(question) BETWEEN 1 AND 1000),
    status          text        NOT NULL DEFAULT 'pending'
                                CHECK (status IN ('pending', 'ready', 'failed')),
    answer          text,
    application_ids bigint[]    NOT NULL DEFAULT '{}',
    input_tokens    integer     CHECK (input_tokens >= 0),
    output_tokens   integer     CHECK (output_tokens >= 0),
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'ready') = (answer IS NOT NULL))
);

CREATE INDEX chat_questions_user         ON chat_questions (user_id, created_at);
CREATE INDEX chat_questions_conversation ON chat_questions (conversation_id, id);
CREATE INDEX chat_questions_created      ON chat_questions (created_at);
```

**Column notes:**
- **`conversation_id`:** made by the page, random. On the shared demo account, it keeps one visitor from reading another's conversation by guessing.
- **`application_ids`:** the applications the answer is about. No foreign key: a deleted one is simply no longer shown. The answer's text can still name it until the question is deleted.

## Housekeeping (worker, hourly)

| Table | Deletes |
|---|---|
| `users` | Accounts whose deletion was requested more than 7 days ago (cascades to everything they own) |
| `sessions` | Expired sessions |
| `auth_tokens` | Tokens that expired more than 7 days ago |
| `rate_limit_events` | Rows older than 24 hours |
| `applications` | Rows put in the trash by an earlier version more than 30 days ago |
| `email_outbox` | Sent rows older than 30 days, failed rows older than 90 days |
| `postings` | Imports older than 30 days |
| `key_points` | Those of a description that has changed, after 30 days |
| `key_point_runs` | Rows older than 30 days |
| `chat_questions` | Rows older than 30 days |

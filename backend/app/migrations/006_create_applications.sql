-- The stage domain, then applications (data-model.md, sections 6 and 7).
-- The domain is created here because applications is the first table that uses it.

CREATE DOMAIN stage AS text
    CHECK (VALUE IN ('saved', 'applied', 'online_assessment', 'interviewing',
                     'offer', 'accepted', 'rejected', 'withdrawn'));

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
    stage            stage       NOT NULL DEFAULT 'applied',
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

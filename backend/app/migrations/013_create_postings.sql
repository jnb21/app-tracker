-- postings: one import of a job posting link (data-model.md, section 12).

CREATE TABLE postings (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    url              text        NOT NULL CHECK (url ~ '^https?://' AND length(url) <= 2048),
    status           text        NOT NULL DEFAULT 'pending'
                                 CHECK (status IN ('pending', 'ready', 'failed')),
    failure          text        CHECK (failure IN ('page_unavailable', 'interrupted')),
    source           text        CHECK (source IN ('job_posting', 'page_tags')),
    company          text        CHECK (length(btrim(company)) BETWEEN 1 AND 120),
    role             text        CHECK (length(btrim(role)) BETWEEN 1 AND 200),
    location         text        CHECK (length(location) <= 120),
    work_mode        text        CHECK (work_mode IN ('remote', 'hybrid', 'onsite')),
    job_description  text        CHECK (length(job_description) <= 50000),
    created_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    CHECK ((status = 'pending') = (finished_at IS NULL)),
    CHECK ((status = 'failed') = (failure IS NOT NULL)),
    CHECK ((status = 'ready') = (source IS NOT NULL))
);

CREATE INDEX postings_user ON postings (user_id, created_at DESC);

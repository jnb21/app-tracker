-- Search over job descriptions (decision 15; data-model.md, section 14).

CREATE EXTENSION IF NOT EXISTS vector;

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

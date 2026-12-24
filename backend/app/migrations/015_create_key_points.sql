-- key_points: the short version of an application's job description (data-model.md, section 13).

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

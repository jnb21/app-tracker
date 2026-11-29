-- auth_tokens: single-use emailed links (data-model.md, section 3).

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

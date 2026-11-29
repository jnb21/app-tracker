-- rate_limit_events: failed sign-ins and sign-ups, for rate limits (data-model.md, section 4).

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

-- users: one row per account (data-model.md, section 1).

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

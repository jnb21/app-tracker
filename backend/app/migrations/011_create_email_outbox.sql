-- email_outbox: every email the app sends (data-model.md, section 11).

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

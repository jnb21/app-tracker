-- reminders: which reminder emails to send, and when (data-model.md, section 10).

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

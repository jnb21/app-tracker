-- events: dated interviews, assessments and deadlines (data-model.md, section 9).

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

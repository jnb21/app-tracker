-- stage_changes: the dated history of stage moves (data-model.md, section 7).

CREATE TABLE stage_changes (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    application_id  bigint      NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
    from_stage      stage,
    to_stage        stage       NOT NULL,
    happened_on     date        NOT NULL,
    recorded_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (from_stage IS DISTINCT FROM to_stage)
);

CREATE INDEX stage_changes_app ON stage_changes (application_id, happened_on, recorded_at);

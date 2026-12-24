-- What the limits on key points count (data-model.md, section 13). Separate from key_points, which
-- are deleted with their application: deleting one mustn't give its run back.

CREATE TABLE key_point_runs (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    bigint      REFERENCES users (id) ON DELETE SET NULL,
    started_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX key_point_runs_user    ON key_point_runs (user_id, started_at);
CREATE INDEX key_point_runs_started ON key_point_runs (started_at);

INSERT INTO key_point_runs (user_id, started_at) SELECT user_id, started_at FROM key_points;

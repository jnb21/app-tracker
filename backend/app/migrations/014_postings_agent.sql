-- The agent that reads postings (decision 13, phase 2): a new source, a new failure, and what each
-- run used, so runs can be limited and their cost followed (data-model.md, section 12).

ALTER TABLE postings
    DROP CONSTRAINT postings_source_check,
    ADD CONSTRAINT postings_source_check CHECK (source IN ('job_posting', 'page_tags', 'agent')),
    DROP CONSTRAINT postings_failure_check,
    ADD CONSTRAINT postings_failure_check
        CHECK (failure IN ('page_unavailable', 'interrupted', 'not_a_posting')),
    ADD COLUMN agent_started_at timestamptz,
    ADD COLUMN input_tokens     integer CHECK (input_tokens >= 0),
    ADD COLUMN output_tokens    integer CHECK (output_tokens >= 0),
    ADD CHECK (agent_started_at IS NOT NULL OR (input_tokens IS NULL AND output_tokens IS NULL));

CREATE INDEX postings_agent ON postings (agent_started_at) WHERE agent_started_at IS NOT NULL;

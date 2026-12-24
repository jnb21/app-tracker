-- chat_questions: what users ask about their applications (data-model.md, section 15).

CREATE TABLE chat_questions (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    conversation_id uuid        NOT NULL,
    question        text        NOT NULL CHECK (length(question) BETWEEN 1 AND 1000),
    status          text        NOT NULL DEFAULT 'pending'
                                CHECK (status IN ('pending', 'ready', 'failed')),
    answer          text,
    application_ids bigint[]    NOT NULL DEFAULT '{}',
    input_tokens    integer     CHECK (input_tokens >= 0),
    output_tokens   integer     CHECK (output_tokens >= 0),
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'ready') = (answer IS NOT NULL))
);

CREATE INDEX chat_questions_user         ON chat_questions (user_id, created_at);
CREATE INDEX chat_questions_conversation ON chat_questions (conversation_id, id);
CREATE INDEX chat_questions_created      ON chat_questions (created_at);

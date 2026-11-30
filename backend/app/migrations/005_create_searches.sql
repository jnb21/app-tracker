-- searches: one job hunt, a term for internships (data-model.md, section 5).

CREATE TABLE searches (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      bigint      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    kind         text        NOT NULL CHECK (kind IN ('internship', 'full_time')),
    name         text        NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    term_season  text        CHECK (term_season IN ('winter', 'summer', 'fall')),
    term_year    smallint    CHECK (term_year BETWEEN 2016 AND 2100),
    archived_at  timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, user_id),
    CHECK ((kind = 'internship') = (term_season IS NOT NULL AND term_year IS NOT NULL)),
    CHECK ((term_season IS NULL) = (term_year IS NULL))
);

CREATE UNIQUE INDEX searches_one_per_term ON searches (user_id, term_year, term_season)
    WHERE kind = 'internship';
CREATE INDEX searches_user ON searches (user_id);

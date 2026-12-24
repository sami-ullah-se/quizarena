CREATE TABLE IF NOT EXISTS questions (
    id          SERIAL PRIMARY KEY,
    category    TEXT NOT NULL,
    topic       TEXT NOT NULL,
    question    TEXT NOT NULL,
    options     TEXT[] NOT NULL CHECK (cardinality(options) = 4),
    answer      SMALLINT NOT NULL CHECK (answer BETWEEN 0 AND 3),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE questions ADD COLUMN IF NOT EXISTS difficulty TEXT NOT NULL DEFAULT 'Medium';
-- The same question text can exist only once, so seeding and uploads can repeat safely.
CREATE UNIQUE INDEX IF NOT EXISTS questions_text_unique ON questions (lower(question));
CREATE INDEX IF NOT EXISTS questions_category ON questions (category);

CREATE TABLE IF NOT EXISTS match_results (
    id           SERIAL PRIMARY KEY,
    room_code    TEXT NOT NULL,
    category     TEXT NOT NULL,
    player       TEXT NOT NULL,
    score        INT NOT NULL,
    correct      INT NOT NULL,
    total        INT NOT NULL,
    finished_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS match_results_finished ON match_results (finished_at DESC);

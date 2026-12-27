CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id          text PRIMARY KEY,           -- "afcons/q1fy26_call"
    company     text NOT NULL,              -- "afcons"
    name        text NOT NULL,              -- "Afcons Infrastructure"
    sector      text NOT NULL DEFAULT '',
    kind        text NOT NULL CHECK (kind IN ('call', 'results')),
    period      text NOT NULL,              -- "Q1 FY26"
    period_end  date NOT NULL,
    said_on     date NOT NULL,
    url         text NOT NULL DEFAULT '',
    sha256      text NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS passages (
    id          bigserial PRIMARY KEY,
    document    text NOT NULL REFERENCES documents ON DELETE CASCADE,
    n           int  NOT NULL,
    page        int  NOT NULL,
    speaker     text NOT NULL DEFAULT '',
    role        text NOT NULL DEFAULT 'unknown',
    body        text NOT NULL,
    embedding   vector(384) NOT NULL,
    words       tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED,
    UNIQUE (document, n)
);
CREATE INDEX IF NOT EXISTS passages_words ON passages USING gin (words);
CREATE INDEX IF NOT EXISTS passages_near
    ON passages USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS outcomes (
    id          text PRIMARY KEY,           -- the promise's key
    company     text NOT NULL,
    document    text NOT NULL REFERENCES documents ON DELETE CASCADE,
    metric      text NOT NULL,
    due         text NOT NULL,
    verdict     text NOT NULL,
    details     jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS outcomes_company ON outcomes (company, verdict);

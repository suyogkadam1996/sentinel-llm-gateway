-- People who may sign in to the web app. Safe to run more than once.
CREATE TABLE IF NOT EXISTS users (
    email         TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('developer', 'platform')),
    password_hash TEXT NOT NULL
);

-- Sample traffic for the public demo is marked, so it can be recognised and removed.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS sample BOOLEAN NOT NULL DEFAULT FALSE;

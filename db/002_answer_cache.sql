-- The answer cache: saved answers that can be used again. Safe to run more than once.

-- How long answers for this app may be kept. 0 = never save (the default), because
-- answers can contain private details. The owner of each app must switch it on.
ALTER TABLE apps ADD COLUMN IF NOT EXISTS cache_minutes INTEGER NOT NULL DEFAULT 0
    CHECK (cache_minutes >= 0);

-- What a saved answer spared us. Empty for normal calls.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS saved_usd NUMERIC(14, 8);

CREATE TABLE IF NOT EXISTS cached_answers (
    -- A fingerprint of the app, the question and the models. The question is not stored.
    cache_key   TEXT PRIMARY KEY,
    app_id      INTEGER NOT NULL REFERENCES apps (id),
    answer      JSON NOT NULL,
    answered_by TEXT NOT NULL,
    cost_usd    NUMERIC(14, 8),
    expires_at  TIMESTAMPTZ NOT NULL
);

-- Makes "delete everything that is too old" fast.
CREATE INDEX IF NOT EXISTS cached_answers_expiry ON cached_answers (expires_at);

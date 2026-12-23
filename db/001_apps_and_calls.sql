-- The two tables behind app keys and cost tracking.
-- IF NOT EXISTS makes this file safe to run again: it never deletes anything.

-- One row per app that may use Sentinel.
CREATE TABLE IF NOT EXISTS apps (
    id               SERIAL PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    -- We store a fingerprint (hash) of the key, never the key itself.
    -- Someone who steals this table still can't use it to call Sentinel.
    key_hash         TEXT NOT NULL UNIQUE,
    daily_budget_usd NUMERIC(12, 6) NOT NULL CHECK (daily_budget_usd >= 0),
    active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per request. The question and the answer are NOT stored: they may hold
-- private details, and costs can be counted without them.
CREATE TABLE IF NOT EXISTS calls (
    request_id    TEXT PRIMARY KEY,
    app_id        INTEGER NOT NULL REFERENCES apps (id),
    alias         TEXT NOT NULL,            -- what the app asked for: "fast"
    answered_by   TEXT,                     -- the real model; empty if nobody answered
    status        INTEGER NOT NULL,         -- 200 = fine, 429 = over budget, 503 = all failed
    outcome       TEXT NOT NULL,            -- "ok", "budget_exceeded", ...
    attempts      INTEGER NOT NULL DEFAULT 0,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    cost_usd      NUMERIC(14, 8),           -- empty = unknown, which is not the same as 0
    latency_ms    INTEGER NOT NULL DEFAULT 0,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Makes "what did this app spend today?" fast. Sentinel asks that on every request.
CREATE INDEX IF NOT EXISTS calls_app_time ON calls (app_id, created_at);

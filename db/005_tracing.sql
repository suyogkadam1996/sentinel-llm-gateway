-- Tracing: where the time of each request went. Safe to run more than once.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS total_ms INTEGER;          -- the whole request
ALTER TABLE calls ADD COLUMN IF NOT EXISTS overhead_ms NUMERIC(10, 1); -- total minus the AI's time
-- The steps, for example [{"name": "find app", "start": 0.1, "ms": 1.8, "note": ""}, ...].
-- Only names, times and short notes; never the question or the answer.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS steps JSON;
-- What the attack check cost. Counted in the daily budget.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS check_cost_usd NUMERIC(14, 8) NOT NULL DEFAULT 0;

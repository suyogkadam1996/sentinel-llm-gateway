-- For "auto" requests: which name Sentinel chose, why, and what the choice saved.
-- Empty for normal requests. Safe to run more than once.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS route TEXT;               -- "fast" or "smart"
ALTER TABLE calls ADD COLUMN IF NOT EXISTS route_reason TEXT;        -- "short and simple"
-- Estimate: the price of the same tokens on the first "smart" model, minus the real cost.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS route_saved_usd NUMERIC(14, 8);

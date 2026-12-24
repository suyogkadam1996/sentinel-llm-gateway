-- Hiding private details and blocking attacks. Safe to run more than once.
-- Both are ON for every app, also for apps that already exist.
ALTER TABLE apps ADD COLUMN IF NOT EXISTS hide_private  BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE apps ADD COLUMN IF NOT EXISTS block_attacks BOOLEAN NOT NULL DEFAULT TRUE;

-- How many private details were hidden. Only the number, never the details.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS hidden INTEGER NOT NULL DEFAULT 0;
-- Why a message was refused as an attack. The message itself is not stored.
ALTER TABLE calls ADD COLUMN IF NOT EXISTS attack_reason TEXT;

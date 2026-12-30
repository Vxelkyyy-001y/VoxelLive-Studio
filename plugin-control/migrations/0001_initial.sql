-- VoxelLive Plugin Control database
-- Idempotent: safe when customer_access already exists from the Cloudflare D1 Console.

CREATE TABLE IF NOT EXISTS customer_access (
  account_id TEXT PRIMARY KEY,
  username TEXT NOT NULL DEFAULT '',
  application_id TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'approved', 'blocked')),
  overlay_id TEXT UNIQUE,
  overlay_write_token_enc TEXT,
  overlay_url TEXT,
  requested_at INTEGER NOT NULL,
  approved_at INTEGER,
  blocked_at INTEGER,
  updated_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_customer_access_status_requested
  ON customer_access(status, requested_at DESC);

CREATE INDEX IF NOT EXISTS idx_customer_access_application
  ON customer_access(application_id);

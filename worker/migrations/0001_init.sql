-- D1 queue table for raw Telegram updates
CREATE TABLE IF NOT EXISTS updates (
    update_id INTEGER PRIMARY KEY,
    json TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT (datetime('now')),
    acked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_updates_pending
    ON updates (acked_at, update_id);

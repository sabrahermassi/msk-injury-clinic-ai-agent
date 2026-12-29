-- When each PDF worker was last alive, for the ready check.
CREATE TABLE worker_reports (
    worker_id TEXT PRIMARY KEY,
    seen_at   TIMESTAMPTZ NOT NULL
);

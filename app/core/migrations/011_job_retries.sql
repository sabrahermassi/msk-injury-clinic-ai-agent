-- When a waiting PDF job may be taken: a job tried again waits first.
ALTER TABLE jobs ADD COLUMN next_try_at TIMESTAMPTZ NOT NULL DEFAULT now();
DROP INDEX jobs_state_created_at_idx;
CREATE INDEX ON jobs (state, next_try_at);

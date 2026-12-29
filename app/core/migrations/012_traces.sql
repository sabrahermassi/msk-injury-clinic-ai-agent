-- The question's fingerprint, to count repeats without keeping the question, and a run the user stopped.
ALTER TABLE query_log ADD COLUMN fingerprint TEXT;
ALTER TABLE query_log DROP CONSTRAINT IF EXISTS query_log_outcome_check;
ALTER TABLE query_log ADD CONSTRAINT query_log_outcome_check CHECK (outcome IN (
    'answered', 'refused', 'not_found', 'error', 'timeout', 'needs_confirmation', 'needs_clarification', 'stopped'));

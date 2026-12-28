-- PDFs waiting to be read. Ids, names and codes only, never text from a PDF.
CREATE TABLE jobs (
    id            BIGSERIAL PRIMARY KEY,
    user_id       TEXT NOT NULL,
    file_hash     TEXT NOT NULL,
    original_name TEXT NOT NULL,
    state         TEXT NOT NULL CHECK (state IN ('uploading', 'waiting', 'running', 'done', 'failed', 'dead')),
    code          TEXT,  -- why it was not saved
    document_id   BIGINT REFERENCES documents (id) ON DELETE CASCADE,
    chunk_count   INTEGER,
    blank_pages   INTEGER[],
    tries         SMALLINT NOT NULL DEFAULT 0 CHECK (tries BETWEEN 0 AND 4),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ
);
CREATE UNIQUE INDEX jobs_one_unfinished ON jobs (user_id, file_hash)
    WHERE state IN ('uploading', 'waiting', 'running');
CREATE INDEX ON jobs (state, created_at);
CREATE INDEX ON jobs (user_id, created_at);

CREATE TRIGGER refuse_deleted_user BEFORE INSERT OR UPDATE OF user_id ON jobs
    FOR EACH ROW EXECUTE FUNCTION refuse_deleted_user();

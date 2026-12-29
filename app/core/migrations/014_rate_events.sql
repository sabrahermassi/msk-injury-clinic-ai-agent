-- What counts against a limit: a row for a user, or for the HMAC of an email or a network address. Deleted after 24 hours.
CREATE TABLE rate_events (
    id       BIGSERIAL PRIMARY KEY,
    user_id  TEXT,
    key_hmac TEXT,
    kind     TEXT NOT NULL,
    at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((user_id IS NULL) <> (key_hmac IS NULL))
);
CREATE INDEX ON rate_events (user_id, kind, at);
CREATE INDEX ON rate_events (key_hmac, kind, at);

CREATE TRIGGER refuse_deleted_user BEFORE INSERT OR UPDATE OF user_id ON rate_events
    FOR EACH ROW EXECUTE FUNCTION refuse_deleted_user();

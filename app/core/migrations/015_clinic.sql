-- The clinic: who may see which patient. A patient's documents and jobs hold the patient's id in user_id.

ALTER TABLE users ADD COLUMN role TEXT CHECK (role IN ('clinician', 'staff', 'admin'));  -- null: a journal account

CREATE TABLE patients (
    id         TEXT PRIMARY KEY CHECK (id LIKE 'pat\_%'),  -- random, so it is never a user's id
    name       TEXT NOT NULL,                               -- made up
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE patient_access (
    user_id    TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    patient_id TEXT NOT NULL REFERENCES patients (id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, patient_id)
);

ALTER TABLE audit_log ADD COLUMN patient_id TEXT;  -- whose data the action touched; null outside the clinic

-- A patient has no users row, so the lock is on the patients row too: a removal and a save wait for each other.
CREATE OR REPLACE FUNCTION refuse_deleted_user() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM 1 FROM public.users WHERE id = NEW.user_id FOR KEY SHARE;
    PERFORM 1 FROM public.patients WHERE id = NEW.user_id FOR KEY SHARE;
    IF EXISTS (SELECT 1 FROM public.deleted_users WHERE id = NEW.user_id) THEN
        RAISE EXCEPTION 'this account was deleted' USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER refuse_deleted_user BEFORE INSERT OR UPDATE OF user_id ON patient_access
    FOR EACH ROW EXECUTE FUNCTION refuse_deleted_user();

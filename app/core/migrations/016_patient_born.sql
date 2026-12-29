-- Two patients can share a name, so the screens show the date of birth. Null: added before it was stored.

ALTER TABLE patients ADD COLUMN born DATE;  -- made up

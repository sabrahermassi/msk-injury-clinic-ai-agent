-- The worker's user may not read `users`, so the deleted-account check runs with its owner's rights, on a fixed search path.

ALTER FUNCTION refuse_deleted_user() SECURITY DEFINER SET search_path = pg_catalog, pg_temp;

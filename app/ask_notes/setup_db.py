import os

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from app.core.db import connect
from app.core.migrate import migrate


def setup_db() -> None:
    """Apply the missing migrations, then create the writer, the read-only user and the worker's user. Safe to run again.

    It connects as ADMIN_DATABASE_URL (or DATABASE_URL when that is not set): the one user that may change the schema.
    The users are not in a migration, because their passwords come from the settings.
    """
    with connect(with_vectors=False, admin=True) as conn:
        conn.autocommit = True  # so each migration gets its own transaction
        migrate(conn)
        with conn.transaction():
            setup_writer(conn)  # first: it refuses a writer that is also the reader, before the reader is touched
            setup_reader(conn)
            setup_worker(conn)
            check_admin_only_functions(conn)


# The tables the service reads and writes. A new table is added here, then setup_db is run again.
WRITER_TABLES = ("notes", "chunks", "documents", "query_log", "memory_facts", "write_requests",
                 "users", "sessions", "login_links", "deleted_users",
                 "proposals", "jobs", "worker_reports", "rate_events", "patients", "patient_access")


def user_of(url_name: str) -> tuple[str, str] | None:
    """The user name and password in an env var that holds a connection URL, or None when it is not set."""
    url = os.environ.get(url_name)  # noqa: TID251 - may be unset
    if not url:
        return None
    info = conninfo_to_dict(url)
    user, password = info.get("user"), info.get("password")
    if not user or not password:
        raise ValueError(f"{url_name} needs a user name and a password")
    return str(user), str(password)


def setup_writer(conn: psycopg.Connection) -> str | None:
    """The user the service reads and writes as, from DATABASE_URL, when ADMIN_DATABASE_URL names the admin.

    It can log in and SELECT, INSERT, UPDATE and DELETE on the tables in WRITER_TABLES, and use their
    sequences. It cannot create, alter or drop anything, and it is no superuser, so a bug or an injection in
    the service can change rows but never the schema or the roles. Returns its name, or None when
    ADMIN_DATABASE_URL is not set (then DATABASE_URL is the admin and nothing is created).
    """
    if not os.environ.get("ADMIN_DATABASE_URL"):  # noqa: TID251 - may be unset
        return None
    writer = user_of("DATABASE_URL")
    assert writer is not None  # connect() would already have failed without DATABASE_URL
    user, password = writer
    current = conn.execute("SELECT current_user, current_database()").fetchone()
    assert current is not None
    if current[0] == user:
        raise ValueError("DATABASE_URL must use its own user, not the one in ADMIN_DATABASE_URL")
    database = conninfo_to_dict(os.environ["DATABASE_URL"]).get("dbname")  # noqa: TID251 - set: user_of read it above
    if database and database != current[1]:
        raise ValueError("DATABASE_URL and ADMIN_DATABASE_URL must name the same database")
    reader = user_of("READER_DATABASE_URL")
    if reader is not None and reader[0] == user:
        raise ValueError("DATABASE_URL and READER_DATABASE_URL must use different users")
    role = conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    if role is not None and role[0]:
        raise ValueError(f"{user} is a superuser: the writer must be a new, plain user")
    name = sql.Identifier(user)
    action = sql.SQL("ALTER" if role else "CREATE")
    conn.execute(sql.SQL("{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
        action, name, sql.Literal(password)))
    conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(name))
    conn.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {}").format(name))
    tables = sql.SQL(", ").join(sql.Identifier(table) for table in WRITER_TABLES)
    conn.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON {} TO {}").format(tables, name))
    conn.execute(sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}").format(name))
    conn.execute(sql.SQL("GRANT SELECT, INSERT ON audit_log TO {}").format(name))  # append-only: not in WRITER_TABLES
    conn.execute(sql.SQL("GRANT SELECT ON schema_migrations TO {}").format(name))  # the ready check compares it with the code
    conn.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {} TO {}").format(sql.SQL(UPLOAD_LOCK), name))
    conn.execute(sql.SQL("GRANT EXECUTE ON FUNCTION public.delete_audit_of(text), public.delete_old_audit() TO {}").format(name))
    check_writer_limited(conn, user)
    return user


# The worker's rights, and nothing else. An audit row can be added, not read.
WORKER_RIGHTS = {"jobs": "SELECT, UPDATE, DELETE", "documents": "SELECT, INSERT", "chunks": "SELECT, INSERT", "audit_log": "INSERT",
                 "query_log": "SELECT, DELETE",  # it deletes the old rows
                 "worker_reports": "SELECT, INSERT, UPDATE, DELETE"}


def setup_worker(conn: psycopg.Connection) -> str | None:
    """The user the PDF worker runs as, from WORKER_DATABASE_URL. It parses files from outside, so it gets only
    the rights in WORKER_RIGHTS. Returns its name, or None when WORKER_DATABASE_URL is not set."""
    worker = user_of("WORKER_DATABASE_URL")
    if worker is None:
        return None
    user, password = worker
    current = conn.execute("SELECT current_user, current_database()").fetchone()
    assert current is not None
    others = [found for found in (user_of("DATABASE_URL"), user_of("READER_DATABASE_URL")) if found is not None]
    if user in [current[0], *(found[0] for found in others)]:
        raise ValueError("WORKER_DATABASE_URL must use its own user, not the one in another database URL")
    database = conninfo_to_dict(os.environ["WORKER_DATABASE_URL"]).get("dbname")  # noqa: TID251 - set: user_of read it above
    if database != current[1]:
        raise ValueError("WORKER_DATABASE_URL must name the same database as DATABASE_URL")
    role = conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    if role is not None and role[0]:
        raise ValueError(f"{user} is a superuser: the worker's user must be a new, plain user")
    name = sql.Identifier(user)
    action = sql.SQL("ALTER" if role else "CREATE")
    conn.execute(sql.SQL("{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
        action, name, sql.Literal(password)))
    conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(name))
    conn.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {}").format(name))
    for table, rights in WORKER_RIGHTS.items():
        conn.execute(sql.SQL("GRANT {} ON {} TO {}").format(sql.SQL(rights), sql.Identifier(table), name))
    for table in ("documents", "chunks", "audit_log"):
        found = conn.execute("SELECT pg_get_serial_sequence(%s, 'id')", (table,)).fetchone()
        if found is not None and found[0]:
            conn.execute(sql.SQL("GRANT USAGE ON SEQUENCE {} TO {}").format(sql.SQL(str(found[0])), name))
    conn.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {} TO {}").format(sql.SQL(UPLOAD_LOCK), name))
    check_writer_limited(conn, user)
    check_worker_reach(conn, user)
    return user


def check_worker_reach(conn: psycopg.Connection, user: str) -> None:
    """A grant to PUBLIC would give the worker more than WORKER_RIGHTS: check what it can really reach."""
    rows = conn.execute(
        "SELECT c.relname, p.privilege FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE']) AS p(privilege)"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')"
        # A grant on one column counts too. DELETE can't be granted on a column, and asking about one is an error.
        " AND CASE p.privilege WHEN 'DELETE' THEN has_table_privilege(%(user)s, c.oid, p.privilege)"
        "     ELSE has_any_column_privilege(%(user)s, c.oid, p.privilege) END ORDER BY 1, 2",
        {"user": user},
    ).fetchall()
    extra = [f"{privilege} on {table}" for table, privilege in rows if privilege not in WORKER_RIGHTS.get(table, "")]
    if extra:
        raise ValueError(f"{user} can still {', '.join(extra)}. Remove those grants and any grant to PUBLIC, then run setup_db again.")


def check_writer_limited(conn: psycopg.Connection, user: str) -> None:
    """The GRANTs above only add rights to the writer itself. Rights it gets from a role it belongs to, from
    PUBLIC, or by owning a table would remain: check what it can really do, and refuse to go on.
    A plain writer owns nothing, belongs to no role and can create nothing, anywhere."""
    problems: list[str] = []
    owned = conn.execute(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " JOIN pg_roles r ON r.oid = c.relowner WHERE n.nspname = 'public' AND r.rolname = %s ORDER BY 1",
        (user,),
    ).fetchall()
    if owned:
        problems.append("it owns " + ", ".join(row[0] for row in owned))
    extra = conn.execute(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'f')"
        " AND has_table_privilege(%(user)s, c.oid, 'TRUNCATE, REFERENCES, TRIGGER') ORDER BY 1",
        {"user": user},
    ).fetchall()
    if extra:
        problems.append("it can truncate or add triggers on " + ", ".join(row[0] for row in extra))
    schemas = conn.execute(
        "SELECT nspname FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'"
        " AND has_schema_privilege(%s, oid, 'CREATE') ORDER BY 1",
        (user,),
    ).fetchall()
    if schemas:
        problems.append("it can create objects in schema " + ", ".join(row[0] for row in schemas))
    can_make_schemas = conn.execute("SELECT has_database_privilege(%s, current_database(), 'CREATE')", (user,)).fetchone()
    if can_make_schemas is not None and can_make_schemas[0]:
        problems.append("it can create schemas in this database")
    # Any membership is refused, not only in strong roles: a role it can SET ROLE to (even with INHERIT FALSE)
    # lends it that role's rights, such as owning a table or making roles. MEMBER covers inherit and SET alike.
    member_of = conn.execute(
        "SELECT rolname FROM pg_roles WHERE rolname <> %(user)s AND pg_has_role(%(user)s, oid, 'MEMBER') ORDER BY 1",
        {"user": user},
    ).fetchall()
    if member_of:
        problems.append("it belongs to " + ", ".join(row[0] for row in member_of))
    if problems:
        raise ValueError(
            f"{user} can do more than change rows: {'; '.join(problems)}. Remove those grants and memberships "
            "(and any grant to PUBLIC), then run setup_db again."
        )


def setup_reader(conn: psycopg.Connection) -> str | None:
    """The read-only user askDatabase runs as, from READER_DATABASE_URL in .env.

    It can log in and read the journal view. Nothing else: no table, no write, and every transaction
    is read-only with a time limit. Returns its name, or None when READER_DATABASE_URL is not set.
    """
    url = os.environ.get("READER_DATABASE_URL")  # noqa: TID251 - may be unset
    if not url:
        return None
    info = conninfo_to_dict(url)
    user, password = info.get("user"), info.get("password")
    if not user or not password:
        raise ValueError("READER_DATABASE_URL needs a user name and a password")
    current = conn.execute("SELECT current_user").fetchone()
    if current is not None and current[0] == user:
        raise ValueError("READER_DATABASE_URL must use its own user, not the one in DATABASE_URL")
    role = conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname = %s", (str(user),)).fetchone()
    if role is not None and role[0]:
        raise ValueError(f"{user} is a superuser: the read-only user must be a new, plain user")
    name = sql.Identifier(str(user))
    action = sql.SQL("ALTER" if role else "CREATE")
    conn.execute(sql.SQL("{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
        action, name, sql.Literal(str(password))))
    conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(name))
    conn.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(name))
    # Every user's query runs as this role, and Postgres shows a role the text of its own running queries (pg_stat_activity).
    conn.execute(sql.SQL("ALTER ROLE {} SET track_activities = off").format(name))
    conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(name))
    conn.execute(sql.SQL("GRANT SELECT ON journal TO {}").format(name))
    check_reader_isolated(conn, str(user))
    return str(user)


def check_reader_isolated(conn: psycopg.Connection, user: str) -> None:
    """The REVOKE above only removes grants made to the reader itself. Access it gets from a role it
    belongs to, or from PUBLIC, would remain: check what it can really reach, and refuse to go on."""
    reachable = conn.execute(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'p', 'f')"
        " AND (has_table_privilege(%(user)s, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')"
        "      OR (c.relname <> 'journal' AND has_table_privilege(%(user)s, c.oid, 'SELECT')))"
        " ORDER BY 1",
        {"user": user},
    ).fetchall()
    if reachable:
        names = ", ".join(row[0] for row in reachable)
        raise ValueError(
            f"{user} can still reach {names}. It must only read the journal view: remove its other grants, "
            "its role memberships and any grant to PUBLIC, then run setup_db again."
        )


# askDatabase runs SQL the model wrote, for every user as the same database user. With set_config that SQL could name another
# user in app.user_id and read their notes; with the others it could stop their queries, or fill the lock table all share.
ADMIN_ONLY_FUNCTIONS = r"^(set_config|pg_terminate_backend|pg_cancel_backend|pg_(try_)?advisory_(xact_)?lock(_shared)?)$"
UPLOAD_LOCK = "pg_catalog.pg_advisory_xact_lock(bigint)"  # a PDF upload holds it, so the writer may run it too


def check_admin_only_functions(conn: psycopg.Connection) -> None:
    """The migrations take these functions from everyone but the admin. Checked on every run: a later GRANT can give one back."""
    reader = user_of("READER_DATABASE_URL")
    allowed = conn.execute(
        "SELECT r.rolname, p.oid::regprocedure::text FROM pg_roles r CROSS JOIN pg_proc p"
        " WHERE p.pronamespace = 'pg_catalog'::regnamespace AND p.proname ~ %(functions)s"
        " AND NOT r.rolsuper AND r.rolname <> current_user AND has_function_privilege(r.oid, p.oid, 'EXECUTE')"
        " AND (p.oid <> %(upload_lock)s::regprocedure OR r.rolname = %(reader)s) ORDER BY 2, 1",
        {"functions": ADMIN_ONLY_FUNCTIONS, "upload_lock": UPLOAD_LOCK, "reader": reader[0] if reader else ""},
    ).fetchall()
    if allowed:
        found = ", ".join(f"{role} can run {function}" for role, function in allowed)
        fixes = " ".join(f"REVOKE EXECUTE ON FUNCTION {name} FROM PUBLIC;" for name in sorted({row[1] for row in allowed}))
        raise ValueError(
            f"{found}, so askDatabase could reach another user's notes or queries, or block the database. As the admin, "
            f"run {fixes} Remove any other grant of it, then run setup_db again."
        )


def main() -> None:
    setup_db()
    print("Database ready: tables notes, documents, chunks, query_log, write_requests, memory_facts, "
          "users, sessions, login_links, jobs and worker_reports, view journal.")
    if not os.environ.get("ADMIN_DATABASE_URL"):  # noqa: TID251 - may be unset
        print("ADMIN_DATABASE_URL is not set: no writer user, so the service still runs as DATABASE_URL's user, "
              "which can also change the schema. Set it to the admin user and DATABASE_URL to a new writer user.")
    if not os.environ.get("READER_DATABASE_URL"):  # noqa: TID251 - may be unset
        print("READER_DATABASE_URL is not set: no read-only user, so askDatabase can't run (step 9).")


if __name__ == "__main__":
    main()

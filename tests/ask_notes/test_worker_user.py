"""The worker's database user: it can do its job and nothing else. The fake PDFs are invented; the models are faked."""

import os
import subprocess
import sys
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.ask_notes import worker
from app.ask_notes.ingest_document import list_documents
from app.ask_notes.setup_db import check_worker_reach, setup_db
from app.core.db import connect
from tests.ask_notes.test_ingest_document import MODEL, Models, models, pdf  # noqa: F401 - `models` is a fixture
from tests.ask_notes.test_jobs import listed, remove_rows, upload
from tests.ask_notes.test_writer import admin_url
from tests.conftest import TEST_USER

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see README.md)")

WORKER = "injury_worker_test"  # not injury_worker, so a test never changes the real one


def drop_worker() -> None:
    with psycopg.connect(admin_url()) as conn:  # noqa: TID251 - the admin removes the test user
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (WORKER,)).fetchone():
            conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(WORKER)))
            conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(WORKER)))


@pytest.fixture
def worker_url(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    url = make_conninfo(admin_url(), user=WORKER, password="worker-test")
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    monkeypatch.setenv("WORKER_DATABASE_URL", url)
    setup_db()
    with connect() as conn:
        conn.execute("DELETE FROM jobs")
    remove_rows(TEST_USER)
    yield url
    monkeypatch.undo()  # back to the tests' own user
    remove_rows(TEST_USER)
    drop_worker()


def test_the_worker_saves_a_pdf_as_its_own_user(worker_url: str, monkeypatch: pytest.MonkeyPatch,
                                                models: Models) -> None:  # noqa: F811
    upload()
    with monkeypatch.context() as patch:
        patch.setenv("DATABASE_URL", "unused")
        patch.setenv("ADMIN_DATABASE_URL", admin_url())  # recorded, so what the worker drops comes back
        patch.setenv("READER_DATABASE_URL", "unused")
        worker.use_own_database_user()
        with connect() as conn:
            assert conn.execute("SELECT current_user").fetchone() == (WORKER,)
        worker.requeue_stopped()
        assert worker.run_next(MODEL)
    assert [job["state"] for job in listed()] == ["done"] and len(list_documents(TEST_USER)) == 1


def test_a_deleted_account_refuses_the_workers_save(worker_url: str) -> None:
    gone = "test-deleted-for-the-worker"
    with connect() as conn:
        conn.execute("INSERT INTO deleted_users (id) VALUES (%s) ON CONFLICT DO NOTHING", (gone,))
    try:
        with psycopg.connect(worker_url) as conn, pytest.raises(psycopg.errors.ForeignKeyViolation):  # noqa: TID251
            conn.execute("INSERT INTO documents (user_id, file_hash, file_path, original_name, page_count)"
                         " VALUES (%s, 'x', 'x', 'x', 1)", (gone,))
    finally:
        with connect() as conn:
            conn.execute("DELETE FROM deleted_users WHERE id = %s", (gone,))


@pytest.mark.parametrize("statement", [
    "SELECT 1 FROM users", "SELECT 1 FROM sessions", "SELECT 1 FROM notes", "SELECT 1 FROM memory_facts",
    "SELECT 1 FROM deleted_users", "SELECT 1 FROM audit_log", "DELETE FROM documents", "UPDATE documents SET doctor = 'x'",
    "DELETE FROM chunks", "INSERT INTO jobs (user_id, file_hash, original_name, state) VALUES ('u', 'h', 'n', 'waiting')",
    "CREATE TABLE stolen (id int)",
])
def test_the_workers_user_can_do_nothing_else(worker_url: str, statement: str) -> None:
    with psycopg.connect(worker_url) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):  # noqa: TID251
        conn.execute(statement)


def test_a_worker_url_with_the_owners_user_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_DATABASE_URL", admin_url())
    with pytest.raises(ValueError, match="its own user"):
        setup_db()


def test_a_worker_that_can_read_more_is_refused(worker_url: str) -> None:
    with psycopg.connect(admin_url()) as conn:  # noqa: TID251
        conn.execute(sql.SQL("GRANT SELECT ON notes TO {}").format(sql.Identifier(WORKER)))
        with pytest.raises(ValueError, match="SELECT on notes"):
            check_worker_reach(conn, WORKER)
        conn.rollback()


def test_a_worker_that_can_read_one_column_through_public_is_refused(worker_url: str) -> None:
    with psycopg.connect(admin_url()) as conn:  # noqa: TID251
        conn.execute("GRANT SELECT (password_hash) ON users TO PUBLIC")
        with pytest.raises(ValueError, match="SELECT on users"):
            check_worker_reach(conn, WORKER)
        conn.rollback()


def test_the_url_is_used_only_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ADMIN_DATABASE_URL", "READER_DATABASE_URL", "WORKER_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    before = os.environ["DATABASE_URL"]
    worker.use_own_database_user()
    assert os.environ["DATABASE_URL"] == before


@pytest.mark.parametrize("worker_set", [True, False])
def test_a_process_the_worker_starts_gets_no_other_database_address(monkeypatch: pytest.MonkeyPatch, worker_set: bool) -> None:
    monkeypatch.setenv("DATABASE_URL", "writer")
    monkeypatch.setenv("ADMIN_DATABASE_URL", "admin")
    monkeypatch.setenv("READER_DATABASE_URL", "reader")
    monkeypatch.setenv("WORKER_DATABASE_URL", "worker" if worker_set else "")
    worker.use_own_database_user()
    code = "import os; print(sorted((name, value) for name, value in os.environ.items() if name.endswith('DATABASE_URL')))"
    child = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert child.stdout.strip() == str([("DATABASE_URL", "worker" if worker_set else "writer")])

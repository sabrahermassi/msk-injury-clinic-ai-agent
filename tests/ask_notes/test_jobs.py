"""An upload saves a job; the worker reads it. The fake PDFs are invented; the models are faked; no Ollama.

Needs Postgres (docker compose up -d), skipped without DATABASE_URL. The worker takes any waiting job, so each test
first removes the jobs left in the test database.
"""

import logging
import os
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.ask_notes import ingest_document as ingest
from app.ask_notes import dead_jobs, jobs, worker
from app.ask_notes.ingest_document import delete_document, file_hash, list_documents
from app.ask_notes.pdf_check import MAX_CHILDREN, REFUSALS, PdfRefused, check_pdf_isolated
from app.ask_notes.retrieve import retrieve
from app.ask_notes.setup_db import setup_db
from app.core.db import connect
from app.core.model_call import ModelMissingError, ModelUnavailableError
from tests.ask_notes.test_ingest_document import MODEL, Models, models, pdf  # noqa: F401 - `models` is a fixture
from tests.ask_notes.test_pdf_check import heavy_pdf
from tests.conftest import TEST_USER

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see README.md)")
client = TestClient(app, base_url="http://localhost")


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    setup_db()


def remove_rows(user_id: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM jobs WHERE user_id = %s", (user_id,))
        conn.execute("DELETE FROM documents WHERE user_id = %s", (user_id,))


@pytest.fixture(autouse=True)
def empty_queue(monkeypatch: pytest.MonkeyPatch, models: Models) -> Iterator[None]:  # noqa: F811
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    with connect() as conn:
        conn.execute("DELETE FROM jobs")
    remove_rows(TEST_USER)
    worker.in_hand.clear()
    yield
    remove_rows(TEST_USER)


def upload(data: bytes | None = None, name: str = "knee.pdf") -> int:
    response = client.post("/documents", files={"file": (name, data or pdf(), "application/pdf")})
    assert response.status_code == 202, response.text
    return int(response.json()["job_id"])


def listed() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/documents/jobs").json()["jobs"]
    return found


def one(sql: str, *values: object) -> tuple[object, ...] | None:
    with connect() as conn:
        return conn.execute(sql, values).fetchone()


def waiting_file(sha: str) -> Path:
    with connect() as conn:
        return ingest.queued_path(conn, sha)


def run_all() -> None:
    while worker.run_next(MODEL):
        pass


def end_waits() -> None:
    """Move every waiting job's next try to now, so no test waits for real."""
    with connect() as conn:
        conn.execute("UPDATE jobs SET next_try_at = now() WHERE state = 'waiting'")


def run_every_try() -> None:
    for _ in range(worker.MAX_TRIES):
        run_all()
        end_waits()


def model_down(monkeypatch: pytest.MonkeyPatch, error: type[Exception] = ModelUnavailableError) -> None:
    def down(chunks: object) -> object:
        raise error("down")

    monkeypatch.setattr(ingest, "fields_of", down)


def test_an_upload_answers_before_the_pdf_is_read_and_the_worker_makes_it_searchable(monkeypatch: pytest.MonkeyPatch,
                                                                                   models: Models) -> None:  # noqa: F811
    monkeypatch.setattr("app.ask_notes.retrieve.embed_query", lambda text, model: [1.0] + [0.0] * 767)
    job_id = upload()
    assert models.fields_calls == 0 and list_documents(TEST_USER) == []
    assert listed()[0]["state"] == "waiting" and waiting_file(file_hash(pdf())).read_bytes() == pdf()

    run_all()

    job = listed()[0]
    [document] = list_documents(TEST_USER)
    assert (job["id"], job["state"], job["document_id"], job["title"]) == (job_id, "done", document.id, "knee.pdf")
    assert job["chunks"] and job["blank_pages"] == [] and job["tries"] == 1
    assert ingest.final_path(file_hash(pdf())).read_bytes() == pdf() and not waiting_file(file_hash(pdf())).exists()
    assert retrieve("knee", MODEL, user_id=TEST_USER, documents=True)
    assert one("SELECT count(*) FROM audit_log WHERE user_id = %s AND action = 'pdf_saved' AND thing_id = %s",
               TEST_USER, str(document.id)) == (1,)


def test_a_waiting_file_uploaded_again_is_the_same_job() -> None:
    assert upload() == upload(name="again.pdf")
    assert len(listed()) == 1


def test_a_saved_file_uploaded_again_answers_200_and_queues_nothing() -> None:
    upload()
    run_all()
    response = client.post("/documents", files={"file": ("knee.pdf", pdf(), "application/pdf")})
    assert response.status_code == 200 and response.json()["created"] is False
    assert [job["state"] for job in listed()] == ["done"]


@pytest.mark.parametrize("name, code", [
    ("12-scanned.pdf", "no_text"),
    ("14-password-protected.pdf", "unreadable"),
    ("15-over-page-limit.pdf", "too_many_pages"),
])
def test_each_refusal_reaches_the_job_with_its_message_and_removes_the_file(name: str, code: str) -> None:
    upload(pdf(name), name)
    run_all()
    job = listed()[0]
    assert (job["state"], job["code"], job["message"]) == ("failed", code, REFUSALS[code][1])
    assert not waiting_file(file_hash(pdf(name))).exists() and list_documents(TEST_USER) == []


def test_a_model_that_stays_down_is_tried_4_times_and_the_log_has_no_file_name(monkeypatch: pytest.MonkeyPatch,
                                                                              caplog: pytest.LogCaptureFixture) -> None:
    model_down(monkeypatch)
    caplog.set_level(logging.INFO)
    upload(name="secret-name.pdf")
    run_all()
    job = listed()[0]
    assert (job["state"], job["tries"], job["code"], job["message"]) == ("waiting", 1, None, None)

    run_every_try()

    job = listed()[0]
    assert (job["state"], job["tries"], job["code"], job["message"]) == ("dead", 4, "model_down", REFUSALS["model_down"][1])
    assert waiting_file(file_hash(pdf())).exists()
    assert "secret-name" not in caplog.text


def test_a_model_down_twice_then_working_saves_the_pdf_once(monkeypatch: pytest.MonkeyPatch) -> None:
    upload()
    with monkeypatch.context() as patch:
        model_down(patch)
        for _ in range(2):
            run_all()
            end_waits()
    run_all()
    assert (listed()[0]["state"], listed()[0]["tries"]) == ("done", 3) and len(list_documents(TEST_USER)) == 1


@pytest.mark.parametrize("tries, seconds", [(1, 30), (2, 120), (3, 600)])
def test_each_wait_stays_within_a_fifth_of_its_length(monkeypatch: pytest.MonkeyPatch, tries: int, seconds: int) -> None:
    model_down(monkeypatch)
    upload()
    with connect() as conn:
        conn.execute("UPDATE jobs SET tries = %s WHERE user_id = %s", (tries - 1, TEST_USER))
    run_all()
    row = one("SELECT extract(epoch FROM next_try_at - now()) FROM jobs WHERE user_id = %s", TEST_USER)
    assert row is not None and seconds * 0.8 - 5 <= float(str(row[0])) <= seconds * 1.2
    assert worker.claim() is None  # not before its time


def test_a_scan_fails_at_once_with_one_try() -> None:
    upload(pdf("12-scanned.pdf"))
    run_all()
    assert (listed()[0]["state"], listed()[0]["tries"]) == ("failed", 1)


def test_a_missing_model_is_dead_after_one_try(monkeypatch: pytest.MonkeyPatch) -> None:
    model_down(monkeypatch, ModelMissingError)
    upload()
    run_all()
    job = listed()[0]
    assert (job["state"], job["tries"], job["code"], job["message"]) == ("dead", 1, "model_missing", jobs.MESSAGES["model_missing"])
    assert waiting_file(file_hash(pdf())).exists()


def test_an_unexpected_error_is_tried_again_after_a_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    model_down(monkeypatch, RuntimeError)
    upload()
    run_all()
    assert (listed()[0]["state"], listed()[0]["tries"]) == ("waiting", 1) and worker.claim() is None
    run_every_try()
    assert (listed()[0]["state"], listed()[0]["code"]) == ("dead", "save_failed")


def test_a_database_failure_in_the_middle_of_a_job_saves_the_pdf_once(monkeypatch: pytest.MonkeyPatch) -> None:
    def lost(*args: object) -> None:
        raise psycopg.OperationalError("gone")

    upload()
    with monkeypatch.context() as patch:
        patch.setattr("app.core.audit.record", lost)
        run_all()
    assert list_documents(TEST_USER) == [] and listed()[0]["state"] == "waiting"
    end_waits()
    run_all()
    assert len(list_documents(TEST_USER)) == 1 and listed()[0]["state"] == "done"


def test_a_dead_job_started_again_is_saved_and_audited_once(monkeypatch: pytest.MonkeyPatch,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    with monkeypatch.context() as patch:
        model_down(patch, ModelMissingError)
        job_id = upload(name="secret-name.pdf")
        run_all()

    dead_jobs.main(["list"])
    dead_jobs.main(["start", str(job_id)])
    printed = capsys.readouterr().out
    assert f"{job_id}  model_missing" in printed and f"Job {job_id} started again." in printed and "secret-name" not in printed
    assert (listed()[0]["state"], listed()[0]["tries"], listed()[0]["code"]) == ("waiting", 0, None)

    run_all()
    assert listed()[0]["state"] == "done" and len(list_documents(TEST_USER)) == 1
    assert one("SELECT count(*) FROM audit_log WHERE user_id = %s AND action = 'owner_restart_job' AND thing_id = %s",
               TEST_USER, str(job_id)) == (1,)
    assert dead_jobs.start(job_id) == "not_dead"


def test_starting_by_code_starts_those_jobs_and_no_others(monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        model_down(patch, ModelMissingError)
        upload()
        run_all()
    with monkeypatch.context() as patch:
        model_down(patch)
        upload(pdf("05-mri-lumbar.pdf"), "other.pdf")
        run_every_try()

    dead_jobs.main(["start", "--code", "model_down"])

    assert {job["title"]: job["state"] for job in listed()} == {"knee.pdf": "dead", "other.pdf": "waiting"}


def test_a_dead_job_whose_file_has_an_unfinished_job_is_skipped() -> None:
    dead = upload()
    with connect() as conn:
        conn.execute("UPDATE jobs SET state = 'dead', code = 'save_failed', finished_at = now() WHERE id = %s", (dead,))
        conn.execute("INSERT INTO jobs (user_id, file_hash, original_name, state) VALUES (%s, %s, 'a.pdf', 'waiting')",
                     (TEST_USER, file_hash(pdf())))

    assert dead_jobs.start(dead) == "skipped"
    assert one("SELECT state FROM jobs WHERE id = %s", dead) == ("dead",)


def test_a_job_whose_file_is_gone_says_so(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    job_id = upload()
    waiting_file(file_hash(pdf())).unlink()
    run_all()
    assert f"job {job_id} failed: file_missing" in caplog.messages and f"job {job_id} done" not in caplog.messages
    assert (listed()[0]["code"], listed()[0]["message"]) == ("file_missing", "The file is missing. Upload it again.")


def test_a_worker_stopped_in_the_middle_saves_the_pdf_once_after_a_restart(monkeypatch: pytest.MonkeyPatch,
                                                                           models: Models) -> None:  # noqa: F811
    class Stopped(BaseException):
        pass

    def stop(conn: psycopg.Connection, *args: object, **kwargs: object) -> None:
        raise Stopped  # the document and chunks are written, not yet committed

    upload()
    with monkeypatch.context() as patch:
        patch.setattr("app.core.audit.record", stop)
        with pytest.raises(Stopped):
            worker.run_next(MODEL)
    assert list_documents(TEST_USER) == [] and listed()[0]["state"] == "running"

    worker.requeue_stopped()
    run_all()

    assert len(list_documents(TEST_USER)) == 1 and listed()[0]["state"] == "done" and listed()[0]["tries"] == 2
    assert [p.suffix for p in ingest.DOCS_DIR.rglob("*") if p.is_file()] == [".pdf"]


def test_a_job_whose_claim_lost_its_answer_is_still_taken_back(monkeypatch: pytest.MonkeyPatch) -> None:
    @contextmanager
    def lost(**kwargs: Any) -> Iterator[psycopg.Connection]:
        with connect(**kwargs) as conn:
            yield conn
        raise psycopg.OperationalError  # saved, but the worker never hears it

    upload()
    with monkeypatch.context() as patch:
        patch.setattr(worker, "connect", lost)
        with pytest.raises(psycopg.OperationalError):
            worker.claim()
    job = worker.in_hand.pop(threading.get_ident())

    worker.requeue_stopped(job)

    assert listed()[0]["state"] == "waiting"


def test_a_late_recovery_leaves_a_newer_try_or_another_threads_job(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "in_hand", {})
    upload()
    first = worker.claim()
    assert first is not None
    worker.requeue_stopped(first)
    second = worker.claim()
    assert second is not None

    worker.requeue_stopped(first)
    assert listed()[0]["state"] == "running"

    worker.in_hand[-1] = second  # another thread is on it
    worker.requeue_stopped(second)
    assert listed()[0]["state"] == "running"


def test_the_workers_threads_wait_their_turn_for_the_check_and_the_model(monkeypatch: pytest.MonkeyPatch,
                                                                         models: Models) -> None:  # noqa: F811
    real_check, real_fields = check_pdf_isolated, models.fields_of
    now = {"check": 0, "model": 0}
    most = dict(now)
    counting = threading.Lock()

    def counted(name: str, work: Callable[..., Any]) -> Callable[..., Any]:
        def run(*args: Any, **kwargs: Any) -> Any:
            with counting:
                now[name] += 1
                most[name] = max(most[name], now[name])
            try:
                time.sleep(0.05)
                return work(*args, **kwargs)
            finally:
                with counting:
                    now[name] -= 1
        return run

    monkeypatch.setattr(ingest, "check_pdf_isolated", counted("check", real_check))
    monkeypatch.setattr(ingest, "fields_of", counted("model", real_fields))

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda _: ingest.read_and_embed(pdf(), MODEL), range(5)))

    assert most["check"] <= MAX_CHILDREN and most["model"] == 1


def test_a_job_started_4_times_is_dead_and_keeps_its_file() -> None:
    upload()
    for _ in range(worker.MAX_TRIES):
        assert worker.claim() is not None
        worker.requeue_stopped()
    assert worker.claim() is None
    assert (listed()[0]["state"], listed()[0]["code"], listed()[0]["tries"]) == ("dead", "save_failed", 4)
    assert waiting_file(file_hash(pdf())).exists()

    upload()  # a new upload replaces the dead job
    assert [job["state"] for job in listed()] == ["waiting"]


def test_a_job_deleted_while_it_is_read_saves_nothing(monkeypatch: pytest.MonkeyPatch, models: Models) -> None:  # noqa: F811
    upload()

    def delete_then_read(chunks: object) -> object:
        with connect() as conn:
            conn.execute("DELETE FROM jobs WHERE user_id = %s", (TEST_USER,))
        return models.fields_of(chunks)

    monkeypatch.setattr(ingest, "fields_of", delete_then_read)
    run_all()
    assert list_documents(TEST_USER) == [] and listed() == []


def test_deleting_the_document_removes_its_job_and_its_file() -> None:
    upload()
    run_all()
    [document] = list_documents(TEST_USER)
    assert delete_document(document.id, TEST_USER)
    assert listed() == [] and not waiting_file(file_hash(pdf())).exists()


def test_another_user_cannot_see_the_job_and_their_job_keeps_the_shared_file() -> None:
    upload()
    other = f"test-{uuid.uuid4()}"
    try:
        theirs = jobs.submit(pdf(), "theirs.pdf", MODEL, other)
        assert isinstance(theirs, int)
        assert [job["id"] for job in listed()] != [theirs] and len(listed()) == 1
        worker.run_next(MODEL)  # mine
        [document] = list_documents(TEST_USER)
        delete_document(document.id, TEST_USER)
        assert waiting_file(file_hash(pdf())).exists()  # their job still needs it
    finally:
        remove_rows(other)


def test_a_file_that_cannot_be_written_leaves_no_job(monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(jobs, "write_file", full)
    response = client.post("/documents", files={"file": ("a.pdf", pdf(), "application/pdf")})
    assert response.status_code == 500 and response.json()["detail"]["code"] == "save_failed"
    assert listed() == []


def test_old_jobs_are_removed_and_an_unwritten_upload_goes_after_an_hour() -> None:
    sha = file_hash(pdf())
    jobs.new_job(sha, "a.pdf", TEST_USER)
    worker.clean_up()
    assert len(listed()) == 1
    with connect() as conn:
        conn.execute("UPDATE jobs SET created_at = now() - interval '2 hours' WHERE user_id = %s", (TEST_USER,))
    worker.clean_up()
    assert listed() == []

    upload()
    with connect() as conn:
        conn.execute("UPDATE jobs SET state = 'failed', finished_at = now() - interval '25 hours' WHERE user_id = %s", (TEST_USER,))
    assert listed() == []  # not shown, even before the worker removes it
    worker.clean_up()
    assert one("SELECT count(*) FROM jobs WHERE user_id = %s", TEST_USER) == (0,)


def test_the_worker_goes_on_after_an_error_and_takes_the_job_again(monkeypatch: pytest.MonkeyPatch, models: Models) -> None:  # noqa: F811
    upload()
    real = models.fields_of
    calls: list[int] = []

    def broken_once(chunks: object) -> object:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("made up")
        return real(chunks)

    class Idle(BaseException):
        pass

    def sleep(seconds: float) -> None:
        end_waits()
        if list_documents(TEST_USER):
            raise Idle  # the job is saved: leave the loop

    monkeypatch.setattr(ingest, "fields_of", broken_once)
    monkeypatch.setattr("app.ask_notes.worker.time.sleep", sleep)
    monkeypatch.setattr(worker, "install_log_redaction", lambda: None)
    with pytest.raises(Idle):
        worker.main()
    assert (listed()[0]["state"], listed()[0]["tries"]) == ("done", 2)


def test_a_dead_job_expires_while_the_queue_is_empty() -> None:
    upload()
    with connect() as conn:
        conn.execute("UPDATE jobs SET state = 'dead', finished_at = now() - interval '31 days' WHERE user_id = %s", (TEST_USER,))
    assert worker.run_next(MODEL) is False
    assert one("SELECT count(*) FROM jobs") == (0,) and not waiting_file(file_hash(pdf())).exists()


def test_a_failed_job_never_removes_a_saved_pdf_that_another_database_may_list(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(chunks: object) -> object:
        raise PdfRefused("unreadable")

    monkeypatch.setattr(ingest, "fields_of", refused)
    saved = ingest.final_path(file_hash(pdf()))
    ingest.write_file(saved, pdf())  # saved by the app on another database, which shares the folder
    upload()
    run_all()
    assert listed()[0]["state"] == "failed" and saved.read_bytes() == pdf()


@pytest.mark.parametrize("meanwhile", [
    "DELETE FROM jobs WHERE id = %s",
    "UPDATE jobs SET state = 'failed', finished_at = now() WHERE id = %s",
])
def test_a_shared_job_that_is_lost_before_the_file_is_written_is_replaced(monkeypatch: pytest.MonkeyPatch, meanwhile: str) -> None:
    real = jobs.new_job
    ids: list[int] = []

    def lost_once(sha: str, title: str, user_id: str, *limits: Any) -> int:
        ids.append(real(sha, title, user_id, *limits))
        if len(ids) == 1:
            with connect() as conn:
                conn.execute(meanwhile, (ids[0],))
        return ids[-1]

    monkeypatch.setattr(jobs, "new_job", lost_once)
    job_id = upload()
    assert len(ids) == 2 and job_id == ids[1]
    assert waiting_file(file_hash(pdf())).exists()
    assert one("SELECT state FROM jobs WHERE id = %s", job_id) == ("waiting",)


def test_a_pdf_whose_rename_failed_is_moved_into_place_from_its_waiting_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    saved = ingest.final_path(file_hash(pdf()))
    replace = os.replace

    def fail_the_final(source: Path, target: Path) -> None:
        if Path(target) == saved:
            raise PermissionError
        replace(source, target)

    upload()
    with monkeypatch.context() as patch:
        patch.setattr("app.ask_notes.ingest_document.os.replace", fail_the_final)
        worker.run_next(MODEL)
        assert not saved.exists() and waiting_file(file_hash(pdf())).exists()  # the only copy left is kept
    assert listed()[0]["state"] == "done"

    worker.clean_up()
    assert saved.read_bytes() == pdf() and not waiting_file(file_hash(pdf())).exists()


def test_a_waiting_file_that_cannot_be_removed_keeps_the_document(monkeypatch: pytest.MonkeyPatch) -> None:
    upload()
    run_all()
    [document] = list_documents(TEST_USER)
    ingest.write_file(waiting_file(file_hash(pdf())), pdf())
    unlink = Path.unlink

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if "queue" in self.parts:
            raise PermissionError
        unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    with pytest.raises(ingest.FileNotDeleted):
        delete_document(document.id, TEST_USER)
    assert len(list_documents(TEST_USER)) == 1 and len(listed()) == 1
    assert ingest.final_path(file_hash(pdf())).exists()


@pytest.mark.skipif(sys.platform != "linux", reason="the memory limit is Linux only; CI runs it")
def test_the_worker_goes_on_after_a_pdf_that_needs_too_much_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.ask_notes.pdf_check.check_pdf_isolated.__wrapped__.__defaults__", (60.0,))
    upload(heavy_pdf(), "heavy.pdf")
    upload()
    run_all()
    assert [(job["title"], job["state"], job["code"]) for job in listed()] == [
        ("knee.pdf", "done", None), ("heavy.pdf", "failed", "unreadable")]


def chunk_ids() -> list[object]:
    with connect() as conn:
        rows = conn.execute("SELECT c.id FROM chunks c JOIN documents d ON d.id = c.document_id WHERE d.user_id = %s ORDER BY c.id",
                            (TEST_USER,)).fetchall()
    return [row[0] for row in rows]


def test_the_same_job_run_twice_saves_once_with_no_second_model_call(models: Models) -> None:  # noqa: F811
    upload()
    job = worker.claim()
    assert job is not None
    worker.process(job, MODEL)
    saved = chunk_ids()

    worker.process(job, MODEL)

    assert len(list_documents(TEST_USER)) == 1 and chunk_ids() == saved and models.fields_calls == 1
    assert [found["state"] for found in listed()] == ["done"]


def test_a_job_for_a_file_already_saved_ends_done_with_no_model_call(models: Models) -> None:  # noqa: F811
    upload()
    run_all()
    sha = file_hash(pdf())
    job_id = jobs.new_job(sha, "again.pdf", TEST_USER)  # queued just before the first job saved the file
    assert jobs.store_file(job_id, sha, pdf(), TEST_USER)

    run_all()

    assert [found["state"] for found in listed()] == ["done", "done"]
    assert len(list_documents(TEST_USER)) == 1 and models.fields_calls == 1


def test_a_worker_stopped_right_after_the_save_does_not_take_the_job_again() -> None:
    upload()
    job = worker.claim()
    assert job is not None
    worker.process(job, MODEL)  # stopped here: nothing cleaned up

    worker.requeue_stopped()

    assert worker.claim() is None and listed()[0]["state"] == "done" and len(list_documents(TEST_USER)) == 1


def test_two_uploads_of_a_file_at_the_same_moment_are_one_job(monkeypatch: pytest.MonkeyPatch) -> None:
    together = threading.Barrier(2, timeout=10)

    def both_find_nothing(*args: Any) -> object:
        found = ingest.saved_again(*args)
        together.wait()
        return found

    monkeypatch.setattr(jobs, "saved_again", both_find_nothing)
    with ThreadPoolExecutor(2) as pool:
        first, second = [pool.submit(jobs.submit, pdf(), "knee.pdf", MODEL, TEST_USER) for _ in range(2)]
        assert first.result() == second.result()
    assert [found["state"] for found in listed()] == ["waiting"]


def test_an_upload_whose_job_was_removed_is_not_told_it_is_queued(monkeypatch: pytest.MonkeyPatch) -> None:
    new_job = jobs.new_job

    def removed_by_the_other_upload(*args: Any) -> int:
        job_id = new_job(*args)
        with connect() as conn:  # what the other upload does when it can't write the file
            conn.execute("DELETE FROM jobs WHERE id = %s AND user_id = %s", (job_id, TEST_USER))
        return job_id

    monkeypatch.setattr(jobs, "new_job", removed_by_the_other_upload)
    response = client.post("/documents", files={"file": ("knee.pdf", pdf(), "application/pdf")})

    assert response.status_code == 500 and response.json()["detail"]["code"] == "save_failed"
    assert listed() == []


def test_two_users_with_the_same_file_get_two_documents_and_one_file() -> None:
    upload()
    other = f"test-{uuid.uuid4()}"
    try:
        jobs.submit(pdf(), "theirs.pdf", MODEL, other)
        run_all()
        assert len(list_documents(TEST_USER)) == 1 and len(list_documents(other)) == 1
        assert [path.name for path in ingest.DOCS_DIR.rglob("*.pdf")] == [f"{file_hash(pdf())}.pdf"]
    finally:
        remove_rows(other)


def test_the_same_file_uploaded_after_a_failure_is_a_new_job(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(chunks: object) -> object:
        raise PdfRefused("unreadable")

    monkeypatch.setattr(ingest, "fields_of", refused)
    first = upload()
    run_all()

    assert upload() != first
    assert [found["state"] for found in listed()] == ["waiting", "failed"]


def test_the_cleanup_never_removes_a_saved_pdf_that_this_database_does_not_list() -> None:
    saved = ingest.final_path(file_hash(pdf()))
    ingest.write_file(saved, pdf())

    worker.clean_up()

    assert saved.read_bytes() == pdf()


def test_a_half_done_upload_goes_with_its_file_and_is_counted_in_the_log(caplog: pytest.LogCaptureFixture) -> None:
    sha = file_hash(pdf())
    jobs.new_job(sha, "secret-name.pdf", TEST_USER)
    ingest.write_file(waiting_file(sha), pdf())  # stopped after the file, before `waiting`
    with connect() as conn:
        conn.execute("UPDATE jobs SET created_at = now() - interval '2 hours' WHERE user_id = %s", (TEST_USER,))
    caplog.set_level(logging.INFO)

    worker.clean_up()

    assert listed() == [] and not waiting_file(sha).exists()
    assert "removed 1 half-done uploads" in caplog.text and "secret-name" not in caplog.text


def test_a_worker_takes_back_only_its_own_job() -> None:
    upload()
    upload(data=pdf("02-shoulder-letter.pdf"), name="02-shoulder-letter.pdf")
    first, second = worker.claim(), worker.claim()
    assert first is not None and second is not None
    worker.requeue_stopped(first)
    states = {int(str(row[0])): row[1] for row in (one("SELECT id, state FROM jobs WHERE id = %s", job.id) for job in (first, second))
              if row is not None}
    assert states == {first.id: "waiting", second.id: "running"}


def test_workers_at_once_read_different_pdfs(monkeypatch: pytest.MonkeyPatch, models: Models) -> None:  # noqa: F811
    upload()
    upload(data=pdf("02-shoulder-letter.pdf"), name="02-shoulder-letter.pdf")
    threads = [threading.Thread(target=run_all) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert len(list_documents(TEST_USER)) == 2
    assert [(job["state"], job["tries"]) for job in listed()] == [("done", 1), ("done", 1)]


@pytest.mark.parametrize(("argv", "workers"), [([], 1), (["--workers", "3"], 3)])
def test_the_number_of_workers_is_read_from_the_command(argv: list[str], workers: int) -> None:
    assert worker.workers_of(argv) == workers


class Left(BaseException):
    """The only way out of a worker's loop."""


def test_workers_3_starts_three_loops_and_only_one_cleans_the_log(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[bool] = []
    all_in = threading.Barrier(3, timeout=10)

    def work(embed_model: str, cleans_log: bool) -> None:
        started.append(cleans_log)
        all_in.wait()
        if cleans_log:
            raise Left

    for name in ("use_own_database_user", "install_log_redaction", "requeue_stopped", "clean_up"):
        monkeypatch.setattr(worker, name, lambda: None)
    monkeypatch.setattr("app.core.step_log.setup", lambda: None)
    monkeypatch.setattr("app.core.tracing.setup", lambda: None)
    monkeypatch.setattr(worker, "keep_reporting", lambda worker_id, stop: None)
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    monkeypatch.setattr(worker, "work", work)
    with pytest.raises(Left):
        worker.main(["--workers", "3"])
    assert sorted(started) == [False, False, True]


def test_a_crash_inside_a_workers_loop_requeues_only_its_own_job(monkeypatch: pytest.MonkeyPatch) -> None:
    upload()
    upload(data=pdf("02-shoulder-letter.pdf"), name="02-shoulder-letter.pdf")
    other = worker.claim()  # another worker is reading this one
    assert other is not None
    worker.in_hand[-1] = worker.in_hand.pop(threading.get_ident())
    crashed: list[int] = []

    def crash(job: worker.Claimed, embed_model: str) -> None:
        crashed.append(job.id)
        raise RuntimeError("made up")

    def sleep(seconds: float) -> None:
        if (one("SELECT state FROM jobs WHERE id = %s", crashed[0]) or ("",))[0] == "waiting":
            raise Left

    monkeypatch.setattr(worker, "process", crash)
    monkeypatch.setattr("app.ask_notes.worker.time.sleep", sleep)
    monkeypatch.setattr(worker, "claim", lambda real=worker.claim: None if crashed else real())
    with pytest.raises(Left):
        worker.work(MODEL, False)
    assert one("SELECT state FROM jobs WHERE id = %s", other.id) == ("running",)

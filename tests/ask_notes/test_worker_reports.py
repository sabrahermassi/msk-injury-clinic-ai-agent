"""The worker says it is alive, from its own thread, and a failed report does not end the reports."""

import threading

import psycopg
import pytest

from app.ask_notes import worker
from app.core.db import connect
from tests.ask_notes.test_writer import needs_db, two_users

__all__ = ["two_users"]


@needs_db
def test_a_report_is_saved_updated_and_old_ones_go(two_users: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM worker_reports")
        conn.execute("INSERT INTO worker_reports VALUES ('old', now() - interval '25 hours'),"
                     " ('recent', now() - interval '23 hours'), ('me', now() - interval '1 hour')")
    worker.report_alive("me")
    with connect() as conn:
        rows: dict[str, bool] = dict(conn.execute("SELECT worker_id, now() - seen_at < interval '1 minute' FROM worker_reports").fetchall())
        conn.execute("DELETE FROM worker_reports")
    assert rows == {"me": True, "recent": False}


def test_a_failed_report_does_not_end_the_reports(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    stop = threading.Event()
    tries: list[str] = []

    def report(worker_id: str) -> None:
        tries.append(worker_id)
        if len(tries) == 1:
            raise psycopg.OperationalError("secret connection details")
        stop.set()

    monkeypatch.setattr(worker, "report_alive", report)
    monkeypatch.setattr(worker, "REPORT_S", 0.0)
    worker.keep_reporting("me", stop)
    assert tries == ["me", "me"]
    assert "OperationalError" in caplog.text and "secret" not in caplog.text


def test_the_worker_starts_reporting_in_its_own_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    reported = threading.Event()
    seen: list[threading.Thread] = []

    def report(worker_id: str, stop: threading.Event) -> None:
        seen.append(threading.current_thread())
        reported.set()

    def end(embed_model: str, held: list[int]) -> bool:
        assert reported.wait(5)
        raise KeyboardInterrupt  # the only way out of the worker's loop

    for name in ("use_own_database_user", "install_log_redaction", "clean_query_log", "requeue_stopped", "clean_up"):
        monkeypatch.setattr(worker, name, lambda: None)
    monkeypatch.setattr("app.core.step_log.setup", lambda: None)
    monkeypatch.setattr("app.core.tracing.setup", lambda: None)
    monkeypatch.setenv("EMBED_MODEL", "embed")
    monkeypatch.setattr(worker, "keep_reporting", report)
    monkeypatch.setattr(worker, "run_next", end)
    with pytest.raises(KeyboardInterrupt):
        worker.main()
    assert seen[0].daemon and seen[0] is not threading.current_thread()

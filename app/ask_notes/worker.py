"""The worker: reads the PDFs that wait in the jobs table.

    uv run --env-file .env python -m app.ask_notes.worker [--workers 3]

`--workers` reads that many PDFs at once. The model still answers one request at a time, so only the PDF reading gains.

It runs as WORKER_DATABASE_URL's user when that is set (setup_db creates it), else as DATABASE_URL's.
Run one of these processes only. When it starts, it puts a job left `running` back to `waiting`, to be taken again at once.
A temporary failure is tried again after a wait; the last try makes the job `dead` (dead_jobs.py starts it again).
"""

import argparse
import logging
import os
import random
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Literal

import psycopg

from app.ask_notes.ingest_document import ingest_document, queued_path, remove_unused
from app.ask_notes.pdf_check import PdfRefused
from app.core import step_log, tracing
from app.core.db import connect
from app.core.env import require_env
from app.core.model_call import ModelMissingError
from app.core.redact import install_log_redaction

logger = logging.getLogger(__name__)

MAX_WORKERS = 8  # each one reading a PDF can take 220 MB more on Linux
IDLE_S = 2.0  # how often an idle worker looks for a job
MAX_TRIES = 4  # a job started this often without finishing is `dead`
WAITS_S = (30, 120, 600)  # before the 2nd, 3rd and 4th try
LOG_DAYS = 30  # query log rows older than this are deleted; eval rows stay
LOG_CLEAN_UP_S = 24 * 60 * 60
REPORT_S = 20.0  # how often the worker says it is alive; the ready check allows 60 s
JITTER = 0.2  # each wait is up to this much shorter or longer, so jobs don't all come back at once
RETRIED = {"model_down", "fields_failed", "save_failed"}  # every other refusal gives the same answer each time
in_hand: dict[int, "Claimed"] = {}  # thread id -> the job that thread is on


@dataclass(frozen=True)
class Claimed:
    id: int
    user_id: str
    file_hash: str
    original_name: str
    tries: int  # this one included


class JobGone(Exception):
    """The job is no longer `running`, so what was read is not saved."""


def requeue_stopped(job: Claimed | None = None) -> None:
    """A job still `running` was left by a worker that stopped. Every user's, when the process starts; else only this try of
    `job`, and not one another thread is on: a claim whose commit failed can be taken again with the same try number."""
    job_id = tries = None
    if job is not None:
        if any(other.id == job.id for thread, other in list(in_hand.items()) if thread != threading.get_ident()):
            return
        job_id, tries = job.id, job.tries
    with connect(with_vectors=False) as conn:
        conn.execute(
            "UPDATE jobs SET state = 'dead', code = 'save_failed', finished_at = now()"
            " WHERE state = 'running' AND tries >= %s AND id = coalesce(%s::bigint, id) AND tries = coalesce(%s::int, tries)",
            (MAX_TRIES, job_id, tries),
        )
        conn.execute(
            "UPDATE jobs SET state = 'waiting'"
            " WHERE state = 'running' AND id = coalesce(%s::bigint, id) AND tries = coalesce(%s::int, tries)",
            (job_id, tries),
        )


def clean_up() -> None:
    """Remove every user's old jobs (unwritten uploads after 1 hour, finished after 24 hours, dead after 30 days),
    then each waiting file that no job needs any more."""
    with connect(with_vectors=False) as conn:
        removed = conn.execute(
            "DELETE FROM jobs WHERE (state = 'uploading' AND created_at < now() - interval '1 hour')"
            " OR (state IN ('done', 'failed') AND finished_at < now() - interval '24 hours')"
            " OR (state = 'dead' AND finished_at < now() - interval '30 days') RETURNING state"
        ).fetchall()
        files = list(queued_path(conn, "any").parent.glob("*.pdf"))
        rows = conn.execute("SELECT file_hash FROM jobs WHERE state IN ('uploading', 'waiting', 'running', 'dead')").fetchall()
    for sha in sorted({path.stem for path in files} - {str(row[0]) for row in rows}):
        remove_unused(sha)
    if half_done := sum(row[0] == "uploading" for row in removed):
        logger.info("removed %s half-done uploads", half_done)


def clean_query_log() -> None:
    """Delete every user's old rows. A failure (setup_db not run again) is logged and must not stop the jobs."""
    try:
        with connect(with_vectors=False) as conn:
            removed = conn.execute(
                "DELETE FROM query_log WHERE run_id IS NULL AND feature <> 'eval' AND created_at < now() - make_interval(days => %s)", (LOG_DAYS,)
            ).rowcount
    except psycopg.Error as error:
        logger.warning("old query log rows not deleted: %s", type(error).__name__)
        return
    if removed:
        logger.info("deleted %s old query log rows", removed)


def report_alive(worker_id: str) -> None:
    """Save that this worker is alive now, and remove reports older than a day."""
    with connect(with_vectors=False) as conn:
        conn.execute(
            "INSERT INTO worker_reports (worker_id, seen_at) VALUES (%s, now())"
            " ON CONFLICT (worker_id) DO UPDATE SET seen_at = now()", (worker_id,))
        conn.execute("DELETE FROM worker_reports WHERE seen_at < now() - interval '1 day'")


def keep_reporting(worker_id: str, stop: threading.Event) -> None:
    """Report until `stop` is set, in its own thread, so it goes on while a PDF is read."""
    while True:
        try:
            report_alive(worker_id)
        except Exception as error:  # noqa: BLE001 - a failed report must not end the reports
            logger.warning("worker report not saved: %s", type(error).__name__)
        if stop.wait(REPORT_S):
            return


def claim() -> Claimed | None:
    """Take the oldest waiting job. The one query with no user filter that reads a job."""
    with connect(with_vectors=False) as conn:
        row = conn.execute(
            "UPDATE jobs SET state = 'running', tries = tries + 1 WHERE id ="
            " (SELECT id FROM jobs WHERE state = 'waiting' AND next_try_at <= now()"
            " ORDER BY created_at, id FOR UPDATE SKIP LOCKED LIMIT 1)"
            " RETURNING id, user_id, file_hash, original_name, tries"
        ).fetchone()
        job = None if row is None else Claimed(int(row[0]), str(row[1]), str(row[2]), str(row[3]), int(row[4]))
        if job is not None:  # before the commit: if its answer is lost, the job is still known and can be requeued
            in_hand[threading.get_ident()] = job
    return job


def fail(job: Claimed, code: str, state: Literal["failed", "dead"] = "failed") -> None:
    """The job is not saved and will not be tried again by itself. A failed job's file goes, unless something else
    needs it; a dead one keeps it, so the owner can start it again."""
    with connect(with_vectors=False) as conn:
        conn.execute(
            "UPDATE jobs SET state = %s, code = %s, finished_at = now() WHERE id = %s AND user_id = %s AND state = 'running'",
            (state, code, job.id, job.user_id),
        )
    remove_unused(job.file_hash)
    logger.info("job %s %s: %s", job.id, state, code)


def retry(job: Claimed, code: str) -> None:
    """A temporary failure: wait and try again, or `dead` after the last try."""
    if job.tries >= MAX_TRIES:
        fail(job, code, "dead")
        return
    wait = WAITS_S[job.tries - 1] * random.uniform(1 - JITTER, 1 + JITTER)
    with connect(with_vectors=False) as conn:
        conn.execute(
            "UPDATE jobs SET state = 'waiting', next_try_at = now() + make_interval(secs => %s)"
            " WHERE id = %s AND user_id = %s AND state = 'running'",
            (wait, job.id, job.user_id),
        )
    logger.info("job %s will be tried again in %.0f s: %s", job.id, wait, code)


def read_and_save(job: Claimed, embed_model: str) -> bool:
    """Read one job's PDF and save it. The document, its chunks and the job's `done` are one transaction.
    False if the job failed here because its file is gone."""
    try:
        with connect(with_vectors=False) as conn:
            path = queued_path(conn, job.file_hash)
        data = path.read_bytes()
    except FileNotFoundError:
        fail(job, "file_missing")
        return False

    def finish(conn: psycopg.Connection, document_id: int, chunks: int, blank_pages: list[int]) -> None:
        done = conn.execute(
            "UPDATE jobs SET state = 'done', document_id = %s, chunk_count = %s, blank_pages = %s, finished_at = now()"
            " WHERE id = %s AND user_id = %s AND state = 'running'",
            (document_id, chunks, blank_pages, job.id, job.user_id),
        )
        if done.rowcount == 0:
            raise JobGone

    ingest_document(data, job.original_name, embed_model, job.user_id, finish)
    return True


def process(job: Claimed, embed_model: str) -> None:
    """One try of a job, and what becomes of it."""
    with tracing.step("pdf_job") as traced:
        traced.note(job_id=job.id)
        try_job(job, embed_model, traced)


def try_job(job: Claimed, embed_model: str, traced: tracing.Step) -> None:
    try:
        saved = read_and_save(job, embed_model)
    except PdfRefused as error:
        traced.failed(error)
        if isinstance(error.__cause__, ModelMissingError):  # waiting can't install it
            fail(job, "model_missing", "dead")
        elif error.code in RETRIED:
            retry(job, error.code)
        else:
            fail(job, error.code)
    except JobGone:
        logger.info("job %s is gone: nothing saved", job.id)
    except Exception as error:  # noqa: BLE001 - counted as a failed save; only the type is logged
        traced.failed(error)
        logger.error("job %s: %s", job.id, type(error).__name__)
        retry(job, "save_failed")
    else:
        if saved:
            logger.info("job %s done", job.id)


def run_next(embed_model: str) -> bool:
    """Process one waiting job, if any, then clean up: old jobs expire also while the queue is empty."""
    job = claim()
    if job is not None:
        process(job, embed_model)
        in_hand.pop(threading.get_ident(), None)
    clean_up()
    return job is not None


def use_own_database_user() -> None:
    """Every connection this process opens from here on is the worker's user, when one is set.
    The other database addresses are dropped, so the process that parses the PDF does not inherit them."""
    if url := os.environ.get("WORKER_DATABASE_URL"):  # noqa: TID251 - optional
        os.environ["DATABASE_URL"] = url  # noqa: TID251 - connect() reads it, and this process does nothing else
    for name in ("ADMIN_DATABASE_URL", "READER_DATABASE_URL", "WORKER_DATABASE_URL"):
        os.environ.pop(name, None)  # noqa: TID251 - nothing in this process reads them again


def work(embed_model: str, cleans_log: bool) -> None:
    """One worker's loop. One of them also deletes old query log rows."""
    log_cleaned = float("-inf")
    while True:
        try:
            if cleans_log and time.monotonic() - log_cleaned >= LOG_CLEAN_UP_S:
                log_cleaned = time.monotonic()
                clean_query_log()
            if failed := in_hand.get(threading.get_ident()):
                requeue_stopped(failed)  # tried again, at most MAX_TRIES times
                in_hand.pop(threading.get_ident(), None)
            if run_next(embed_model):
                continue
        except Exception as error:  # noqa: BLE001 - one bad job, or a database that is down, must not stop the worker
            logger.error("worker: %s", type(error).__name__)
        time.sleep(IDLE_S)


def workers_of(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Read the PDFs that wait in the jobs table.")
    parser.add_argument("--workers", type=int, default=1, choices=range(1, MAX_WORKERS + 1), help="PDFs read at once")
    return int(parser.parse_args(argv).workers)


def main(argv: list[str] | None = None) -> None:
    workers = workers_of(argv or [])
    use_own_database_user()
    install_log_redaction()
    step_log.setup()
    tracing.setup()
    embed_model = require_env("EMBED_MODEL")
    logger.info("worker started, %s at once", workers)
    # A random id: a computer's name can hold its owner's name.
    threading.Thread(target=keep_reporting, args=(uuid.uuid4().hex, threading.Event()), daemon=True).start()
    while True:  # before any worker takes a job, so only a stopped process's jobs are taken back
        try:
            requeue_stopped()
            clean_up()
            break
        except Exception as error:  # noqa: BLE001 - a database that is down must not stop the worker
            logger.error("worker: %s", type(error).__name__)
            time.sleep(IDLE_S)
    for _ in range(workers - 1):
        threading.Thread(target=work, args=(embed_model, False), daemon=True).start()
    work(embed_model, True)


if __name__ == "__main__":
    main(sys.argv[1:])

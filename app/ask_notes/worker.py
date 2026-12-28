"""The worker: reads the PDFs that wait in the jobs table, one at a time, because one Ollama answers one request at a time.

    uv run --env-file .env python -m app.ask_notes.worker

It runs as WORKER_DATABASE_URL's user when that is set (setup_db creates it), else as DATABASE_URL's.
Run one only. When it starts, it puts a job left `running` back to `waiting`.
"""

import logging
import os
import time
from dataclasses import dataclass

import psycopg

from app.ask_notes.ingest_document import ingest_document, queued_path, remove_unused
from app.ask_notes.pdf_check import PdfRefused
from app.core import step_log
from app.core.db import connect
from app.core.env import require_env
from app.core.redact import install_log_redaction

logger = logging.getLogger(__name__)

IDLE_S = 2.0  # how often an idle worker looks for a job
MAX_TRIES = 4  # a job started this often without finishing is `dead`


@dataclass(frozen=True)
class Claimed:
    id: int
    user_id: str
    file_hash: str
    original_name: str


class JobGone(Exception):
    """The job is no longer `running`, so what was read is not saved."""


def requeue_stopped() -> None:
    """A job still `running` was left by a worker that stopped. Every user's: there is one worker."""
    with connect(with_vectors=False) as conn:
        conn.execute(
            "UPDATE jobs SET state = 'dead', code = 'save_failed', finished_at = now() WHERE state = 'running' AND tries >= %s",
            (MAX_TRIES,),
        )
        conn.execute("UPDATE jobs SET state = 'waiting' WHERE state = 'running'")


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


def claim() -> Claimed | None:
    """Take the oldest waiting job. The one query with no user filter that reads a job."""
    with connect(with_vectors=False) as conn:
        row = conn.execute(
            "UPDATE jobs SET state = 'running', tries = tries + 1 WHERE id ="
            " (SELECT id FROM jobs WHERE state = 'waiting' ORDER BY created_at, id FOR UPDATE SKIP LOCKED LIMIT 1)"
            " RETURNING id, user_id, file_hash, original_name"
        ).fetchone()
    return None if row is None else Claimed(int(row[0]), str(row[1]), str(row[2]), str(row[3]))


def fail(job: Claimed, code: str) -> None:
    """The job is not saved and will not be tried again: its file goes, unless something else needs it."""
    with connect(with_vectors=False) as conn:
        conn.execute(
            "UPDATE jobs SET state = 'failed', code = %s, finished_at = now() WHERE id = %s AND user_id = %s AND state = 'running'",
            (code, job.id, job.user_id),
        )
    remove_unused(job.file_hash)
    logger.info("job %s failed: %s", job.id, code)


def process(job: Claimed, embed_model: str) -> None:
    """Read one job's PDF and save it. The document, its chunks and the job's `done` are one transaction."""
    try:
        with connect(with_vectors=False) as conn:
            path = queued_path(conn, job.file_hash)
        data = path.read_bytes()
    except FileNotFoundError:
        fail(job, "file_missing")
        return

    def finish(conn: psycopg.Connection, document_id: int, chunks: int, blank_pages: list[int]) -> None:
        done = conn.execute(
            "UPDATE jobs SET state = 'done', document_id = %s, chunk_count = %s, blank_pages = %s, finished_at = now()"
            " WHERE id = %s AND user_id = %s AND state = 'running'",
            (document_id, chunks, blank_pages, job.id, job.user_id),
        )
        if done.rowcount == 0:
            raise JobGone

    try:
        ingest_document(data, job.original_name, embed_model, job.user_id, finish)
    except PdfRefused as error:
        fail(job, error.code)
    except JobGone:
        logger.info("job %s is gone: nothing saved", job.id)
    else:
        logger.info("job %s done", job.id)


def run_next(embed_model: str) -> bool:
    """Process one waiting job, if any, then clean up: old jobs expire also while the queue is empty."""
    job = claim()
    if job is not None:
        process(job, embed_model)
    clean_up()
    return job is not None


def use_own_database_user() -> None:
    """Every connection this process opens from here on is the worker's user, when one is set.
    The other database addresses are dropped, so the process that parses the PDF does not inherit them."""
    if url := os.environ.get("WORKER_DATABASE_URL"):  # noqa: TID251 - optional
        os.environ["DATABASE_URL"] = url  # noqa: TID251 - connect() reads it, and this process does nothing else
    for name in ("ADMIN_DATABASE_URL", "READER_DATABASE_URL", "WORKER_DATABASE_URL"):
        os.environ.pop(name, None)  # noqa: TID251 - nothing in this process reads them again


def main() -> None:
    use_own_database_user()
    install_log_redaction()
    step_log.setup()
    embed_model = require_env("EMBED_MODEL")
    stopped = True  # a job may be left `running`
    logger.info("worker started")
    while True:
        try:
            if stopped:
                requeue_stopped()
                clean_up()
                stopped = False
            if run_next(embed_model):
                continue
        except Exception as error:  # noqa: BLE001 - one bad job, or a database that is down, must not stop the worker
            logger.error("worker: %s", type(error).__name__)
            stopped = True  # the job it was on is tried again, at most MAX_TRIES times
        time.sleep(IDLE_S)


if __name__ == "__main__":
    main()

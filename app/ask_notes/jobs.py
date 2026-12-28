"""PDF jobs, the web side: an upload saves a job and the file, and answers at once. The worker (worker.py) reads it.

Lock order everywhere: a job's row first, then its file's lock. The other order can deadlock with an account delete.
Logs hold the job's id, never the file name.
"""

import logging
from datetime import datetime
from typing import Literal

import psycopg
from pydantic import BaseModel

from app.ask_notes.ingest_document import (
    UploadResult,
    clean_title,
    file_hash,
    lock_file,
    queued_path,
    remove_unused,
    saved_again,
    write_file,
)
from app.ask_notes.pdf_check import REFUSALS, PdfRefused, check_bytes
from app.core.db import connect

logger = logging.getLogger(__name__)

State = Literal["uploading", "waiting", "running", "done", "failed", "dead"]

# What the page shows for a job that was not saved: an upload's refusals, and the two only a job can have.
MESSAGES = {code: message for code, (_, message) in REFUSALS.items()} | {
    "file_missing": "The file is missing. Upload it again.",
    "model_missing": "A model the app needs is not installed, so nothing was saved. Ask the owner to install it, then upload again.",
}


class Job(BaseModel):
    id: int
    title: str
    state: State
    code: str | None
    message: str | None  # the words for `code`
    document_id: int | None
    chunks: int | None
    blank_pages: list[int]
    tries: int
    created_at: datetime


def submit(data: bytes, original_name: str | None, embed_model: str, user_id: str) -> UploadResult | int:
    """Take an upload: the saved document if this file is already searchable, else the id of the job that will read it."""
    check_bytes(data)  # empty, not a PDF, over 10 MB: no job for these
    sha = file_hash(data)
    again = saved_again(data, sha, embed_model, user_id)
    if again is not None:
        return again
    try:
        for _ in range(2):  # a second try: the job shared with another upload of this file can vanish or fail
            job_id = new_job(sha, clean_title(original_name), user_id)
            if store_file(job_id, sha, data, user_id):
                return job_id
    except (psycopg.Error, OSError) as error:
        logger.error("upload not queued: %s", type(error).__name__)
        raise PdfRefused("save_failed") from error
    logger.error("upload not queued: its job is gone")
    raise PdfRefused("save_failed")


def new_job(sha: str, title: str, user_id: str) -> int:
    """A job for this file, or the one already waiting for it. It replaces a dead one."""
    with connect(with_vectors=False) as conn:
        conn.execute("DELETE FROM jobs WHERE user_id = %s AND file_hash = %s AND state = 'dead'", (user_id, sha))
        row = conn.execute(
            "INSERT INTO jobs (user_id, file_hash, original_name, state) VALUES (%s, %s, %s, 'uploading')"
            " ON CONFLICT (user_id, file_hash) WHERE state IN ('uploading', 'waiting', 'running')"
            " DO UPDATE SET state = jobs.state RETURNING id",  # an update that changes nothing, so the old id comes back
            (user_id, sha, title),
        ).fetchone()
    assert row is not None
    return int(row[0])


def store_file(job_id: int, sha: str, data: bytes, user_id: str) -> bool:
    """Write the file of an `uploading` job and make it `waiting`. If the file can't be written, the job is removed.
    False if the job is gone or ended without saving, so this upload needs another one."""
    try:
        with connect(with_vectors=False) as conn:
            uploading = conn.execute(
                "SELECT 1 FROM jobs WHERE id = %s AND user_id = %s AND state = 'uploading' FOR UPDATE", (job_id, user_id)
            ).fetchone()
            if uploading is None:  # an earlier upload of this file got here first
                row = conn.execute("SELECT state FROM jobs WHERE id = %s AND user_id = %s", (job_id, user_id)).fetchone()
                return row is not None and row[0] in ("waiting", "running", "done")
            lock_file(conn, sha)
            write_file(queued_path(conn, sha), data)
            conn.execute("UPDATE jobs SET state = 'waiting' WHERE id = %s AND user_id = %s", (job_id, user_id))
        return True
    except (psycopg.Error, OSError):
        with connect(with_vectors=False) as conn:
            conn.execute("DELETE FROM jobs WHERE id = %s AND user_id = %s AND state = 'uploading'", (job_id, user_id))
        remove_unused(sha)
        raise


def list_jobs(user_id: str) -> list[Job]:
    """This user's unfinished jobs, those that ended in the last 24 hours, and dead ones for 30 days. Newest first."""
    with connect(with_vectors=False, read_limits=True) as conn:
        rows = conn.execute(
            "SELECT id, original_name, state, code, document_id, chunk_count, blank_pages, tries, created_at FROM jobs"
            " WHERE user_id = %s AND (state IN ('uploading', 'waiting', 'running')"
            " OR (state IN ('done', 'failed') AND finished_at > now() - interval '24 hours')"
            " OR (state = 'dead' AND finished_at > now() - interval '30 days'))"
            " ORDER BY created_at DESC, id DESC",
            (user_id,),
        ).fetchall()
    return [
        Job(id=row[0], title=row[1], state=row[2], code=row[3], message=MESSAGES.get(row[3]), document_id=row[4],
            chunks=row[5], blank_pages=row[6] or [], tries=row[7], created_at=row[8])
        for row in rows
    ]

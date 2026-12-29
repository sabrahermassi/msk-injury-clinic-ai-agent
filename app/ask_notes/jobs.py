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
    final_path,
    lock_file,
    queued_path,
    remove_unused,
    saved_again,
    write_file,
)
from app.ask_notes.pdf_check import CLINIC, CLINIC_MESSAGES, REFUSALS, PdfRefused, check_bytes, limits_of
from app.core import audit, rate_limits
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


def submit(data: bytes, original_name: str | None, embed_model: str, user_id: str, limited: bool = False,
           actor_id: str | None = None) -> UploadResult | int:
    """Take an upload: the saved document if this file is already searchable, else the id of the job that will read it.
    `limited` is for the web page: a new file counts against the upload and library limits. Owner commands have none.
    `actor_id` is the staff member uploading for a patient (`user_id`): the upload limit and the audit row are theirs."""
    check_bytes(data, limits_of(user_id))  # empty, not a PDF, too large: no job for these
    sha = file_hash(data)
    again = saved_again(data, sha, embed_model, user_id)
    if again is not None:
        if actor_id is not None:
            with connect(with_vectors=False) as conn:
                # no job for a saved file: this row holds the document's id, the others the job's
                audit.record(conn, "pdf_uploaded", actor_id, again.document.id, "already_saved", user_id)
        return again
    try:
        for _ in range(2):  # a second try: the job shared with another upload of this file can vanish or fail
            counted: list[int] = []
            try:
                job_id = new_job(sha, clean_title(original_name), user_id, len(data) if limited else None, counted, actor_id)
                if store_file(job_id, sha, data, user_id, actor_id):
                    return job_id
            except BaseException:
                rate_limits.give_back(counted)
                raise
            rate_limits.give_back(counted)
    except (psycopg.Error, OSError) as error:
        logger.error("upload not queued: %s", type(error).__name__)
        raise PdfRefused("save_failed") from error
    logger.error("upload not queued: its job is gone")
    raise PdfRefused("save_failed")


def check_library(conn: psycopg.Connection, user_id: str, size: int) -> None:
    """Refuse a new file when the saved documents and unfinished jobs are at the limit: this account's, or for a
    patient all patients' together. Sizes come from the files."""
    limits = limits_of(user_id)
    most_files, most_bytes = rate_limits.kept_limits(clinic=limits == CLINIC)
    if limits == CLINIC:
        # All patients on purpose: the clinic has one library. Only file hashes are read.
        saved =conn.execute("SELECT d.file_hash FROM documents d JOIN patients p ON p.id = d.user_id").fetchall()
        waiting = conn.execute(
            "SELECT j.file_hash FROM jobs j JOIN patients p ON p.id = j.user_id"
            " WHERE j.state IN ('uploading', 'waiting', 'running')"
        ).fetchall()
    else:
        saved = conn.execute("SELECT file_hash FROM documents WHERE user_id = %s", (user_id,)).fetchall()
        waiting = conn.execute(
            "SELECT file_hash FROM jobs WHERE user_id = %s AND state IN ('uploading', 'waiting', 'running')", (user_id,)
        ).fetchall()
    files = [final_path(row[0]) for row in saved] + [queued_path(conn, row[0]) for row in waiting]
    kept = sum(path.stat().st_size for path in files if path.is_file())
    if len(files) >= most_files or kept + size > most_bytes:
        raise PdfRefused("library_full", limits)


def new_job(sha: str, title: str, user_id: str, size: int | None = None, counted: list[int] | None = None,
            actor_id: str | None = None) -> int:
    """A job for this file, or the one already waiting for it. It replaces a dead one.
    With a size, a new job must fit the limits. What it counted goes into `counted`, to give back if the file is not stored."""
    with connect(with_vectors=False) as conn:
        if size is not None:
            # One upload to a library at a time gets here, so two can't both take the last place. The clinic has one library.
            clinic = limits_of(user_id) == CLINIC
            library = "library:clinic" if clinic else f"library:{user_id}"
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (library,))
            waiting = conn.execute(
                "SELECT 1 FROM jobs WHERE user_id = %s AND file_hash = %s AND state IN ('uploading', 'waiting', 'running')",
                (user_id, sha),
            ).fetchone()
            if waiting is None:  # the same file again is the same job: not a new upload
                check_library(conn, user_id, size)
                uploads = rate_limits.CLINIC_UPLOADS if clinic else rate_limits.UPLOADS
                ids = rate_limits.count(rate_limits.of_user(uploads, actor_id or user_id))
                if counted is not None:
                    counted.extend(ids)
        conn.execute("DELETE FROM jobs WHERE user_id = %s AND file_hash = %s AND state = 'dead'", (user_id, sha))
        row = conn.execute(
            "INSERT INTO jobs (user_id, file_hash, original_name, state) VALUES (%s, %s, %s, 'uploading')"
            " ON CONFLICT (user_id, file_hash) WHERE state IN ('uploading', 'waiting', 'running')"
            " DO UPDATE SET state = jobs.state RETURNING id",  # an update that changes nothing, so the old id comes back
            (user_id, sha, title),
        ).fetchone()
    assert row is not None
    return int(row[0])


def store_file(job_id: int, sha: str, data: bytes, user_id: str, actor_id: str | None = None) -> bool:
    """Write the file of an `uploading` job and make it `waiting`. If the file can't be written, the job is removed.
    False if the job is gone or ended without saving, so this upload needs another one.
    A staff member's upload is recorded in the same transaction: the worker's row names no staff member."""
    try:
        with connect(with_vectors=False) as conn:
            if actor_id is not None:
                audit.lock_user(conn, user_id)  # before the job's row, in the order a patient's removal locks them
            uploading = conn.execute(
                "SELECT 1 FROM jobs WHERE id = %s AND user_id = %s AND state = 'uploading' FOR UPDATE", (job_id, user_id)
            ).fetchone()
            if uploading is None:  # an earlier upload of this file got here first
                row = conn.execute("SELECT state FROM jobs WHERE id = %s AND user_id = %s", (job_id, user_id)).fetchone()
                taken = row is not None and row[0] in ("waiting", "running", "done")
                if taken and actor_id is not None:
                    audit.record(conn, "pdf_uploaded", actor_id, job_id, patient_id=user_id)
                return taken
            lock_file(conn, sha)
            write_file(queued_path(conn, sha), data)
            conn.execute("UPDATE jobs SET state = 'waiting' WHERE id = %s AND user_id = %s", (job_id, user_id))
            if actor_id is not None:
                audit.record(conn, "pdf_uploaded", actor_id, job_id, patient_id=user_id)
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
    messages = MESSAGES | CLINIC_MESSAGES if limits_of(user_id) == CLINIC else MESSAGES
    return [
        Job(id=row[0], title=row[1], state=row[2], code=row[3], message=messages.get(row[3]), document_id=row[4],
            chunks=row[5], blank_pages=row[6] or [], tries=row[7], created_at=row[8])
        for row in rows
    ]

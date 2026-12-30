"""Project 4.2, Medical PDFs: save a document, list it, fix its fields, find its file, delete it.

`ingest_document` is the upload, step by step, from docs/redesign/pdf-ingestion-spec.md ("The upload, step by step"): the
cheap checks, the same-hash check, the text check and layout (in a child process), the chunks, the 8 fields, the vectors, then one
transaction for the document and its chunks, and the file renamed to its final name after the commit. Running it twice on the same
file changes nothing. The worker (worker.py) runs it for each job. Nothing is half saved: every refusal leaves the database and data/docs/ as they were.

The file's name and text are never logged or put in an error: logs hold ids and counts only. The original file name is stored as
text (the title) and never used as a path; the path is always built from the hash.
"""

import hashlib
import logging
import os
import secrets
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Literal

import psycopg
from pydantic import BaseModel

from app.ask_notes.pdf_check import (
    JOURNAL,
    MAX_CHILDREN,
    Limits,
    PdfRefused,
    PdfText,
    check_bytes,
    check_pdf_isolated,
    limits_of,
)
from app.ask_notes.pdf_chunker import chunk_pdf, join_small_chunks
from app.ask_notes.pdf_fields import DocumentFields, FieldsFailed, fields_of
from app.ask_notes.pdf_prefix import texts_to_embed
from app.core import audit, tracing
from app.core.cards import forget_card_questions
from app.core.db import connect
from app.core.embed import embed_documents
from app.core.model_call import ModelUnavailableError
from app.core.step_log import logged

logger = logging.getLogger(__name__)

ROOT = Path(__file__).parents[2]
DOCS_DIR = ROOT / "data" / "docs"  # git-ignored; written here, never listed or read by the code that checks or logs
EMBED_BATCH = 32  # chunks sent to the embedding model in one call
LEFTOVER_AGE_S = 3600  # an upload takes minutes at most, so a .tmp file this old belongs to a process that died
TITLE_MAX = 200  # the stored title (the original file name) is cut here
NO_TITLE = "document.pdf"

DocType = Literal["report", "letter", "lab_result"]

# Run inside the save's transaction with (conn, document id, chunks, blank pages): if it raises, nothing is saved.
Finish = Callable[[psycopg.Connection, int, int, list[int]], None]


class Document(BaseModel):
    """What the upload, the list and the fix return: one shape. The patient's name is never in it."""

    id: int
    title: str
    page_count: int
    doc_date: date | None
    doctor: str | None
    clinic: str | None
    diagnosis: str | None
    medications: str | None
    follow_ups: str | None
    body_part: str | None
    doc_type: DocType | None


class UploadResult(BaseModel):
    document: Document
    created: bool  # False: its document was already there (a new EMBED_MODEL still adds chunks)
    chunks: int
    blank_pages: list[int] = []  # page numbers (from 1) with no text: not searchable


class DocumentFieldValues(BaseModel):
    """The 8 fields as they are saved: the fix route's body, once validated."""

    doc_date: date | None
    doctor: str | None
    clinic: str | None
    diagnosis: str | None
    medications: str | None
    follow_ups: str | None
    body_part: str | None
    doc_type: DocType | None


COLUMNS = (
    "d.id, d.original_name, d.page_count, d.doc_date, d.doctor, d.clinic, d.diagnosis, d.medications, d.follow_ups,"
    " d.body_part, d.doc_type"
)


def to_document(row: tuple[object, ...]) -> Document:
    return Document.model_validate(dict(zip(Document.model_fields, row, strict=True)))


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def final_path(sha: str) -> Path:
    return DOCS_DIR / f"{sha}.pdf"


def queued_path(conn: psycopg.Connection, sha: str) -> Path:
    """Where a job's file waits to be read."""
    # A folder per database: the real and eval databases share DOCS_DIR, and neither can see the other's jobs.
    return DOCS_DIR / "queue" / conn.info.dbname / f"{sha}.pdf"


def stored_path(sha: str) -> str:
    return f"data/docs/{sha}.pdf"  # relative to the project folder, as `documents.file_path` says


def clean_title(name: str | None) -> str:
    """The upload's file name as the title: no NUL (Postgres can't hold it), no path part, cut to TITLE_MAX. Text only."""
    title = (name or "").replace("\x00", "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return title[:TITLE_MAX] or NO_TITLE


@logged
def saved_document(sha: str, embed_model: str, user_id: str) -> tuple[Document, int] | None:
    """The document with this hash and how many chunks it has for this embedding model, or None."""
    with connect(read_limits=True) as conn:
        row = conn.execute(
            f"SELECT {COLUMNS}, (SELECT count(*) FROM chunks c WHERE c.document_id = d.id AND c.embed_model = %s)"
            " FROM documents d WHERE d.user_id = %s AND d.file_hash = %s",
            (embed_model, user_id, sha),
        ).fetchone()
    if row is None:
        return None
    return to_document(row[:-1]), int(row[-1])


def write_file(path: Path, data: bytes) -> None:
    """Write `data` to `path` through a private temporary name, then rename: a rename is atomic, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.stem}.{secrets.token_hex(8)}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        discard(temporary)


def discard(path: Path) -> None:
    """Remove this upload's own temporary file. A failure here must not hide the real error, so it is only logged."""
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        logger.warning("temporary file not removed: %s", type(error).__name__)


def remove_leftover_temporary_files(now: float | None = None) -> None:
    """At startup: a process that died between writing and renaming leaves a .tmp file. Only files older than
    LEFTOVER_AGE_S go, so a second process starting never deletes a temporary file of an upload that is still running."""
    if DOCS_DIR.is_dir():
        cutoff = (time.time() if now is None else now) - LEFTOVER_AGE_S
        for leftover in [*DOCS_DIR.glob("*.tmp"), *DOCS_DIR.glob("queue/*/*.tmp")]:
            try:
                old = leftover.stat().st_mtime < cutoff
            except FileNotFoundError:  # another process starting at the same time already removed it
                continue
            if old:
                discard(leftover)


def lock_file(conn: psycopg.Connection, sha: str) -> None:
    """Until the transaction ends, only this one may write or remove the file with this hash."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (sha,))


@contextmanager
def still_saved(document_id: int, sha: str, user_id: str) -> Iterator[bool]:
    """Holds the file's lock, and says if the document is still there: a file written for a document deleted meanwhile would
    stay on disk with no row."""
    with connect() as conn:
        lock_file(conn, sha)
        yield conn.execute("SELECT 1 FROM documents WHERE id = %s AND user_id = %s", (document_id, user_id)).fetchone() is not None


@logged
def restore_file(document_id: int, sha: str, data: bytes, user_id: str) -> bool:
    """Write a saved document's file again if it is missing. False if the document was deleted meanwhile."""
    path = final_path(sha)
    if path.exists():
        return True
    with still_saved(document_id, sha, user_id) as saved:
        if saved and not path.exists():
            write_file(path, data)
        return saved


def refuse_for(error: Exception) -> PdfRefused:
    """The spec's refusal for a failure in the model steps: fields_failed or model_down."""
    return PdfRefused("fields_failed" if isinstance(error, FieldsFailed) else "model_down")


# The worker's threads share these. Both limits are elapsed time, so waiting a turn inside one would count against it.
checks = threading.BoundedSemaphore(MAX_CHILDREN)  # the text check
model_turn = threading.Lock()  # Ollama answers one request at a time, and its queue counts in the 60 s limit


def checked(data: bytes, limits: Limits) -> PdfText:
    with checks:
        return check_pdf_isolated(data, limits=limits)


@logged
def read_and_embed(data: bytes, embed_model: str, limits: Limits = JOURNAL) -> tuple[int, list[int], DocumentFields, list[tuple[int, str | None, str, list[float]]]]:
    """The slow part, outside any transaction: the text check, the chunks, the 8 fields, the vectors.
    Returns the page count, the pages with no text, the fields and (page, section title, text, vector) per chunk, in order."""
    text = checked(data, limits)
    chunks = chunk_pdf(text.layout)
    if not chunks:
        raise PdfRefused("unreadable")  # text, but no passage Ask could ever use: saving it would be a success that does nothing
    try:
        with model_turn:
            fields = fields_of(chunks)  # from the sections as cut: joined, the model failed to read one test PDF's fields
            chunks = join_small_chunks(chunks, fields.body_part)
            vectors: list[list[float]] = []
            to_embed = texts_to_embed(fields, chunks)
            for start in range(0, len(to_embed), EMBED_BATCH):
                vectors += embed_documents(to_embed[start : start + EMBED_BATCH], embed_model)
    except (FieldsFailed, ModelUnavailableError) as error:
        logger.warning("document not read: %s", type(error).__name__)
        raise refuse_for(error) from error
    return len(text.pages), text.blank_pages, fields, [(c.page, c.section_title, c.text, v) for c, v in zip(chunks, vectors, strict=True)]


@logged
def saved_again(data: bytes, sha: str, embed_model: str, user_id: str) -> UploadResult | None:
    """The answer for a file that is already saved and searchable, or None when it still has to be read.

    Only the text check runs: no model, nothing new saved."""
    try:
        already = saved_document(sha, embed_model, user_id)
    except psycopg.Error as error:
        logger.error("document lookup failed: %s", type(error).__name__)
        raise PdfRefused("save_failed") from error
    if already is None or already[1] == 0:
        return None
    document, saved_chunks = already
    try:  # the file is missing after a crash between the commit and the rename
        if not restore_file(document.id, sha, data, user_id):
            return None
    except (psycopg.Error, OSError) as error:
        logger.error("document file not written: %s", type(error).__name__)
        raise PdfRefused("save_failed") from error
    # Blank pages are not saved, so they are found again: the first upload's answer, with its warning, may never have arrived.
    # If this check fails, the document is still saved, so the answer is the document without the list.
    try:
        blank_pages = checked(data, limits_of(user_id)).blank_pages
    except PdfRefused as error:
        logger.warning("blank pages of a saved document not checked: %s", error.code)
        blank_pages = []
    return UploadResult(document=document, created=False, chunks=saved_chunks, blank_pages=blank_pages)


@logged
def ingest_document(data: bytes, original_name: str | None, embed_model: str, user_id: str,
                    finish: Finish | None = None) -> UploadResult:
    """Read and save one PDF. Raises PdfRefused (a refusal from the spec's table); returns the document and whether it is new."""
    limits = limits_of(user_id)
    check_bytes(data, limits)  # empty, not a PDF, too large: no parser, no database
    sha = file_hash(data)
    path = final_path(sha)

    again = saved_again(data, sha, embed_model, user_id)
    if again is not None:
        if finish is not None:
            try:
                with connect() as conn:
                    finish(conn, again.document.id, again.chunks, again.blank_pages)
            except psycopg.Error as error:
                logger.error("job not finished: %s", type(error).__name__)
                raise PdfRefused("save_failed") from error
        return again

    page_count, blank_pages, fields, chunks = read_and_embed(data, embed_model, limits)

    temporary = path.with_name(f"{sha}.{secrets.token_hex(8)}.tmp")
    try:
        DOCS_DIR.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(data)
        with tracing.step("save"), connect() as conn:
            row = conn.execute(
                "INSERT INTO documents (user_id, file_hash, file_path, original_name, page_count, doc_date, doctor, clinic,"
                " diagnosis, medications, follow_ups, body_part, doc_type)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (user_id, file_hash) DO NOTHING RETURNING id",
                (user_id, sha, stored_path(sha), clean_title(original_name), page_count,
                 date.fromisoformat(fields.doc_date) if fields.doc_date else None, fields.doctor, fields.clinic,
                 fields.diagnosis, fields.medications, fields.follow_ups, fields.body_part, fields.doc_type),
            ).fetchone()
            created = row is not None  # None: another upload of the same file committed first
            found = row or conn.execute(
                "SELECT id FROM documents WHERE user_id = %s AND file_hash = %s", (user_id, sha)
            ).fetchone()
            assert found is not None
            document_id = int(found[0])
            if created:
                by, patient = audit.parties(user_id)  # a patient's row names no staff member: the worker does not know who
                audit.record(conn, "pdf_saved", by, document_id, patient_id=patient)
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO chunks (document_id, position, text, embedding, embed_model, page, section_title)"
                    " VALUES (%s, %s, %s, %s::vector, %s, %s, %s)"
                    " ON CONFLICT (document_id, position, embed_model) DO NOTHING",
                    [(document_id, position, text, str(vector), embed_model, page, title)
                     for position, (page, title, text, vector) in enumerate(chunks)],
                )
            saved = conn.execute(f"SELECT {COLUMNS} FROM documents d WHERE d.id = %s AND d.user_id = %s", (document_id, user_id)).fetchone()
            assert saved is not None
            document = to_document(saved)
            if finish is not None:  # last: the save has locked the user by now, the order an account delete takes
                finish(conn, document_id, len(chunks), blank_pages)
    except (psycopg.Error, OSError) as error:  # before the commit: nothing was saved
        discard(temporary)  # only this upload's own temporary name
        logger.error("document not saved: %s", type(error).__name__)
        raise PdfRefused("save_failed") from error
    except BaseException:  # `finish` refused: nothing was saved either
        discard(temporary)
        raise
    try:
        with still_saved(document_id, sha, user_id) as saved_now:
            if saved_now and (created or not path.exists()):
                os.replace(temporary, path)  # after the commit: a failed upload never touches a saved document's file
    except (psycopg.Error, OSError) as error:
        # The document is saved and searchable; only its file is missing. The next upload of the same file writes it again
        # (the spec's "process dies between the commit and the rename"), so this is not a refusal.
        logger.error("document %s saved, file not renamed: %s", document_id, type(error).__name__)
    finally:
        discard(temporary)
    logger.info("document %s saved with %s chunks (created: %s)", document_id, len(chunks), created)
    return UploadResult(document=document, created=created, chunks=len(chunks), blank_pages=blank_pages)


def list_documents(user_id: str) -> list[Document]:
    """This user's documents: newest date first, no date last, then the newest upload. At most about 50, so no paging."""
    with connect(read_limits=True) as conn:
        rows = conn.execute(
            f"SELECT {COLUMNS} FROM documents d WHERE d.user_id = %s ORDER BY d.doc_date DESC NULLS LAST, d.created_at DESC, d.id DESC",
            (user_id,),
        ).fetchall()
    return [to_document(row) for row in rows]


def get_document(document_id: int, user_id: str) -> Document | None:
    """One of this user's documents, or None."""
    with connect(read_limits=True) as conn:
        row = conn.execute(f"SELECT {COLUMNS} FROM documents d WHERE d.id = %s AND d.user_id = %s", (document_id, user_id)).fetchone()
    return to_document(row) if row else None


def fix_document_fields(document_id: int, fields: DocumentFieldValues, user_id: str,
                        actor_id: str | None = None) -> Document | None:
    """Replace the 8 fields of one document. Only these change: the hash, the file, the chunks and the vectors stay."""
    with connect() as conn:
        audit.lock_user(conn, user_id)
        row = conn.execute(
            "UPDATE documents d SET doc_date = %s, doctor = %s, clinic = %s, diagnosis = %s, medications = %s, follow_ups = %s,"
            " body_part = %s, doc_type = %s WHERE d.id = %s AND d.user_id = %s RETURNING " + COLUMNS,
            (fields.doc_date, fields.doctor, fields.clinic, fields.diagnosis, fields.medications, fields.follow_ups,
             fields.body_part, fields.doc_type, document_id, user_id),
        ).fetchone()
        if row:
            by, patient = audit.parties(user_id, actor_id)
            audit.record(conn, "fields_corrected", by, document_id, "pdf", patient)
    return to_document(row) if row else None


def file_in_use(conn: psycopg.Connection, sha: str) -> bool:
    """Whether a saved document needs the file with this hash. Ask while holding lock_file."""
    # Every user on purpose: the file is shared by all documents with this hash. Only whether one exists is read.
    return conn.execute("SELECT 1 FROM documents WHERE file_hash = %s LIMIT 1", (sha,)).fetchone() is not None


def job_needs_file(conn: psycopg.Connection, sha: str) -> bool:
    """Whether a job still has to read the waiting file with this hash. Ask while holding lock_file."""
    # Every user on purpose: jobs with this hash share the file. Only whether one exists is read.
    query = "SELECT 1 FROM jobs WHERE file_hash = %s AND state IN ('uploading', 'waiting', 'running', 'dead') LIMIT 1"
    return conn.execute(query, (sha,)).fetchone() is not None


def release_queued(conn: psycopg.Connection, sha: str) -> None:
    """Let go of a waiting file that no job needs: it becomes the file of a saved document that lacks one, else it is removed."""
    lock_file(conn, sha)
    if job_needs_file(conn, sha):
        return
    waiting = queued_path(conn, sha)
    # A rename that failed, or a process that died, after a save: the waiting copy may be the only one left.
    if waiting.is_file() and file_in_use(conn, sha) and not final_path(sha).exists():
        os.replace(waiting, final_path(sha))
    else:
        waiting.unlink(missing_ok=True)


def remove_unused(sha: str) -> None:
    """release_queued in its own transaction. A failure leaves the file, and is only logged."""
    try:
        with connect(with_vectors=False) as conn:
            release_queued(conn, sha)
    except (psycopg.Error, OSError) as error:
        logger.error("file of a job not removed: %s", type(error).__name__)


class FileNotDeleted(Exception):
    """The PDF's file could not be removed, so nothing was deleted."""


@logged
def delete_document(document_id: int, user_id: str, actor_id: str | None = None) -> bool:
    """Delete one of this user's documents, its chunks (ON DELETE CASCADE), its jobs and its file. False if it isn't theirs.

    The files go before the commit: if one can't be removed, the rows come back (FileNotDeleted), so no PDF stays on disk
    without a row. If the commit fails after that, deleting again works, because a missing file is not an error."""
    with connect() as conn:
        audit.lock_user(conn, user_id)
        row = conn.execute("DELETE FROM documents WHERE id = %s AND user_id = %s RETURNING file_hash", (document_id, user_id)).fetchone()
        if row is None:
            return False
        forget_card_questions(conn, user_id)
        by, patient = audit.parties(user_id, actor_id)
        audit.record(conn, "pdf_deleted", by, document_id, patient_id=patient)
        sha = str(row[0])
        conn.execute("DELETE FROM jobs WHERE user_id = %s AND file_hash = %s", (user_id, sha))
        lock_file(conn, sha)  # else two users deleting it together would each see the other's row, and both keep the file
        try:
            release_queued(conn, sha)
            if not file_in_use(conn, sha):
                final_path(sha).unlink(missing_ok=True)
        except OSError as error:
            logger.error("document %s not deleted, its file could not be removed: %s", document_id, type(error).__name__)
            raise FileNotDeleted from error
    logger.info("document %s deleted", document_id)
    return True


def document_file(document_id: int, user_id: str, actor_id: str | None = None) -> Path | None | Literal["missing"]:
    """The saved PDF of this user's document: its path, "missing" when the row exists but the file does not, None when no such
    document. The path is built from the row's hash, never from anything the client sent."""
    with connect(read_limits=True) as conn:
        row = conn.execute("SELECT file_hash FROM documents WHERE id = %s AND user_id = %s", (document_id, user_id)).fetchone()
    if row is None:
        return None
    path = final_path(str(row[0]))
    if not path.is_file():
        return "missing"
    with connect(with_vectors=False) as conn:  # a PDF whose opening can't be recorded is not opened
        by, patient = audit.parties(user_id, actor_id)
        audit.record(conn, "pdf_opened", by, document_id, patient_id=patient)
    return path

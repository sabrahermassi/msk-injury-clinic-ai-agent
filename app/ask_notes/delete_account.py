"""Delete an account and everything it saved. Here and not in app/core, because the PDF files are Ask Notes'."""

import logging
from pathlib import Path

import psycopg
from psycopg import sql

from app.ask_notes import ingest_document
from app.ask_notes.ingest_document import (
    FileNotDeleted, file_in_use, final_path, job_needs_file, lock_file, queued_path, release_queued,
)
from app.core import accounts, audit
from app.core.db import connect

logger = logging.getLogger(__name__)


class WrongPassword(Exception):
    pass


class StaffAccount(Exception):
    """An account with a role or with clinic records: deleting it would remove the record of who saw which patient."""


def delete_account(user_id: str, password: str) -> None:
    """Every row of this user in every table with a user_id, then the account, in one transaction.

    A PDF file goes too, unless another user saved or uploaded the same one. A transaction can't bring a removed file back, so each
    file is only renamed until the commit, and settle() then keeps or removes it."""
    with connect(with_vectors=False) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = %s", (user_id,)).fetchone()
    stored = str(row[0]) if row and row[0] else accounts.NO_ACCOUNT_HASH
    if not accounts.password_matches(password, stored) or row is None:
        raise WrongPassword
    moved: list[Path] = []  # the files under their names until the commit
    try:
        with connect(with_vectors=False) as conn:
            # Locked, so a log in or a password reset under way waits, and finds no account.
            now = conn.execute("SELECT password_hash, role FROM users WHERE id = %s FOR UPDATE", (user_id,)).fetchone()
            if now is None or now[0] != stored:
                raise WrongPassword
            records = "SELECT 1 FROM audit_log WHERE user_id = %s AND patient_id IS NOT NULL LIMIT 1"
            if now[1] is not None or conn.execute(records, (user_id,)).fetchone() is not None:
                raise StaffAccount
            saved, waiting = delete_rows(conn, user_id)
            conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.execute("SELECT delete_audit_of(%s)", (user_id,))  # it refuses while the users row exists
            conn.execute("INSERT INTO deleted_users (id) VALUES (%s)", (user_id,))  # refuses a save still running
            audit.record(conn, "account_deleted", None, user_id)
            remove_files(conn, saved, waiting, user_id, moved)
    finally:
        settle(moved)  # after a failure too: a commit can succeed and still report an error
    logger.info("an account was deleted")


def delete_rows(conn: psycopg.Connection, owner_id: str) -> tuple[set[str], set[str]]:
    """Delete every row an account or a patient owns, but the audit rows. The file hashes of their documents and jobs."""
    rows = conn.execute("DELETE FROM documents WHERE user_id = %s RETURNING file_hash", (owner_id,)).fetchall()
    queued = conn.execute("SELECT file_hash FROM jobs WHERE user_id = %s", (owner_id,)).fetchall()  # deleted below
    for table in set(accounts.tables_with_a_user(conn)) - {accounts.AUDIT_TABLE}:
        conn.execute(sql.SQL("DELETE FROM {} WHERE user_id = %s").format(sql.Identifier(table)), (owner_id,))
    return {str(found[0]) for found in rows}, {str(found[0]) for found in queued}


def remove_files(conn: psycopg.Connection, saved: set[str], waiting: set[str], owner_id: str, moved: list[Path]) -> None:
    """Set aside each file that nothing else needs, into `moved`. settle() removes them after the commit."""
    for sha in sorted(saved | waiting):  # one order, so two deletes can't wait for each other
        lock_file(conn, sha)
    for sha in sorted(saved):
        if not file_in_use(conn, sha):
            move_aside(final_path(sha), owner_id, moved)
    # A saved document's hash too: its job went with the document, and a waiting copy can still be there.
    for sha in sorted(saved | waiting):
        if not job_needs_file(conn, sha):
            move_aside(queued_path(conn, sha), owner_id, moved)


def move_aside(path: Path, user_id: str, moved: list[Path]) -> None:
    # Not ".tmp": startup removes old .tmp files, and this one is still a saved document's until the commit.
    aside = path.with_name(f"{path.name}.{user_id}.deleting")
    try:
        path.rename(aside)
    except FileNotFoundError:
        return
    except OSError as error:
        logger.error("account not deleted, a file could not be removed: %s", type(error).__name__)
        raise FileNotDeleted from error
    moved.append(aside)


def settle(moved: list[Path]) -> None:
    """Put each renamed file back if a document or a job still needs it, else remove it: the database says which, not the error.
    A waiting file goes back to its queue folder, and release_queued decides.

    A database that doesn't know the account or the patient leaves the file alone: the app or a test started on another database shares
    data/docs/, and finds no document for a real user's file."""
    for aside in moved:
        sha, _, user_id, _ = aside.name.split(".")
        try:
            with connect(with_vectors=False) as conn:
                lock_file(conn, sha)  # waits for a delete that is still running
                known = ("SELECT 1 FROM users WHERE id = %s UNION ALL SELECT 1 FROM patients WHERE id = %s"
                         " UNION ALL SELECT 1 FROM deleted_users WHERE id = %s")
                if conn.execute(known, (user_id, user_id, user_id)).fetchone() is None:
                    continue
                if aside.parent != ingest_document.DOCS_DIR:
                    aside.replace(aside.with_name(f"{sha}.pdf"))
                    release_queued(conn, sha)
                elif file_in_use(conn, sha) and not final_path(sha).exists():
                    aside.replace(final_path(sha))
                else:
                    aside.unlink(missing_ok=True)
        except FileNotFoundError:  # another process settled it first
            continue
        except (psycopg.Error, OSError) as error:  # the next start tries again
            logger.error("file %s not settled: %s", aside.name, type(error).__name__)


def settle_leftovers() -> None:
    """At startup: a process that died during an account delete leaves its renamed files."""
    docs = ingest_document.DOCS_DIR
    settle([*docs.glob("*.deleting"), *docs.glob("queue/*/*.deleting")])

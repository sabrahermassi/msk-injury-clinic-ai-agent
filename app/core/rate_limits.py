"""How often a user, an email or a network address may do something (#235).

The counts are rows in rate_events, so a restart does not reset them. A window is rolling: "a day" is the last 24 hours.
Each limit can be changed by a setting RATE_LIMIT_<KIND>, with one number for each of its windows, like "20,200".
Emails and addresses are stored only as an HMAC with RATE_LIMIT_KEY.
"""

import hashlib
import hmac
import logging
import math
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

import psycopg

from app.core.db import connect
from app.core.env import require_env

logger = logging.getLogger(__name__)

KEY_ENV = "RATE_LIMIT_KEY"
DAY = 24 * 60 * 60  # no window may be longer: older rows are deleted
EMERGENCY_NUMBERS = "If this is an emergency, call 112 in Europe or 911 in the US."


@dataclass(frozen=True)
class Limit:
    kind: str
    what: str  # the words in the refusal
    windows: tuple[tuple[int, int], ...]  # (how many, in how many seconds)


QUESTIONS = Limit("questions", "questions", ((20, 5 * 60), (200, DAY)))
SUMMARIES = Limit("summaries", "summary requests", ((100, 5 * 60), (500, DAY)))
GUARD_CHECKS = Limit("guard_checks", "emergency guard checks", ((40, 5 * 60),))
NOTES = Limit("notes", "saved notes", ((100, DAY),))
UPLOADS = Limit("uploads", "PDF uploads", ((20, DAY),))
CLINIC_UPLOADS = Limit("clinic_uploads", "PDF uploads for patients", ((1000, DAY),))  # per staff member
PASSWORDS_BY_EMAIL = Limit("passwords_by_email", "wrong passwords for this email", ((5, 15 * 60),))
PASSWORDS_BY_ADDRESS = Limit("passwords_by_address", "wrong passwords from this network", ((20, 15 * 60),))
LINKS = Limit("links", "link tries from this network", ((20, 15 * 60),))

# PDFs kept, not a rate: how many files and how many bytes one user may have (RATE_LIMIT_PDFS_KEPT, RATE_LIMIT_PDF_BYTES).
PDFS_KEPT = 200
PDF_BYTES_KEPT = 500 * 1024 * 1024
# The clinic's, for all patients together (RATE_LIMIT_CLINIC_PDFS_KEPT, RATE_LIMIT_CLINIC_PDF_BYTES).
CLINIC_PDFS_KEPT = 5000
CLINIC_PDF_BYTES_KEPT = 5 * 1024 * 1024 * 1024


class RateLimited(Exception):
    """Over a limit. `message` is for the user; `retry_after` is in seconds."""

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


def numbers_of(name: str, default: tuple[int, ...]) -> tuple[int, ...]:
    """The setting's whole numbers, or the default when it is not set. A wrong one is an error, never "no limit"."""
    value = os.environ.get(name, "").strip()  # noqa: TID251 - optional, with a default
    if not value:
        return default
    numbers = tuple(int(part) for part in value.split(","))
    if len(numbers) != len(default) or min(numbers) < 0:
        raise ValueError(f"{name} needs {len(default)} whole number(s), separated by commas")
    return numbers


def check_settings() -> None:
    """Raise ValueError for a wrongly written limit setting: better at startup than on a user's request."""
    for limit in (QUESTIONS, SUMMARIES, GUARD_CHECKS, NOTES, UPLOADS, CLINIC_UPLOADS, PASSWORDS_BY_EMAIL, PASSWORDS_BY_ADDRESS, LINKS):
        windows_of(limit)
    kept_limits()
    kept_limits(clinic=True)


def kept_limits(clinic: bool = False) -> tuple[int, int]:
    """How many PDFs, and how many bytes of them, one user may keep, or the whole clinic."""
    name, files_default, size_default = (
        ("CLINIC_PDF", CLINIC_PDFS_KEPT, CLINIC_PDF_BYTES_KEPT) if clinic else ("PDF", PDFS_KEPT, PDF_BYTES_KEPT))
    (files,) = numbers_of(f"RATE_LIMIT_{name}S_KEPT", (files_default,))
    (size,) = numbers_of(f"RATE_LIMIT_{name}_BYTES", (size_default,))
    return files, size


def windows_of(limit: Limit) -> list[tuple[int, int]]:
    most = numbers_of(f"RATE_LIMIT_{limit.kind.upper()}", tuple(count for count, _ in limit.windows))
    return list(zip(most, (seconds for _, seconds in limit.windows), strict=True))


@dataclass(frozen=True)
class Counted:
    """One limit for one user or one key."""

    limit: Limit
    user_id: str | None = None
    key_hmac: str | None = None


def of_user(limit: Limit, user_id: str) -> Counted:
    return Counted(limit, user_id=user_id)


def hidden(limit: Limit, value: str) -> str:
    message = f"{limit.kind}:{value}".encode("utf-8", "surrogatepass")
    return hmac.new(require_env(KEY_ENV).encode(), message, hashlib.sha256).hexdigest()


def of_key(limit: Limit, value: str) -> Counted:
    """For an email or a network address."""
    return Counted(limit, key_hmac=hidden(limit, value))


def database_time(conn: psycopg.Connection) -> datetime:
    """The database's clock decides. Read after the lock, so a wait for it counts. Tests replace this."""
    row = conn.execute("SELECT clock_timestamp()").fetchone()
    assert row is not None
    moment: datetime = row[0]
    return moment


def in_words(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} seconds"
    if seconds < 90 * 60:
        return f"{math.ceil(seconds / 60)} minutes"
    return f"{math.ceil(seconds / 3600)} hours"


def refusal(limit: Limit, most: int, seconds: int, retry_after: int) -> RateLimited:
    period = "24 hours" if seconds == DAY else f"{seconds // 60} minutes"
    message = f"Limit reached: {most} {limit.what} in {period}. Try again in {in_words(retry_after)}."
    if limit == QUESTIONS:
        message = f"{message} {EMERGENCY_NUMBERS}"
    return RateLimited(message, retry_after)


def wait_for(conn: psycopg.Connection, counted: Counted, now: datetime) -> RateLimited | None:
    """The refusal when a window is full: the one that opens last. None while there is room."""
    column, who = ("user_id", counted.user_id) if counted.user_id is not None else ("key_hmac", counted.key_hmac)
    worst: RateLimited | None = None
    for most, seconds in windows_of(counted.limit):
        # The most-th newest row in the window: when it leaves, there is room again. `column` is one of two fixed words.
        row = conn.execute(
            f"SELECT at FROM rate_events WHERE {column} = %s AND kind = %s AND at > %s ORDER BY at DESC OFFSET %s LIMIT 1",
            (who, counted.limit.kind, now - timedelta(seconds=seconds), max(most - 1, 0)),
        ).fetchone()
        if row is None and most > 0:
            continue
        opens = seconds if row is None else (row[0] + timedelta(seconds=seconds) - now).total_seconds()
        retry_after = max(1, math.ceil(opens))
        if worst is None or retry_after > worst.retry_after:
            worst = refusal(counted.limit, most, seconds, retry_after)
    return worst


def count(*wanted: Counted, refuse: bool = True) -> list[int]:
    """Add one row for each, and return their ids. With refuse, a full limit raises RateLimited and adds nothing.

    Checking and adding are one transaction, with a lock per user or key: two requests can't both take the last place.
    """
    with connect(with_vectors=False) as conn:
        # One order, so two requests that need the same two locks can't wait for each other.
        for name in sorted(f"rate:{item.limit.kind}:{item.user_id or item.key_hmac}" for item in wanted):
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (name,))
        now = database_time(conn)
        conn.execute("DELETE FROM rate_events WHERE at <= %s", (now - timedelta(seconds=DAY),))
        if refuse:
            refusals = [found for item in wanted if (found := wait_for(conn, item, now)) is not None]
            if refusals:
                worst = max(refusals, key=lambda found: found.retry_after)
                raise RateLimited(worst.message, worst.retry_after)
        ids = []
        for item in wanted:
            row = conn.execute(
                "INSERT INTO rate_events (user_id, key_hmac, kind, at) VALUES (%s, %s, %s, %s) RETURNING id",
                (item.user_id, item.key_hmac, item.limit.kind, now),
            ).fetchone()
            assert row is not None
            ids.append(int(row[0]))
    return ids


def give_back(ids: list[int]) -> None:
    """Take rows away again: what they stood for did not happen."""
    if ids:
        with connect(with_vectors=False) as conn:
            conn.execute("DELETE FROM rate_events WHERE id = ANY(%s)", (ids,))


@contextmanager
def reserved(*wanted: Counted) -> Iterator[list[int]]:
    """Counted before the work starts, and given back if it fails. Call give_back(ids) if there was nothing to count."""
    ids = count(*wanted)
    try:
        yield ids
    except BaseException:
        give_back(ids)
        raise


def clear(conn: psycopg.Connection, limit: Limit, value: str) -> None:
    """Forget this email's or address's count, in the caller's transaction."""
    conn.execute("DELETE FROM rate_events WHERE key_hmac = %s AND kind = %s", (hidden(limit, value), limit.kind))


def delete_old() -> None:
    """Rows older than 24 hours: no window looks further back."""
    with connect(with_vectors=False) as conn:
        conn.execute("DELETE FROM rate_events WHERE at <= now() - make_interval(secs => %s)", (DAY,))


# One question at a time per user. In memory: there is one Python process, and a restart ends every run.
_busy_lock = threading.Lock()
_answering: set[str] = set()
_guarding: set[str] = set()


def _enter(busy: set[str], user_id: str) -> bool:
    with _busy_lock:
        if user_id in busy:
            return False
        busy.add(user_id)
        return True


def _leave(busy: set[str], user_id: str) -> None:
    with _busy_lock:
        busy.discard(user_id)


def start_question(user_id: str) -> list[int]:
    """This user's one place for a question, counted. Raises RateLimited. end_question frees the place."""
    if not _enter(_answering, user_id):
        message = f"One question at a time: your last one is still being answered. {EMERGENCY_NUMBERS}"
        raise RateLimited(message, 5)
    try:
        return count(of_user(QUESTIONS, user_id))
    except BaseException:
        _leave(_answering, user_id)
        raise


def end_question(user_id: str) -> None:
    _leave(_answering, user_id)


@contextmanager
def guard_place(user_id: str) -> Iterator[bool]:
    """Whether this guard model call of this user may run: one at a time, and counted."""
    if not _enter(_guarding, user_id):
        yield False
        return
    try:
        try:
            count(of_user(GUARD_CHECKS, user_id))
            allowed = True
        except RateLimited:
            allowed = False
        except Exception as error:  # noqa: BLE001 - a safety check must not depend on the counter: the guard runs
            logger.warning("guard check not counted (%s)", type(error).__name__)
            allowed = True
        yield allowed
    finally:
        _leave(_guarding, user_id)

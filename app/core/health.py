"""Is the app alive, and can it answer? These two routes need no session: they hold no user data."""

import logging
import os
import threading
import time

import psycopg
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core import llm
from app.core.db import connect
from app.core.env import require_env
from app.core.migrate import read_migrations

logger = logging.getLogger(__name__)

router = APIRouter()

KEPT_S = 10.0  # a result is used again for this long, so asking often costs nothing
WORKER_SILENT_S = 60  # a worker reports every 20 s

_lock = threading.Lock()
_kept: tuple[float, list[str]] | None = None  # when it was checked, and what failed


def database_failures() -> list[str]:
    try:
        conn = connect(with_vectors=False, read_limits=True)
    except psycopg.Error:
        return ["database"]
    failing = []
    with conn:
        conn.autocommit = True  # so one failed query doesn't stop the next
        try:
            applied = {row[0] for row in conn.execute("SELECT number FROM schema_migrations").fetchall()}
            if {migration.number for migration in read_migrations()} - applied:
                failing.append("migrations")
        except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege):  # setup_db was not run
            failing.append("migrations")
        except psycopg.Error:
            return ["database"]
        try:
            row = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM worker_reports WHERE seen_at > now() - make_interval(secs => %s))",
                (WORKER_SILENT_S,),
            ).fetchone()
            if row is None or not row[0]:
                failing.append("worker")
        except (psycopg.errors.UndefinedTable, psycopg.errors.InsufficientPrivilege):
            failing.append("worker")
        except psycopg.Error:
            return ["database"]
    return failing


def model_failures() -> list[str]:
    """Only lists the models: it never makes one write."""
    wanted = [require_env("LLM_MODEL"), require_env("EMBED_MODEL")]
    guard_model = os.environ.get("GUARD_MODEL", "").strip()  # noqa: TID251 - optional: the guard is off without it
    if guard_model:
        wanted.append(guard_model)
    try:
        installed = llm.installed_models()
    except Exception as error:  # noqa: BLE001 - whatever the reason, it can't answer
        logger.warning("Ollama did not list its models: %s", type(error).__name__)
        return ["ollama"]
    return ["models"] if any(llm.tagged(model) not in installed for model in wanted) else []


def failures() -> list[str]:
    """What stops the app from answering. Empty means ready."""
    global _kept
    with _lock:  # many callers at once make one check
        if _kept is None or time.monotonic() - _kept[0] >= KEPT_S:
            found = database_failures() + model_failures()
            if found:
                logger.warning("not ready: %s", ", ".join(found))
            _kept = (time.monotonic(), found)
        return _kept[1]


@router.get("/health")
async def health() -> dict[str, str]:
    """The process is alive. async, so it answers also when every worker thread is busy."""
    return {"status": "ok"}


@router.get("/ready")
def ready() -> JSONResponse:
    failing = failures()
    if failing:
        return JSONResponse(status_code=503, content={"status": "not ready", "failing": failing})
    return JSONResponse(content={"status": "ready"})

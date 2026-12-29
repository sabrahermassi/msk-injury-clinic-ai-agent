"""The owner's commands for dead PDF jobs: list them, and start them again after a fix.

    uv run --env-file .env python -m app.ask_notes.dead_jobs list
    uv run --env-file .env python -m app.ask_notes.dead_jobs start 12
    uv run --env-file .env python -m app.ask_notes.dead_jobs start --code model_down

They act on every user's jobs, and print ids, codes and times only.
"""

import argparse
from datetime import datetime
from typing import Literal

import psycopg

from app.core import audit
from app.core.db import connect

Outcome = Literal["started", "skipped", "not_dead"]


def list_dead() -> list[tuple[int, str, datetime, datetime]]:
    """Every user's dead jobs, oldest first: id, code, when uploaded, when it died."""
    with connect(with_vectors=False, read_limits=True) as conn:
        rows = conn.execute("SELECT id, code, created_at, finished_at FROM jobs WHERE state = 'dead' ORDER BY finished_at, id").fetchall()
    return [(int(row[0]), str(row[1]), row[2], row[3]) for row in rows]


def start(job_id: int) -> Outcome:
    """Make one dead job waiting again, with its tries reset. Skipped when its file already has an unfinished job."""
    try:
        with connect(with_vectors=False) as conn:
            row = conn.execute("SELECT user_id FROM jobs WHERE id = %s AND state = 'dead'", (job_id,)).fetchone()
            if row is None:
                return "not_dead"
            user_id = str(row[0])
            audit.lock_user(conn, user_id)
            started = conn.execute(
                "UPDATE jobs SET state = 'waiting', tries = 0, code = NULL, finished_at = NULL, next_try_at = now()"
                " WHERE id = %s AND user_id = %s AND state = 'dead' AND NOT EXISTS (SELECT 1 FROM jobs other"
                " WHERE other.user_id = jobs.user_id AND other.file_hash = jobs.file_hash"
                " AND other.state IN ('uploading', 'waiting', 'running'))",
                (job_id, user_id),
            )
            if started.rowcount == 0:
                return "skipped"
            by, patient = audit.parties(user_id)
            audit.record(conn, "owner_restart_job", by, job_id, patient_id=patient)
    except psycopg.errors.UniqueViolation:  # an upload of the same file arrived in between
        return "skipped"
    return "started"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Dead PDF jobs. Ids, codes and times only.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="every dead job")
    again = commands.add_parser("start", help="start dead jobs again")
    which = again.add_mutually_exclusive_group(required=True)
    which.add_argument("job_id", type=int, nargs="?")
    which.add_argument("--code", help="every dead job with this code")
    args = parser.parse_args(argv)

    if args.command == "list":
        rows = list_dead()
        for job_id, code, created, died in rows:
            print(f"{job_id}  {code}  uploaded {created.astimezone():%Y-%m-%d %H:%M}  died {died.astimezone():%Y-%m-%d %H:%M}")
        if not rows:
            print("No dead jobs.")
        return

    ids = [args.job_id] if args.code is None else [job_id for job_id, code, _, _ in list_dead() if code == args.code]
    said = {"started": "started again", "skipped": "skipped: its file already has an unfinished job", "not_dead": "is not a dead job"}
    for job_id in ids:
        print(f"Job {job_id} {said[start(job_id)]}.")
    if not ids:
        print("No dead jobs with this code.")


if __name__ == "__main__":
    main()

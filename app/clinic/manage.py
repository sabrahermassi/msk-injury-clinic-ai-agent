"""The owner's commands for the clinic's staff, patients and assignments. There is no admin screen.

Staff log in like anyone: make an invite link first (app.core.accounts), then give the account its role here.

    uv run --env-file .env python -m app.clinic.manage add-patient "<made-up name>" --born 1990-01-31
    uv run --env-file .env python -m app.clinic.manage role <email> clinician|staff|admin
    uv run --env-file .env python -m app.clinic.manage assign <email> <patient id>
    uv run --env-file .env python -m app.clinic.manage unassign <email> <patient id>
    uv run --env-file .env python -m app.clinic.manage remove-role <email>
    uv run --env-file .env python -m app.clinic.manage remove-patient <patient id>
    uv run --env-file .env python -m app.clinic.manage patients

The audit log gets ids only, never a name or an email.
"""

import argparse
import logging
import secrets
from datetime import date
from pathlib import Path

import psycopg

from app.ask_notes.delete_account import delete_rows, remove_files, settle
from app.ask_notes.ingest_document import FileNotDeleted
from app.core import accounts, audit
from app.core.db import connect

logger = logging.getLogger(__name__)

ROLES = ("clinician", "staff", "admin")


class NotDone(Exception):
    """The command changed nothing. The text says why."""


def account_id(conn: psycopg.Connection, email: str) -> tuple[str, str | None]:
    """The account's id and role, locked so it can't be deleted or changed until the commit."""
    row = conn.execute("SELECT id, role FROM users WHERE email = %s FOR UPDATE", (accounts.clean_email(email),)).fetchone()
    if row is None:
        raise NotDone("No account has this email. Make an invite link first: python -m app.core.accounts invite")
    return str(row[0]), None if row[1] is None else str(row[1])


def new_patient_id() -> str:
    return audit.PATIENT_PREFIX + secrets.token_hex(12)


def add_patient(name: str, patient_id: str | None = None, born: date | None = None) -> str:
    name = name.strip()
    if not name or len(name) > 200:
        raise NotDone("A patient's name has 1 to 200 characters.")
    patient_id = patient_id or new_patient_id()
    with connect(with_vectors=False) as conn:
        conn.execute("INSERT INTO patients (id, name, born) VALUES (%s, %s, %s)", (patient_id, name, born))
        audit.record(conn, "owner_add_patient", None, patient_id=patient_id)
    return patient_id


def set_role(email: str, role: str | None) -> None:
    """Give a role, or take it away with None. Any role but clinician removes the assignments, so none comes back later."""
    if role is not None and role not in ROLES:
        raise NotDone(f"A role is one of: {', '.join(ROLES)}.")
    with connect(with_vectors=False) as conn:
        user_id, _ = account_id(conn, email)
        conn.execute("UPDATE users SET role = %s WHERE id = %s", (role, user_id))
        if role != "clinician":
            conn.execute("DELETE FROM patient_access WHERE user_id = %s", (user_id,))
        audit.record(conn, "owner_set_role", user_id, result=role or "none")


def assign(email: str, patient_id: str) -> None:
    with connect(with_vectors=False) as conn:
        user_id, role = account_id(conn, email)
        if role != "clinician":
            raise NotDone("Only a clinician can have patients. Give the role first.")
        if conn.execute("SELECT 1 FROM patients WHERE id = %s FOR KEY SHARE", (patient_id,)).fetchone() is None:
            raise NotDone("No patient has this id.")
        conn.execute(
            "INSERT INTO patient_access (user_id, patient_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (user_id, patient_id),
        )
        audit.record(conn, "owner_assign", user_id, patient_id=patient_id)


def unassign(email: str, patient_id: str) -> None:
    with connect(with_vectors=False) as conn:
        user_id, _ = account_id(conn, email)
        removed = conn.execute(
            "DELETE FROM patient_access WHERE user_id = %s AND patient_id = %s", (user_id, patient_id))
        if removed.rowcount == 0:
            raise NotDone("This account does not have this patient.")
        audit.record(conn, "owner_unassign", user_id, patient_id=patient_id)


def remove_patient(patient_id: str) -> None:
    """The patient, their documents, jobs and files, in one transaction. Audit rows stay."""
    moved: list[Path] = []  # the files under their names until the commit
    try:
        with connect(with_vectors=False) as conn:
            # Locked first: a save under way finishes and is deleted below, a later one finds the id in deleted_users.
            if conn.execute("SELECT 1 FROM patients WHERE id = %s FOR UPDATE", (patient_id,)).fetchone() is None:
                raise NotDone("No patient has this id.")
            saved, waiting = delete_rows(conn, patient_id)
            conn.execute("DELETE FROM patients WHERE id = %s", (patient_id,))
            conn.execute("INSERT INTO deleted_users (id) VALUES (%s)", (patient_id,))
            audit.record(conn, "owner_remove_patient", None, patient_id=patient_id)
            remove_files(conn, saved, waiting, patient_id, moved)
    finally:
        settle(moved)
    logger.info("a patient was removed")


def set_born(patient_id: str, born: date) -> None:
    """Fill in a date of birth that is missing. One already saved stays."""
    with connect(with_vectors=False) as conn:
        conn.execute("UPDATE patients SET born = %s WHERE id = %s AND born IS NULL", (born, patient_id))


def list_patients() -> list[tuple[str, str]]:
    with connect(with_vectors=False, read_limits=True) as conn:
        rows = conn.execute("SELECT id, name FROM patients ORDER BY name, id").fetchall()
    return [(str(row[0]), str(row[1])) for row in rows]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="The clinic's staff and patients.")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add-patient")
    add.add_argument("name")
    add.add_argument("--born", required=True, type=date.fromisoformat)
    role = commands.add_parser("role")
    role.add_argument("email")
    role.add_argument("role", choices=ROLES)
    for name in ("assign", "unassign"):
        command = commands.add_parser(name)
        command.add_argument("email")
        command.add_argument("patient_id")
    commands.add_parser("remove-role").add_argument("email")
    commands.add_parser("remove-patient").add_argument("patient_id")
    commands.add_parser("patients")
    args = parser.parse_args(argv)

    try:
        if args.command == "add-patient":
            # the id is made here, so what is printed never comes out of a call that was given the date of birth
            patient_id = new_patient_id()
            add_patient(args.name, patient_id, args.born)
            print(patient_id)
        elif args.command == "patients":
            for patient_id, name in list_patients():
                print(f"{patient_id}  {name}")
        else:
            if args.command == "role":
                set_role(args.email, args.role)
            elif args.command == "remove-role":
                set_role(args.email, None)
            elif args.command == "assign":
                assign(args.email, args.patient_id)
            elif args.command == "unassign":
                unassign(args.email, args.patient_id)
            else:
                remove_patient(args.patient_id)
            print("Done.")
    except NotDone as error:
        raise SystemExit(str(error)) from error
    except FileNotDeleted as error:
        raise SystemExit("Not removed: a PDF file could not be removed. Try again.") from error


if __name__ == "__main__":
    main()

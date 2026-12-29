"""Who may see which patient, the owner's commands, and removing a patient."""

import os
import threading
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.api import app
from app.ask_notes import delete_account as deleting
from app.ask_notes import ingest_document
from app.ask_notes.setup_db import setup_db
from app.clinic import access, manage
from app.core import accounts, audit
from app.core.db import connect
from tests.ask_notes.test_ingest_document import MODEL, Models, models, pdf  # noqa: F401

pytestmark = [
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see README.md)"),
    pytest.mark.usefixtures("real_sessions"),
]
client = TestClient(app, base_url="http://localhost")
PASSWORD = "correct horse battery"


@pytest.fixture(scope="module", autouse=True)
def schema() -> None:
    setup_db()


@pytest.fixture
def folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(ingest_document, "DOCS_DIR", tmp_path)
    return tmp_path


def account(role: str | None = None) -> tuple[str, str, str]:
    """A new account: its id, email and session."""
    email = f"{uuid.uuid4().hex}@example.com"
    session = accounts.accept_invite(accounts.make_invite(), email, PASSWORD)
    if role is not None:
        manage.set_role(email, role)
    return str(accounts.user_id_of(email)), email, session


@pytest.fixture
def patients() -> Iterator[tuple[str, str]]:
    made = manage.add_patient("Made Up One"), manage.add_patient("Made Up Two")
    yield made
    for patient_id in made:
        if patient_id in [found for found, _ in manage.list_patients()]:
            manage.remove_patient(patient_id)


def audit_rows(patient_id: str) -> list[tuple[str | None, str]]:
    with connect(with_vectors=False) as conn:
        rows = conn.execute("SELECT user_id, action FROM audit_log WHERE patient_id = %s ORDER BY id", (patient_id,)).fetchall()
    return [(row[0], str(row[1])) for row in rows]


def save_document(conn: psycopg.Connection, owner: str, sha: str) -> None:
    conn.execute(
        "INSERT INTO documents (user_id, file_hash, file_path, original_name, page_count) VALUES (%s, %s, 'made-up', 'made-up.pdf', 1)",
        (owner, sha),
    )


def documents_of(owner: str) -> int:
    with connect(with_vectors=False) as conn:
        row = conn.execute("SELECT count(*) FROM documents WHERE user_id = %s", (owner,)).fetchone()
    assert row is not None
    return int(row[0])


def test_only_the_assigned_clinician_gets_the_patient(patients: tuple[str, str]) -> None:
    one, two = patients
    clinician, email, _ = account("clinician")
    manage.assign(email, one)
    assert access.owner_of(clinician, one) == one
    for patient_id in (two, "pat_unknown"):
        with pytest.raises(access.NoAccess):
            access.owner_of(clinician, patient_id)
    assert [patient.id for patient in access.patients_of(clinician)] == [one]


@pytest.mark.parametrize("role", ["staff", "admin", None])
def test_anyone_but_a_clinician_is_refused(patients: tuple[str, str], role: str | None) -> None:
    one, two = patients
    user, _, _ = account(role)
    with pytest.raises(access.NoAccess):
        access.owner_of(user, one)
    seen = {patient.id for patient in access.patients_of(user)}
    assert {one, two} <= seen if role == "admin" else not seen


def test_taking_access_back_works_at_once_and_does_not_come_back(patients: tuple[str, str]) -> None:
    one, two = patients
    clinician, email, _ = account("clinician")
    manage.assign(email, one)
    manage.assign(email, two)
    manage.unassign(email, one)
    with pytest.raises(access.NoAccess):
        access.owner_of(clinician, one)
    manage.set_role(email, None)
    manage.set_role(email, "clinician")
    assert access.patients_of(clinician) == []
    assert (clinician, "owner_unassign") in audit_rows(one)


def test_the_commands_refuse_what_they_can_not_do(patients: tuple[str, str]) -> None:
    one, _ = patients
    _, staff, _ = account("staff")
    _, clinician, _ = account("clinician")
    for wrong in (lambda: manage.assign(staff, one), lambda: manage.assign(clinician, "pat_unknown"),
                  lambda: manage.unassign(clinician, one), lambda: manage.set_role("nobody@example.com", "staff"),
                  lambda: manage.set_role(staff, "boss"), lambda: manage.add_patient("  "),
                  lambda: manage.remove_patient("pat_unknown")):
        with pytest.raises(manage.NotDone):
            wrong()


@pytest.mark.parametrize("had_role_only", [True, False])
def test_an_account_with_a_role_or_clinic_records_can_not_delete_itself(patients: tuple[str, str], had_role_only: bool) -> None:
    one, _ = patients
    user, email, session = account("clinician")
    if not had_role_only:
        with connect(with_vectors=False) as conn:
            audit.record(conn, "pdf_opened", user, 1, patient_id=one)
        manage.set_role(email, None)
    answer = client.post("/account/delete", json={"password": PASSWORD}, headers={"X-Session-Id": session})
    assert (answer.status_code, answer.json()["detail"]["code"]) == (403, "staff_account")
    assert accounts.user_id_of(email) == user


def test_removing_a_patient_takes_their_documents_and_files(patients: tuple[str, str], folder: Path) -> None:
    one, two = patients
    _, email, _ = account("clinician")
    manage.assign(email, one)
    shared, own = uuid.uuid4().hex * 2, uuid.uuid4().hex * 2
    with connect(with_vectors=False) as conn:
        save_document(conn, one, shared)
        save_document(conn, one, own)
        save_document(conn, two, shared)
    for sha in (shared, own):
        ingest_document.final_path(sha).write_bytes(b"%PDF-1.4")
    manage.remove_patient(one)
    assert documents_of(one) == 0 and documents_of(two) == 1
    assert ingest_document.final_path(shared).exists() and not ingest_document.final_path(own).exists()
    assert not list(folder.glob("*.deleting"))
    assert audit_rows(one)[-1] == (None, "owner_remove_patient")


def test_a_removal_that_fails_puts_the_files_back(patients: tuple[str, str], folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    one, _ = patients
    sha = uuid.uuid4().hex * 2
    with connect(with_vectors=False) as conn:
        save_document(conn, one, sha)
    ingest_document.final_path(sha).write_bytes(b"%PDF-1.4")
    remove = deleting.remove_files

    def then_fail(*args: object) -> None:
        remove(*args)  # type: ignore[arg-type]
        raise psycopg.OperationalError("made-up failure")

    monkeypatch.setattr(manage, "remove_files", then_fail)
    with pytest.raises(psycopg.OperationalError):
        manage.remove_patient(one)
    monkeypatch.undo()  # the fixture removes the patient afterwards
    monkeypatch.setattr(ingest_document, "DOCS_DIR", folder)
    assert ingest_document.final_path(sha).exists() and documents_of(one) == 1


def test_a_save_under_way_is_removed_with_the_patient(patients: tuple[str, str], folder: Path) -> None:
    one, _ = patients
    with connect(with_vectors=False) as save:
        save_document(save, one, uuid.uuid4().hex * 2)  # not committed: it holds the patient's row
        removal = threading.Thread(target=manage.remove_patient, args=(one,))
        removal.start()
        removal.join(1)
        assert removal.is_alive()  # it waits for the save
    removal.join(10)
    assert not removal.is_alive() and documents_of(one) == 0


def test_a_save_after_the_removal_is_refused(patients: tuple[str, str]) -> None:
    one, _ = patients
    manage.remove_patient(one)
    with pytest.raises(psycopg.errors.ForeignKeyViolation), connect(with_vectors=False) as conn:
        save_document(conn, one, uuid.uuid4().hex * 2)


def test_a_patients_saved_pdf_is_logged_without_a_staff_member(patients: tuple[str, str], models: Models) -> None:  # noqa: F811
    one, _ = patients
    ingest_document.ingest_document(pdf(), "made-up.pdf", MODEL, one)
    assert audit_rows(one)[-1] == (None, "pdf_saved") and documents_of(one) == 1


def test_the_list_gives_the_date_of_birth_that_tells_two_patients_of_one_name_apart() -> None:
    clinician, email, _ = account("clinician")
    made = [manage.add_patient("Made Up Twin", born=date(1979, 5, 27)), manage.add_patient("Made Up Twin")]
    try:
        for patient_id in made:
            manage.assign(email, patient_id)
        manage.set_born(made[0], date(2000, 1, 1))  # one already saved stays
        manage.set_born(made[1], date(1996, 11, 9))
        assert {found.born for found in access.patients_of(clinician)} == {date(1979, 5, 27), date(1996, 11, 9)}
    finally:
        for patient_id in made:
            manage.remove_patient(patient_id)


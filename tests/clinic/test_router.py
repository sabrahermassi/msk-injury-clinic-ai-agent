"""The clinic's web routes: every one checks the assignment, and records who did what for which patient."""

import os
import re
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.api import app
from app.ask_notes import dead_jobs, jobs, worker
from app.ask_notes.pdf_check import PdfRefused
from app.clinic import manage
from app.clinic.router import router
from app.core import audit_report, rate_limits
from app.core.db import connect
from app.core.request_limits import same_path
from tests.ask_notes.test_ingest_document import MODEL, Models, models, pdf  # noqa: F401
from tests.clinic.test_access import account, audit_rows, patients, schema  # noqa: F401

pytestmark = [
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see README.md)"),
    pytest.mark.usefixtures("real_sessions"),
]
client = TestClient(app, base_url="http://localhost")
PATIENT_ROUTES = sorted((method, route.path) for route in router.routes if isinstance(route, APIRoute)
                        for method in route.methods or () if "{patient}" in route.path)


def call(session: str, method: str, path: str, **sent: Any) -> Any:
    return client.request(method, path, headers={"X-Session-Id": session}, **sent)


@pytest.mark.parametrize(("method", "path"), PATIENT_ROUTES)
def test_every_patient_route_refuses_without_access(patients: tuple[str, str], method: str, path: str) -> None:  # noqa: F811
    one, two = patients
    _, email, clinician = account("clinician")
    manage.assign(email, two)
    refused = [(clinician, one), (clinician, "pat_unknown"), (account("staff")[2], one), (account("admin")[2], one),
               (account()[2], one)]
    for session, patient in refused:
        answer = call(session, method, re.sub(r"\{\w+\}", "1", path.replace("{patient}", patient)))
        assert (answer.status_code, answer.json()["detail"]["code"]) == (404, "no_patient")


def test_the_list_holds_what_the_role_may_see(patients: tuple[str, str]) -> None:  # noqa: F811
    one, _ = patients
    _, email, session = account("clinician")
    manage.assign(email, one)
    assert call(session, "GET", "/clinic/patients").json() == {"patients": [{"id": one, "name": "Made Up One", "born": None}]}
    assert call(account()[2], "GET", "/clinic/patients").json() == {"patients": []}
    assert call(session, "GET", "/auth/me").json() == {"email": email, "role": "clinician"}


def test_a_clinician_works_on_a_patients_pdf_and_each_step_names_both(
        patients: tuple[str, str], models: Models, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    one, two = patients
    user, email, session = account("clinician")
    manage.assign(email, one)
    manage.assign(email, two)
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    counted: list[str] = []
    of_user = rate_limits.of_user

    def noting(limit: Any, user_id: str) -> Any:
        counted.append(user_id)
        return of_user(limit, user_id)

    monkeypatch.setattr(rate_limits, "of_user", noting)
    base = f"/clinic/patients/{one}/documents"

    taken = call(session, "POST", base, files={"file": ("made-up.pdf", pdf(), "application/pdf")})
    assert taken.status_code == 202 and counted == [user]  # the upload limit is the staff member's
    while worker.run_next(MODEL):
        pass
    assert [job["state"] for job in call(session, "GET", f"{base}/jobs").json()["jobs"]] == ["done"]
    found = call(session, "GET", base).json()["documents"]
    document = found[0]["id"]

    fields = {name: found[0][name] for name in
              ("doc_date", "doctor", "clinic", "diagnosis", "medications", "follow_ups", "body_part", "doc_type")}
    assert call(session, "PUT", f"{base}/{document}/fields", json=fields | {"doctor": "Dr. Made Up"}).status_code == 200
    assert call(session, "GET", f"{base}/{document}/file").content == pdf()
    again = call(session, "POST", base, files={"file": ("made-up.pdf", pdf(), "application/pdf")})
    assert again.status_code == 200
    assert call(session, "GET", f"/clinic/patients/{two}/documents/{document}/file").status_code == 404  # another patient's id
    assert call(session, "DELETE", f"/clinic/patients/{two}/documents/{document}").status_code == 404
    assert call(session, "DELETE", f"{base}/{document}").status_code == 204

    assert [row for row in audit_rows(one) if row[1].startswith(("pdf_", "fields"))] == [
        (user, "pdf_uploaded"), (None, "pdf_saved"), (user, "fields_corrected"), (user, "pdf_opened"), (user, "pdf_uploaded"),
        (user, "pdf_deleted")]


def test_an_upload_whose_file_is_not_written_leaves_no_row(
        patients: tuple[str, str], models: Models, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    one, _ = patients
    user = account("clinician")[0]

    def full(*args: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(jobs, "write_file", full)
    with pytest.raises(PdfRefused):
        jobs.submit(pdf(), "made-up.pdf", MODEL, one, actor_id=user)
    assert [row for row in audit_rows(one) if row[1] == "pdf_uploaded"] == []


def test_restarting_a_patients_dead_job_names_no_staff_member(
        patients: tuple[str, str], models: Models, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    one, _ = patients
    job = jobs.submit(pdf(), "made-up.pdf", MODEL, one, actor_id=account("clinician")[0])
    assert isinstance(job, int)
    with connect(with_vectors=False) as conn:
        conn.execute("UPDATE jobs SET state = 'dead', code = 'model_down', finished_at = now() WHERE id = %s", (job,))
    assert dead_jobs.start(job) == "started"
    assert (None, "owner_restart_job") in audit_rows(one)
    capsys.readouterr()
    audit_report.main([])
    assert any("owner_restart_job" in line and line.endswith(one) for line in capsys.readouterr().out.splitlines())


@pytest.mark.parametrize(("path", "found"), [
    ("/clinic/patients/pat_1/documents", True), ("/clinic/patients//documents", False),
    ("/clinic/patients/pat_1/documents/3", False), ("/clinic/patients/documents", False),
])
def test_a_name_in_braces_stands_for_one_segment(path: str, found: bool) -> None:
    assert same_path("/clinic/patients/{patient}/documents", path) is found

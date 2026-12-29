"""The clinic's web routes: the patients a person may see, one patient's PDFs, and a question about one patient.

Every route with {patient} takes PatientAccess, which checks the assignment before anything is read
(tests/clinic/test_router.py tries each one without access). The bodies and refusals are the document routes'.
"""

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from app.ask_notes.documents_router import (
    DocumentFieldsRequest,
    DocumentId,
    DocumentList,
    JobList,
    correct_fields,
    remove_document,
    send_file,
    take_upload,
)
from app.ask_notes.ingest_document import Document, UploadResult, list_documents
from app.ask_notes.jobs import list_jobs
from app.agent.router import AgentRequest, EmergencyFirst, stream_reply
from app.ask_notes.input_check import about_a_patient
from app.clinic import access, ask
from app.core import audit
from app.core.auth_router import CurrentUser
from app.core.db import connect

router = APIRouter(prefix="/clinic", tags=["clinic"])


class PatientName(BaseModel):
    id: str
    name: str
    born: date | None  # tells two patients of one name apart


class PatientList(BaseModel):
    patients: list[PatientName]


@dataclass(frozen=True)
class Access:
    owner_id: str  # the patient's
    actor_id: str  # the staff member's


def patient_access(patient: str, user: CurrentUser) -> Access:
    try:
        return Access(access.owner_of(user.id, patient), user.id)
    except access.NoAccess as error:
        raise HTTPException(status_code=404, detail={"code": "no_patient", "message": "Patient not found."}) from error


PatientAccess = Annotated[Access, Depends(patient_access)]


@router.get("/patients")
def patients_endpoint(user: CurrentUser) -> PatientList:
    return PatientList(patients=[PatientName(id=found.id, name=found.name, born=found.born) for found in access.patients_of(user.id)])


@router.post("/patients/{patient}/documents", response_model=UploadResult)
async def upload_endpoint(request: Request, access_to: PatientAccess) -> UploadResult | JSONResponse:
    return await take_upload(request, access_to.owner_id, access_to.actor_id)


@router.get("/patients/{patient}/documents")
def documents_endpoint(access_to: PatientAccess) -> DocumentList:
    return DocumentList(documents=list_documents(access_to.owner_id))


@router.get("/patients/{patient}/documents/jobs")
def jobs_endpoint(access_to: PatientAccess) -> JobList:
    return JobList(jobs=list_jobs(access_to.owner_id))


@router.put("/patients/{patient}/documents/{document_id}/fields")
def fields_endpoint(document_id: DocumentId, request: DocumentFieldsRequest, access_to: PatientAccess) -> Document:
    fixed = correct_fields(document_id, request, access_to.owner_id, access_to.actor_id)
    ask.forget(access_to.owner_id)  # or an earlier answer's value could be repeated
    return fixed


@router.delete("/patients/{patient}/documents/{document_id}", status_code=204)
def delete_endpoint(document_id: DocumentId, access_to: PatientAccess) -> None:
    remove_document(document_id, access_to.owner_id, access_to.actor_id)
    ask.forget(access_to.owner_id)  # every staff member's conversation about this patient, not only the caller's


@router.get("/patients/{patient}/documents/{document_id}/file")
def file_endpoint(document_id: DocumentId, access_to: PatientAccess) -> FileResponse:
    return send_file(document_id, access_to.owner_id, access_to.actor_id)


def record_question(access_to: Access) -> None:
    """Who asked about which patient. No question text."""
    with connect(with_vectors=False) as conn:
        audit.record(conn, "patient_asked", access_to.actor_id, patient_id=access_to.owner_id)


class PatientEmergencyFirst(EmergencyFirst):
    """The same order, with the rules for a question about a patient: also when the session or the access is refused."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def checked(request: Request) -> Response:
            with about_a_patient():
                return await handler(request)

        return checked


async def ask_endpoint(request: AgentRequest, access_to: PatientAccess) -> Response:
    await run_in_threadpool(record_question, access_to)
    return await stream_reply(request.question, access_to.actor_id,
                              ask.runner(request.question, str(request.conversation_id), access_to.owner_id, access_to.actor_id))


router.add_api_route("/patients/{patient}/agent/stream", ask_endpoint, methods=["POST"], route_class_override=PatientEmergencyFirst)

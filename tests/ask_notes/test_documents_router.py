"""POST /documents: the refusals and the plumbing. The fake PDFs are invented; no model, no database (the save has its own tests)."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Protocol, cast

import anyio
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.api import app
from app.ask_notes import documents_router
from app.ask_notes.documents_router import CLINIC_PDF_READS, PDF_READS, UPLOAD_LIMIT, take_upload
from app.ask_notes.ingest_document import Document, UploadResult
from app.ask_notes.pdf_check import MAX_BYTES, MAX_CHILDREN, REFUSALS
from app.core.audit import PATIENT_PREFIX

client = TestClient(app, base_url="http://localhost")
UPLOAD_BODY_BYTES = UPLOAD_LIMIT[0]
EMBED_MODEL = "nomic-embed-text"
FAKE_PDFS = Path(__file__).parents[2] / "eval" / "redesign" / "documents"


@pytest.fixture(autouse=True)
def no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refusal happens before anything is saved, so these tests need neither Postgres nor a model."""
    monkeypatch.setenv("EMBED_MODEL", EMBED_MODEL)
    monkeypatch.setattr("app.ask_notes.ingest_document.saved_document", lambda sha, embed_model, user_id: None)


def pdf(name: str) -> bytes:
    return (FAKE_PDFS / name).read_bytes()


class Reply(Protocol):  # what the test client returns, whichever HTTP library Starlette uses under it
    status_code: int

    def json(self) -> Any: ...


def assert_refused(response: Reply, code: str) -> None:
    status, message = REFUSALS[code]
    assert response.status_code == status
    assert response.json() == {"detail": {"code": code, "message": message}}  # the spec's shape, nothing from the file


def uploaded(name: str = "01-knee-consultation.pdf") -> UploadResult:
    document = Document(id=7, title=name, page_count=1, doc_date=None, doctor=None, clinic=None, diagnosis=None, medications=None,
                        follow_ups=None, body_part=None, doc_type=None)
    return UploadResult(document=document, created=True, chunks=3)


def test_a_pdf_reaches_the_save_with_its_name_its_bytes_and_the_embedding_model(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[bytes, str | None, str]] = []

    def fake_ingest(data: bytes, name: str | None, embed_model: str, user_id: str, limited: bool, actor_id: str | None) -> UploadResult:
        seen.append((data, name, embed_model))
        return uploaded()

    monkeypatch.setattr("app.ask_notes.documents_router.submit", fake_ingest)
    data = pdf("01-knee-consultation.pdf")
    response = client.post("/documents", files={"file": ("any-name.pdf", data, "application/pdf")})
    assert response.status_code == 200
    assert response.json()["created"] is True and response.json()["chunks"] == 3 and response.json()["document"]["id"] == 7
    assert seen == [(data, "any-name.pdf", EMBED_MODEL)]


def test_a_new_file_answers_202_with_the_id_of_its_job(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.ask_notes.documents_router.submit", lambda data, name, embed_model, user_id, limited, actor_id: 41)
    response = client.post("/documents", files={"file": ("a.pdf", pdf("01-knee-consultation.pdf"), "application/pdf")})
    assert response.status_code == 202 and response.json() == {"job_id": 41}


def test_the_file_name_and_type_do_not_decide_what_it_is() -> None:
    response = client.post("/documents", files={"file": ("report.pdf", b"PK\x03\x04 a zip", "application/pdf")})
    assert_refused(response, "not_pdf")


def test_an_empty_file_is_refused() -> None:
    assert_refused(client.post("/documents", files={"file": ("a.pdf", b"", "application/pdf")}), "empty")


def test_a_file_just_over_10_mb_is_refused_by_the_check() -> None:
    data = b"%PDF-1.4\n" + b"0" * MAX_BYTES  # the whole body still fits the upload limit
    assert_refused(client.post("/documents", files={"file": ("a.pdf", data, "application/pdf")}), "too_large")


def test_a_body_over_the_upload_limit_is_refused_before_it_is_read() -> None:
    data = b"%PDF-1.4\n" + b"0" * UPLOAD_BODY_BYTES
    assert_refused(client.post("/documents", files={"file": ("a.pdf", data, "application/pdf")}), "too_large")


def test_a_body_sent_in_chunks_over_the_limit_is_still_too_large() -> None:
    """No Content-Length, so the bytes are counted as they arrive: the answer must be 413, not bad_upload."""
    boundary = "upload-boundary"

    def chunks() -> Iterator[bytes]:
        yield f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n%PDF-1.4\n'.encode()
        for _ in range(UPLOAD_BODY_BYTES // 100_000 + 2):
            yield b"0" * 100_000
        yield f"\r\n--{boundary}--\r\n".encode()

    response = client.post("/documents", content=chunks(), headers={"content-type": f"multipart/form-data; boundary={boundary}"})
    assert_refused(response, "too_large")


def test_a_multipart_body_with_no_boundary_is_refused() -> None:
    response = client.post("/documents", content=b"x", headers={"content-type": "multipart/form-data"})
    assert_refused(response, "bad_upload")


def test_eleven_files_are_refused_as_a_bad_upload() -> None:
    files = [("file", (f"{number}.pdf", b"%PDF-1.4", "application/pdf")) for number in range(11)]
    assert_refused(client.post("/documents", files=files), "bad_upload")


def test_two_files_are_refused() -> None:
    files = [("file", ("a.pdf", pdf("01-knee-consultation.pdf"), "application/pdf")),
             ("file", ("b.pdf", pdf("02-shoulder-letter.pdf"), "application/pdf"))]
    assert_refused(client.post("/documents", files=files), "bad_upload")


def test_no_file_is_refused() -> None:
    assert_refused(client.post("/documents", data={"note": "hello"}), "bad_upload")


def test_a_file_in_the_wrong_field_is_refused() -> None:
    response = client.post("/documents", files={"upload": ("a.pdf", pdf("01-knee-consultation.pdf"), "application/pdf")})
    assert_refused(response, "bad_upload")


def test_a_file_with_an_extra_field_is_refused() -> None:
    response = client.post(
        "/documents", data={"user_id": "someone-else"},
        files={"file": ("a.pdf", pdf("01-knee-consultation.pdf"), "application/pdf")},
    )
    assert_refused(response, "bad_upload")


def test_a_json_body_is_refused() -> None:
    assert_refused(client.post("/documents", json={"file": "x"}), "bad_upload")


def test_other_routes_keep_the_1_mb_limit() -> None:
    body = b'{"text": "' + b"x" * 1_000_000 + b'"}'
    response = client.post("/notes", content=body, headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert "larger than" in response.json()["detail"]


def test_the_wait_for_a_free_child_is_a_limiter_of_two_not_a_thread_of_the_shared_pool() -> None:
    assert PDF_READS.total_tokens == MAX_CHILDREN == 2


def test_a_patients_upload_does_not_take_a_journal_place(monkeypatch: pytest.MonkeyPatch) -> None:
    taken: list[tuple[float, float]] = []

    async def one_file(request: object) -> tuple[str, bytes]:
        return "made-up.pdf", b"%PDF-"

    def submit(*args: object, **kwargs: object) -> int:
        taken.append((PDF_READS.borrowed_tokens, CLINIC_PDF_READS.borrowed_tokens))
        return 1

    monkeypatch.setattr(documents_router, "read_one_file", one_file)
    monkeypatch.setattr(documents_router, "submit", submit)
    monkeypatch.setenv("EMBED_MODEL", "made-up-model")
    for owner in (f"{PATIENT_PREFIX}made-up", "u_made_up"):
        anyio.run(take_upload, cast(Request, None), owner)
    assert taken == [(0, 1), (1, 0)]


def test_more_uploads_than_places_all_get_their_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.ask_notes.documents_router.submit", lambda data, name, embed_model, user_id, limited, actor_id: uploaded())
    # startup runs here: no Ollama, and no database
    for warm_up in ("app.core.llm.warm_up", "app.core.embed.warm_up", "app.api.remove_old_rows"):
        monkeypatch.setattr(warm_up, lambda: None)
    data = pdf("01-knee-consultation.pdf")
    # one event loop for all five, like the real server (the limiter belongs to it)
    with TestClient(app, base_url="http://localhost") as one_server:
        with ThreadPoolExecutor(max_workers=5) as pool:
            replies = list(pool.map(lambda _: one_server.post("/documents", files={"file": ("a.pdf", data, "application/pdf")}), range(5)))
    assert [reply.status_code for reply in replies] == [200] * 5

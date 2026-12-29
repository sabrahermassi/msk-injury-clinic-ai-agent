"""The limits on saved notes, uploads, the library and summaries. Fake models; the upload tests need Postgres."""

from datetime import date

import pytest

from app.ask_notes import jobs
from app.ask_notes import router as notes_router
from app.ask_notes.ingest import IngestResult
from app.core import rate_limits
from app.journal import router as journal_router
from app.journal.highlights import Highlights
from tests.ask_notes.test_jobs import (  # noqa: F401 - the fixtures
    client, empty_queue, listed, one, pytestmark, schema, upload,
)
from tests.ask_notes.test_ingest_document import models  # noqa: F401
from tests.ask_notes.test_ingest_document import pdf
from tests.conftest import TEST_USER

count, give_back = rate_limits.count, rate_limits.give_back  # read before conftest turns counting off


@pytest.fixture(autouse=True)
def counting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rate_limits, "count", count)
    monkeypatch.setattr(rate_limits, "give_back", give_back)
    remove_counts()


def remove_counts() -> None:
    one("DELETE FROM rate_events WHERE user_id = %s RETURNING 1", TEST_USER)


def counted(kind: str) -> object:
    found = one("SELECT count(*) FROM rate_events WHERE user_id = %s AND kind = %s", TEST_USER, kind)
    assert found is not None
    return found[0]


def post_pdf(data: bytes) -> tuple[int, str]:
    answer = client.post("/documents", files={"file": ("a.pdf", data, "application/pdf")})
    return answer.status_code, str(answer.json().get("detail", {}).get("code"))


def other_pdf() -> bytes:
    return pdf() + b"\n% another file\n"


def test_only_a_new_saved_note_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    created = [True, False]
    monkeypatch.setattr(notes_router, "ingest_note", lambda *args: IngestResult(note_id=1, chunks=1, created=created.pop(0)))
    for _ in range(2):
        assert client.post("/notes", json={"text": "knee sore"}).status_code == 200
    assert counted("notes") == 1


def test_a_note_over_the_limit_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RATE_LIMIT_NOTES", "0")
    monkeypatch.setattr(notes_router, "ingest_note", lambda *args: pytest.fail("the model was called"))
    assert client.post("/notes", json={"text": "knee sore"}).status_code == 429


def test_the_same_waiting_file_and_a_refused_one_are_not_new_uploads(monkeypatch: pytest.MonkeyPatch) -> None:
    upload()
    upload()
    assert post_pdf(b"not a pdf")[0] == 415
    assert counted("uploads") == 1
    monkeypatch.setenv("RATE_LIMIT_UPLOADS", "1")
    assert post_pdf(other_pdf())[0] == 429
    assert len(listed()) == 1  # nothing was queued for it


@pytest.mark.parametrize(("setting", "value"), [("RATE_LIMIT_PDFS_KEPT", "1"), ("RATE_LIMIT_PDF_BYTES", "100")])
def test_a_full_library_refuses_a_new_file_before_it_is_saved(setting: str, value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if setting == "RATE_LIMIT_PDFS_KEPT":
        upload()
    monkeypatch.setenv(setting, value)
    before = len(listed())
    assert post_pdf(other_pdf()) == (409, "library_full")
    assert len(listed()) == before


def test_a_job_that_cannot_be_added_is_not_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "clean_title", lambda name: "a\x00b")  # Postgres refuses the row, after the count
    assert post_pdf(pdf())[1] == "save_failed"
    assert counted("uploads") == 0


def test_each_summary_request_is_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    empty = Highlights(status="ok", highlights=[], notes_read=0, notes_in_range=0, dropped=0)
    monkeypatch.setattr(journal_router, "highlights", lambda *args, **kwargs: empty)
    monkeypatch.setenv("RATE_LIMIT_SUMMARIES", "1,5")
    body = {"body_part": "knee", "date_from": str(date(2020, 1, 1))}
    assert [client.post("/journal/summary/highlights", json=body).status_code for _ in range(2)] == [200, 429]

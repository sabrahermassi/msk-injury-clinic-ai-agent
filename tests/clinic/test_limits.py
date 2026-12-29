"""A patient's PDFs have the clinic's limits; a journal account keeps its own."""

import os
import sys
from collections.abc import Iterator

import pytest

from app.ask_notes import jobs
from app.ask_notes.setup_db import setup_db
from app.ask_notes.pdf_check import CLINIC, CLINIC_MESSAGES, JOURNAL, REFUSALS, PdfRefused, check_bytes, check_pdf_isolated, limits_of
from app.core import rate_limits
from app.core.audit import PATIENT_PREFIX
from tests.ask_notes.test_ingest_document import pdf
from tests.ask_notes.test_pdf_check import dense_report
from tests.clinic.test_access import account, patients  # noqa: F401

needs_database = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see README.md)")


def test_the_limits_follow_the_owner_of_the_pdf() -> None:
    assert limits_of(f"{PATIENT_PREFIX}abc") == CLINIC and limits_of("u_abc") == JOURNAL
    assert (CLINIC.max_bytes, CLINIC.max_pages) == (50 * 1024 * 1024, 500)
    assert (JOURNAL.max_bytes, JOURNAL.max_pages) == (10 * 1024 * 1024, 50)


def test_each_refusal_names_the_number_of_its_own_limit() -> None:
    big = b"%PDF-" + b"0" * JOURNAL.max_bytes
    check_bytes(big, CLINIC)
    with pytest.raises(PdfRefused) as journal:
        check_bytes(big)
    with pytest.raises(PdfRefused) as clinic:
        check_bytes(b"%PDF-" + b"0" * CLINIC.max_bytes, CLINIC)
    assert journal.value.message == "This PDF is larger than 10 MB."
    assert clinic.value.message == "This PDF is larger than 50 MB."
    assert set(CLINIC_MESSAGES) <= set(REFUSALS)
    for count, words in ((CLINIC.max_pages, "too_many_pages"), (rate_limits.CLINIC_PDFS_KEPT, "library_full")):
        assert f"{count:,}" in CLINIC_MESSAGES[words]
    assert f"{rate_limits.CLINIC_PDF_BYTES_KEPT // 1024**3} GB" in CLINIC_MESSAGES["library_full"]
    assert dict(rate_limits.windows_of(rate_limits.CLINIC_UPLOADS)) == {1000: rate_limits.DAY}


def test_a_journal_pdf_over_50_pages_is_refused_and_a_patients_is_read() -> None:
    data = dense_report(51)
    with pytest.raises(PdfRefused) as refused:
        check_pdf_isolated(data, seconds=60)
    assert (refused.value.code, refused.value.message) == ("too_many_pages", "This PDF has more than 50 pages.")
    assert len(check_pdf_isolated(data, limits=CLINIC).pages) == 51


@pytest.mark.skipif(sys.platform != "linux", reason="the memory limit is Linux only; CI runs it")
def test_500_full_pages_fit_under_the_clinics_time_and_memory() -> None:
    assert len(check_pdf_isolated(dense_report(500), limits=CLINIC).pages) == 500


# Asked for by the database tests only: test_access's `schema` runs for every test of a module that imports it.
@pytest.fixture(scope="module")
def database() -> None:
    setup_db()


@pytest.fixture
def empty_queue(database: None, patients: tuple[str, str]) -> Iterator[tuple[str, str]]:  # noqa: F811
    from app.core.db import connect

    yield patients
    with connect(with_vectors=False) as conn:
        conn.execute("DELETE FROM jobs WHERE user_id = ANY(%s)", (list(patients),))


@needs_database
def test_the_clinics_library_counts_all_patients_together(empty_queue: tuple[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    one, two = empty_queue
    user, _, _ = account("clinician")
    jobs.submit(pdf(), "one.pdf", "made-up-model", one, limited=True, actor_id=user)
    monkeypatch.setenv("RATE_LIMIT_CLINIC_PDFS_KEPT", "1")
    with pytest.raises(PdfRefused) as full:
        jobs.submit(pdf() + b"\n", "two.pdf", "made-up-model", two, limited=True, actor_id=user)
    assert (full.value.code, full.value.message) == ("library_full", CLINIC_MESSAGES["library_full"])
    assert jobs.submit(pdf() + b"\n", "mine.pdf", "made-up-model", user, limited=True)  # the journal's library is its own

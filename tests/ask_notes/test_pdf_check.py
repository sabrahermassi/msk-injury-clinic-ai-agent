import logging
import multiprocessing
import os
import random
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any

import pdfplumber
import pytest
from pdfplumber.page import Page

from app.ask_notes import pdf_check
from app.ask_notes.pdf_check import CHECK_SECONDS, MAX_BYTES, MAX_PAGES, REFUSALS, PdfRefused, check_pdf, check_pdf_isolated, looks_like_scan

FAKE_PDFS = Path(__file__).parents[2] / "eval" / "redesign" / "documents"  # the 15 invented PDFs, no real patient


def read(name: str) -> bytes:
    return (FAKE_PDFS / name).read_bytes()


def refused(data: bytes) -> PdfRefused:
    with pytest.raises(PdfRefused) as caught:
        check_pdf(data)
    return caught.value


@pytest.mark.parametrize("name, pages", [
    ("01-knee-consultation.pdf", 1),
    ("03-lab-results.pdf", 1),
    ("06-discharge-wrist-table.pdf", 1),
    ("09-elbow-no-fields.pdf", 1),  # the least text of the real PDFs: 320 characters
    ("10-wrist-hidden-text.pdf", 1),
    ("11-knee-long-report.pdf", 39),
])
def test_a_text_pdf_passes_and_gives_its_text_per_page(name: str, pages: int) -> None:
    result = check_pdf(read(name))
    assert len(result.pages) == pages
    assert result.blank_pages == []
    assert all(page for page in result.pages)


def test_a_scan_is_refused_with_the_scan_message() -> None:
    error = refused(read("12-scanned.pdf"))
    assert (error.status, error.code) == (422, "no_text")
    assert "it's a scan" in error.message


def test_a_partly_scanned_pdf_passes_and_lists_its_blank_pages() -> None:
    result = check_pdf(read("13-partly-scanned.pdf"))
    assert len(result.pages) == 2
    assert result.blank_pages == [2]


def test_a_password_protected_pdf_is_unreadable() -> None:
    error = refused(read("14-password-protected.pdf"))
    assert (error.status, error.code) == (422, "unreadable")


def test_more_than_50_pages_is_refused() -> None:
    error = refused(read("15-over-page-limit.pdf"))
    assert (error.status, error.code) == (422, "too_many_pages")


def test_an_empty_file_is_refused() -> None:
    error = refused(b"")
    assert (error.status, error.code) == (422, "empty")


def test_a_file_that_is_not_a_pdf_is_refused_by_its_content() -> None:
    error = refused(b"PK\x03\x04 this is a zip that someone named report.pdf")
    assert (error.status, error.code) == (415, "not_pdf")


def test_a_file_over_10_mb_is_refused_before_it_is_read() -> None:
    error = refused(b"%PDF-1.4\n" + b"0" * MAX_BYTES)
    assert (error.status, error.code) == (413, "too_large")


@pytest.mark.parametrize("data", [b"%PDF-1.4\nnot really a pdf", read("01-knee-consultation.pdf")[:3000]])
def test_a_damaged_or_cut_off_pdf_is_unreadable(data: bytes) -> None:
    error = refused(data)
    assert (error.status, error.code) == (422, "unreadable")


@pytest.mark.parametrize("pages, scan", [
    (["x" * 199], True),  # under 200 in total
    (["x" * 200], False),
    (["x" * 20] * 10, True),  # 200 in total but 20 a page
    (["x" * 25] * 10, False),  # 25 a page
    ([" " * 500], True),  # spaces are not text
    (["x" * 500, "", ""], False),  # one page with text carries a partly scanned file
])
def test_the_scan_rule_edges(pages: list[str], scan: bool) -> None:
    assert looks_like_scan(pages) is scan


def test_every_refusal_has_a_message_that_says_what_to_do_and_no_file_content() -> None:
    assert set(REFUSALS) == {"not_pdf", "too_large", "too_many_pages", "no_text", "empty", "unreadable", "bad_upload",
                            "fields_failed", "model_down", "save_failed", "library_full"}
    statuses = {code: status for code, (status, _) in REFUSALS.items()}
    assert statuses == {
        "not_pdf": 415, "too_large": 413, "too_many_pages": 422, "no_text": 422, "empty": 422, "unreadable": 422, "bad_upload": 400,
        "fields_failed": 503, "model_down": 503, "save_failed": 500, "library_full": 409,
    }
    for _, message in REFUSALS.values():
        assert message.endswith(".") and len(message) < 120


def damaged(name: str, seed: int) -> bytes:
    """The same PDF with 30 bytes changed at places chosen by the seed: a damaged file."""
    generator = random.Random(seed)
    data = bytearray(read(name))
    for _ in range(30):
        data[generator.randrange(200, len(data) - 200)] = generator.randrange(256)
    return bytes(data)


@pytest.mark.parametrize("seed", [0, 10])  # these two make pdfminer raise MalformedPDFException, not PdfminerException
def test_a_damaged_page_is_unreadable_not_a_crash(seed: int) -> None:
    error = refused(damaged("11-knee-long-report.pdf", seed))
    assert (error.status, error.code) == (422, "unreadable")


@pytest.mark.parametrize("failure", [TypeError("bad operand"), ValueError("bad value"), RecursionError()])
def test_any_error_inside_the_parser_is_unreadable(monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    def broken(*args: Any, **kwargs: Any) -> Any:
        raise failure

    monkeypatch.setattr(pdfplumber, "open", broken)
    assert refused(read("01-knee-consultation.pdf")).code == "unreadable"


def test_a_damaged_pdf_writes_no_pieces_of_the_file_to_the_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    refused(damaged("11-knee-long-report.pdf", 0))
    assert not [record for record in caplog.records if record.name.startswith(("pdfminer", "pdfplumber"))]
    ours = [record.getMessage() for record in caplog.records if record.name == "app.ask_notes.pdf_check"]
    assert ours == ["PDF could not be read: MalformedPDFException"]  # the class name only, never the message


def drawing_bomb(repeats: int) -> bytes:
    """A one-page PDF of a few KB whose page repeats a text command `repeats` times: small to send, slow to read."""
    stream = zlib.compress(b"BT /F1 12 Tf (Hello world, knee pain) Tj ET\n" * repeats)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)


def test_the_isolated_check_gives_the_same_text_as_the_plain_check() -> None:
    data = read("01-knee-consultation.pdf")
    assert check_pdf_isolated(data) == check_pdf(data)


def test_a_refusal_in_the_child_comes_back_with_its_own_code() -> None:
    assert refused_isolated(read("12-scanned.pdf")).code == "no_text"
    assert refused_isolated(read("14-password-protected.pdf")).code == "unreadable"


def refused_isolated(data: bytes, seconds: float = CHECK_SECONDS) -> PdfRefused:
    with pytest.raises(PdfRefused) as caught:
        check_pdf_isolated(data, seconds)
    return caught.value


def test_a_file_that_makes_the_parser_work_too_long_is_stopped_and_unreadable() -> None:
    bomb = drawing_bomb(40_000)  # a few KB; read to the end it takes about 18 s and about 2 GB
    assert len(bomb) < 10_000
    started = time.monotonic()
    error = refused_isolated(bomb, seconds=1.0)
    assert (error.status, error.code) == (422, "unreadable")
    assert time.monotonic() - started < 4  # it was stopped, not read to the end
    assert multiprocessing.active_children() == []  # and the child is gone


def test_a_normal_file_is_not_slowed_to_the_limit() -> None:
    started = time.monotonic()
    check_pdf_isolated(read("11-knee-long-report.pdf"))  # the slowest fake PDF, 39 pages
    assert time.monotonic() - started < CHECK_SECONDS / 2


def dies_without_answering(connection: Any, data: bytes, limits: Any) -> None:
    os._exit(1)  # like a child that ran out of memory: no answer, no error


def test_a_child_that_dies_without_answering_is_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_check, "run_check_in_child", dies_without_answering)
    assert refused_isolated(read("01-knee-consultation.pdf")).code == "unreadable"


def test_a_file_refused_for_its_bytes_alone_starts_no_child(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_child(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a process was started")

    monkeypatch.setattr(multiprocessing, "get_context", no_child)
    assert refused_isolated(b"").code == "empty"
    assert refused_isolated(b"not a pdf").code == "not_pdf"
    assert refused_isolated(b"%PDF-" + b"0" * MAX_BYTES).code == "too_large"


def dies_half_way_through_answering(connection: Any, data: bytes, limits: Any) -> None:
    os.write(connection.fileno(), struct.pack("!i", 1000) + b"abc")  # a message that says 1000 bytes, then 3, then death
    os._exit(1)


def test_a_child_that_dies_half_way_through_answering_is_unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_check, "run_check_in_child", dies_half_way_through_answering)
    assert refused_isolated(read("01-knee-consultation.pdf")).code == "unreadable"  # the OSError, not the EOFError


def made_pdf(content: bytes, pages: int = 1) -> bytes:
    """A PDF whose pages all draw the same content, in Helvetica."""
    stream = zlib.compress(content)
    kids = b" ".join(b"%d 0 R" % (5 + number) for number in range(pages))
    page = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 4 0 R >> >> /Contents 3 0 R >>"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % pages,
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        *[page] * pages,
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


def heavy_pdf(lines: int = 30_000) -> bytes:
    """A small file whose one page holds 300,000 characters, which takes the parser hundreds of MB."""
    return made_pdf(b"BT /F1 10 Tf " + b"10 10 Td (abcdefghij) Tj " * lines + b"ET")


def dense_report(pages: int = MAX_PAGES) -> bytes:
    """The most a real report holds: every page full of lines of text."""
    line = b"0 -16 Td (The left knee was stiff in the morning and eased after walking for a while.) Tj "
    return made_pdf(b"BT /F1 10 Tf 50 780 Td " + line * 45 + b"ET", pages)


linux_only = pytest.mark.skipif(sys.platform != "linux", reason="the memory limit is Linux only; CI runs it")


@linux_only
def test_a_pdf_that_needs_too_much_memory_is_stopped_by_the_limit(caplog: pytest.LogCaptureFixture) -> None:
    started = time.monotonic()
    with pytest.raises(PdfRefused) as refusal:
        check_pdf_isolated(heavy_pdf(), seconds=60)
    assert refusal.value.code == "unreadable" and time.monotonic() - started < 60  # the limit stopped it, not the clock


@linux_only
@pytest.mark.parametrize("name", ["11-knee-long-report.pdf", "16-lumbar-rehabilitation.pdf", "18-hip-letter-long.pdf"])
def test_the_largest_fake_pdfs_fit_under_the_memory_limit(name: str) -> None:
    assert check_pdf_isolated(read(name), seconds=60).pages


@linux_only
def test_a_full_report_of_the_most_pages_fits_under_the_memory_limit() -> None:
    assert len(check_pdf_isolated(dense_report(), seconds=60).pages) == MAX_PAGES


def test_every_page_is_freed_after_it_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    done: list[tuple[str, int]] = []
    extract, close = Page.extract_text, Page.close

    def read_text(page: Page, **kwargs: Any) -> str:
        if type(page) is Page:  # not a cropped part of one
            done.append(("read", page.page_number))
        return extract(page, **kwargs)

    def closed(page: Page) -> None:
        done.append(("closed", page.page_number))
        close(page)

    monkeypatch.setattr(Page, "extract_text", read_text)
    monkeypatch.setattr(Page, "close", closed)
    assert len(check_pdf(dense_report(3)).pages) == 3
    # before the next page is read, not only when the file closes
    assert done[:6] == [(what, number) for number in (1, 2, 3) for what in ("read", "closed")]


@linux_only
def test_a_tighter_limit_already_there_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    import resource  # not on Windows

    def never(*args: Any) -> None:
        raise AssertionError("the limit was changed")

    monkeypatch.setattr(resource, "getrlimit", lambda which: (2**20, 2**20))
    monkeypatch.setattr(resource, "setrlimit", never)
    assert pdf_check.check_within_memory(read("01-knee-consultation.pdf")).pages

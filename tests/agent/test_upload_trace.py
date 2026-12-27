from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agent import upload_trace
from app.ask_notes import ingest_document as ingest


def test_an_upload_keeps_its_chunk_count_and_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF")
    saved = SimpleNamespace(chunks=3, blank_pages=[], document=SimpleNamespace(id=7))
    monkeypatch.setattr(ingest, "ingest_document", lambda *_: saved)
    record, document_id = upload_trace.upload(path, "model", "user")
    assert (record["file"], record["chunks"], document_id) == ("a.pdf", 3, 7)


def test_a_refused_upload_is_recorded_not_raised(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(b"")

    def refuse(*_: object) -> None:
        raise ValueError("empty file")

    monkeypatch.setattr(ingest, "ingest_document", refuse)
    record, document_id = upload_trace.upload(path, "model", "user")
    assert record["error"] == "ValueError: empty file" and document_id is None


def test_a_folder_outside_eval_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        upload_trace.main(["--pdfs", str(tmp_path)])
    assert "--pdfs must be a folder in eval/" in capsys.readouterr().err

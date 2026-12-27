from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.agent import upload_trace
from app.ask_notes import ingest as notes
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


def test_the_documents_folder_is_put_back_when_deleting_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("made up")

    monkeypatch.setattr(upload_trace, "require_eval_database", lambda reader: None)
    monkeypatch.setattr(upload_trace, "delete_leftovers", lambda prefix: None)
    monkeypatch.setattr(upload_trace, "delete_leftover_notes", lambda prefix: None)
    monkeypatch.setattr(upload_trace, "run_record", lambda files: {})
    monkeypatch.setattr(upload_trace, "result_path", lambda kind: tmp_path / "out.json")
    monkeypatch.setattr(upload_trace, "upload", lambda *_: ({"file": "a.pdf", "chunks": 1}, 7))
    monkeypatch.setattr(upload_trace, "save_note", lambda *_: ({"note": "n1", "chunks": 1}, 8))
    monkeypatch.setattr(notes, "delete_note", lambda *_: True)
    monkeypatch.setattr(ingest, "delete_document", fail)
    monkeypatch.setenv("EMBED_MODEL", "fake")
    before = ingest.DOCS_DIR
    with pytest.raises(RuntimeError):
        upload_trace.main([])
    assert ingest.DOCS_DIR == before


def test_a_failed_note_save_is_recorded_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise ValueError("made up")

    monkeypatch.setattr(notes, "ingest_note", fail)
    record, note_id = upload_trace.save_note({"id": "n1", "text": "Left knee hurts."}, "model", "user")
    assert (record["note"], record["error"], note_id) == ("n1", "ValueError: made up", None)
    [step] = record["trace"]
    assert (step["step"], step["error"]) == ("ingest_note", "ValueError: made up")


def test_saved_notes_are_deleted_after_the_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    deleted: list[int] = []
    monkeypatch.setattr(upload_trace, "require_eval_database", lambda reader: None)
    monkeypatch.setattr(upload_trace, "delete_leftovers", lambda prefix: None)
    monkeypatch.setattr(upload_trace, "delete_leftover_notes", lambda prefix: None)
    monkeypatch.setattr(upload_trace, "run_record", lambda files: {})
    monkeypatch.setattr(upload_trace, "result_path", lambda kind: tmp_path / "out.json")
    monkeypatch.setattr(upload_trace, "upload", lambda *_: ({"file": "a.pdf", "chunks": 1}, None))
    monkeypatch.setattr(upload_trace, "save_note", lambda note, *_: ({"note": note["id"], "chunks": 1}, 8))
    monkeypatch.setattr(notes, "delete_note", lambda note_id, user_id: deleted.append(note_id))
    monkeypatch.setenv("EMBED_MODEL", "fake")
    upload_trace.main(["--notes", "2"])
    assert deleted == [8, 8]


def test_a_note_count_below_one_is_refused() -> None:
    with pytest.raises(SystemExit):
        upload_trace.main(["--notes", "-1"])


def test_only_a_dead_runs_notes_are_deleted(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.execute.return_value.fetchall.return_value = [("trace-upload-1",), ("trace-upload-2",)]
    monkeypatch.setattr(upload_trace, "connect", lambda: conn)
    monkeypatch.setattr(upload_trace, "running", lambda pid: pid == 2)
    upload_trace.delete_leftover_notes("trace-upload")
    [delete] = [call.args for call in conn.execute.call_args_list if call.args[0].startswith("DELETE")]
    assert delete[1] == ("trace-upload-1",)

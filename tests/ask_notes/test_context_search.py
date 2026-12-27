"""How a run on the context test set is scored. No model and no database."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ask_notes import ingest_document as ingest
from app.ask_notes.evaluation import context_search as cs
from app.ask_notes.pdf_chunker import PdfChunk
from app.ask_notes.pdf_fields import DocumentFields, FieldsFailed
from app.core.model_call import ModelUnavailableError


def test_filler_is_a_patient_block_a_sign_off_or_a_letterhead() -> None:
    assert cs.is_filler(None, "Alder Rehab\n3 Weir Street, Easton")
    assert cs.is_filler("Clinic letter", "Patient: Ava Testcase Date: 14 June 2024")
    assert cs.is_filler("Gym", "Yours sincerely,")
    assert not cs.is_filler("Gym", "Leg press is fine up to 60 kg.")
    assert not cs.is_filler(None, "You may swim breaststroke.")


def test_scores_need_every_piece_and_together_needs_one_chunk() -> None:
    assert cs.holds_all(["The  Knee", "it helped"], ["the knee", "it helped"])
    assert not cs.in_one_piece(["the knee", "it helped"], ["the knee", "it helped"])
    assert cs.in_one_piece(["the knee\nit helped"], ["the knee", "it helped"])


def test_an_answer_is_right_only_with_every_needed_word() -> None:
    assert cs.is_right("Nine  days of relief.", [["nine days", "9 days"]])
    assert not cs.is_right("Very sore.", [["sore"], ["better"]])


def test_a_pdf_with_unreadable_fields_is_kept_with_none(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(chunks: list[PdfChunk]) -> DocumentFields:
        raise FieldsFailed

    monkeypatch.setattr(cs, "fields_of", fail)
    assert cs.read_fields([], "a.pdf").doc_date is None


def test_an_unknown_variant_is_refused() -> None:
    with pytest.raises(SystemExit):
        cs.main(["--variants", "no_filler"])


def test_a_timeout_is_a_wrong_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(question: str, found: list[object]) -> None:
        raise ModelUnavailableError("slow")

    monkeypatch.setattr("app.ask_notes.answer.answer_from_chunks", slow)
    scored = cs.answered("q", [SimpleNamespace()], [["a"]])  # type: ignore[list-item]
    assert scored["timed_out"] and not scored["right"]


def test_nothing_found_is_refused_without_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.ask_notes.answer.answer_from_chunks", lambda *args: pytest.fail("the model was asked"))
    scored = cs.answered("q", [], [["a"]])
    assert scored["refused"] and not scored["right"] and not scored["timed_out"]


def test_a_run_keeps_its_pdfs_out_of_the_journal_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    journal, folders = ingest.DOCS_DIR, []

    def run(*args: object) -> list[dict[str, object]]:
        folders.append(ingest.DOCS_DIR)
        return [{"kind": "k", "together": True, "reaches": True, "chars": 1, "passages": 1, "filler": 0}]

    monkeypatch.setattr(cs, "require_eval_database", lambda **kwargs: None)
    monkeypatch.setattr(cs, "delete_leftovers", lambda prefix: folders.append(ingest.DOCS_DIR))
    monkeypatch.setattr(cs, "run_variant", run)
    monkeypatch.setattr(cs, "RESULTS", tmp_path)
    cs.main(["--variants", "joined"])
    assert len(folders) == 2 and journal not in folders and ingest.DOCS_DIR == journal


@pytest.mark.parametrize(("name", "together"), [("baseline", False), ("joined", True)])
def test_a_run_saves_scores_and_removes_the_pdfs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, together: bool
) -> None:
    (tmp_path / "dev").mkdir()
    (tmp_path / "dev" / "a.pdf").write_bytes(b"pdf")
    (tmp_path / "dev.json").write_text(json.dumps([{"type": "later_entry", "q": "q", "must": [["helped"]]}]), encoding="utf-8")
    (tmp_path / "dev-passages.json").write_text(
        json.dumps([{"facts": [[{"source": "a", "text": "injection"}], [{"source": "a", "text": "it helped"}]]}]), encoding="utf-8")
    saved: list[list[str]] = []
    fields = DocumentFields.model_validate(dict.fromkeys(DocumentFields.model_fields))

    def upload(data: bytes, title: str, model: str, user: str) -> None:
        cut = [PdfChunk(0, 1, None, "text", "injection"), PdfChunk(1, 1, None, "text", "it helped")]
        read = vars(ingest)  # the run swaps these two on the upload module for its own
        read["fields_of"](cut)
        saved.append([c.text for c in read["join_small_chunks"](cut, None)])

    monkeypatch.setenv("EMBED_MODEL", "fake")
    monkeypatch.setattr(cs, "SET", tmp_path)
    monkeypatch.setattr(cs, "fields_of", lambda chunks: fields)
    monkeypatch.setattr(ingest, "ingest_document", upload)
    monkeypatch.setattr(ingest, "list_documents", lambda user: [SimpleNamespace(id=1, title="a.pdf")] if saved else [])
    monkeypatch.setattr(ingest, "delete_document", lambda document_id, user: saved.clear())
    monkeypatch.setattr(cs, "pieces_of", lambda *args: dict(enumerate(saved[0])))
    monkeypatch.setattr("app.ask_notes.answer.search_chunks", lambda *args: [])
    [row] = cs.run_variant("dev", name, {})
    assert row["together"] is together and not row["reaches"] and saved == []

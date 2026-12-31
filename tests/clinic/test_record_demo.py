import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.clinic import ask, load_fake, record_demo


def test_every_demo_question_list_belongs_to_a_made_up_patient() -> None:
    wanted = record_demo.demo_questions(record_demo.QUESTIONS.read_text(encoding="utf-8"))
    made_up = set(record_demo.recorded_patients())
    assert len(wanted) == 4
    assert set(wanted) <= made_up
    assert all(len(questions) == 6 for questions in wanted.values())


def test_every_demo_question_has_a_card() -> None:
    cards = (record_demo.ROOT / "web" / "src" / "demo" / "AskCard.tsx").read_text(encoding="utf-8")
    wanted = record_demo.demo_questions(record_demo.QUESTIONS.read_text(encoding="utf-8"))
    assert [question for questions in wanted.values() for question in questions if f'"{question}": [' not in cards] == []


def test_a_run_saves_the_answers_and_drops_files_of_earlier_runs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fakes, out = tmp_path / "fakes", tmp_path / "out"
    (fakes / "patients" / "pat").mkdir(parents=True)
    (fakes / "patients" / "pat" / "mri.pdf").write_bytes(b"%PDF new")
    (out / "files").mkdir(parents=True)
    (out / "files" / "99.pdf").write_bytes(b"%PDF old")
    questions = tmp_path / "questions.ts"
    questions.write_text('"Pat Made-Up|1990-01-01": ["What?",],', encoding="utf-8")
    document = SimpleNamespace(id=3, title="mri.pdf", model_dump=lambda mode: {"id": 3})
    answer = {"at": 1.0, "event": {"stop_reason": "answered", "seconds": 1.0, "answer": "Yes."}}
    monkeypatch.setattr(record_demo, "require_eval_database", lambda: "injury_eval")
    monkeypatch.setattr(record_demo, "recorded_patients", lambda: {"Pat Made-Up|1990-01-01": ("pat", "Pat Made-Up", date(1990, 1, 1))})
    monkeypatch.setattr(load_fake, "FAKES", fakes)
    monkeypatch.setattr(load_fake, "patient_of", lambda folder, name, born: "owner")
    monkeypatch.setattr(record_demo, "list_documents", lambda owner_id: [document])
    monkeypatch.setattr(record_demo, "record", lambda question, owner_id: [answer])
    monkeypatch.setattr(record_demo, "QUESTIONS", questions)
    monkeypatch.setattr(record_demo, "OUT", out)

    record_demo.main([])

    assert [file.name for file in (out / "files").iterdir()] == ["3.pdf"]
    saved = json.loads((out / "recording.json").read_text(encoding="utf-8"))
    assert saved["patients"][0]["answers"] == {"What?": [answer]}


def test_a_failed_run_leaves_the_published_recording_alone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fakes, out = tmp_path / "fakes", tmp_path / "out"
    (fakes / "patients" / "pat").mkdir(parents=True)
    (fakes / "patients" / "pat" / "mri.pdf").write_bytes(b"%PDF new")
    (out / "files").mkdir(parents=True)
    (out / "files" / "3.pdf").write_bytes(b"%PDF old")
    questions = tmp_path / "questions.ts"
    questions.write_text('"Pat Made-Up|1990-01-01": ["What?",],', encoding="utf-8")

    def fail(question: str, owner_id: str) -> None:
        raise RuntimeError("the model stopped")

    monkeypatch.setattr(record_demo, "require_eval_database", lambda: "injury_eval")
    monkeypatch.setattr(record_demo, "recorded_patients", lambda: {"Pat Made-Up|1990-01-01": ("pat", "Pat Made-Up", date(1990, 1, 1))})
    monkeypatch.setattr(load_fake, "FAKES", fakes)
    monkeypatch.setattr(load_fake, "patient_of", lambda folder, name, born: "owner")
    monkeypatch.setattr(record_demo, "list_documents", lambda owner_id: [SimpleNamespace(id=3, title="mri.pdf")])
    monkeypatch.setattr(record_demo, "record", fail)
    monkeypatch.setattr(record_demo, "QUESTIONS", questions)
    monkeypatch.setattr(record_demo, "OUT", out)

    with pytest.raises(RuntimeError):
        record_demo.main([])

    assert (out / "files" / "3.pdf").read_bytes() == b"%PDF old"


def test_each_event_is_kept_with_the_time_it_came(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ask, "runner", lambda *_: lambda emit, _stop: emit({"type": "step"}))
    monkeypatch.setattr(record_demo, "for_trace", lambda event: event)
    monkeypatch.setattr(record_demo, "as_text", lambda event: f"data: {json.dumps(event)}\n\n")
    monkeypatch.setattr(record_demo, "done_event", lambda result, seconds: {"type": "done"})

    events = record_demo.record("What?", "owner")

    assert [event["event"] for event in events] == [{"type": "step"}, {"type": "done"}]
    assert all(event["at"] >= 0 for event in events)

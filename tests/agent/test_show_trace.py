import json
from pathlib import Path

import pytest

from app.agent import show_trace

STEP = {"step": "ask", "depth": 0, "in": ["When?"], "out": "April", "seconds": 0.1}


def test_one_question_of_one_run_is_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    outcomes = [{"number": 1, "run": run, "question": f"run {run}", "trace": [STEP]} for run in (1, 2)]
    monkeypatch.chdir(tmp_path)
    results = tmp_path / "eval" / "truth.json"
    results.parent.mkdir()
    results.write_text(json.dumps({"outcomes": outcomes}), encoding="utf-8")
    show_trace.main([str(results), "1", "--run", "2"])
    shown = capsys.readouterr().out
    assert "question: run 2" in shown and "1. ask" in shown


def test_a_name_that_matches_two_uploads_is_refused() -> None:
    data = {"uploads": [{"file": "2019-mri.pdf"}, {"file": "2022-mri.pdf"}]}
    assert show_trace.chosen(data, "2022", 1) == {"file": "2022-mri.pdf"}
    with pytest.raises(ValueError):
        show_trace.chosen(data, "mri", 1)


def test_a_golden_run_question_is_found_by_its_id() -> None:
    data = {"cases": [{"id": "lookup-1", "trace": [STEP]}, {"id": "lookup-10", "trace": []}]}
    assert show_trace.chosen(data, "lookup-1", 1)["trace"] == [STEP]


def test_a_note_of_an_upload_trace_is_found_by_its_id() -> None:
    data = {"uploads": [{"file": "a.pdf"}], "notes": [{"note": "s001"}]}
    assert show_trace.chosen(data, "s001", 1) == {"note": "s001"}

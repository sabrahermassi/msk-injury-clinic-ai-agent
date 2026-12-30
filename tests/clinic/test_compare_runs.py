"""Two saved clinic runs compared. No model and no database."""

import json
from pathlib import Path

import pytest

from app.clinic import compare_runs


@pytest.fixture(autouse=True)
def results_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(compare_runs, "RESULTS", tmp_path)


def saved(folder: Path, name: str, right_fact: int, leaks: int, passed: list[bool], question: str = "q1",
          rules: str = "a") -> str:
    result = dict.fromkeys((*compare_runs.MORE_IS_BETTER, *compare_runs.LESS_IS_BETTER, *compare_runs.SHOWN_ONLY), 0)
    result.update(right_fact=right_fact, leaks=leaks)
    runs = [{"rows": [{"id": question, "passed": ok}], "cases": []} for ok in passed]
    path = folder / f"{name}.json"
    made_with = {"question_files": {"golden.json": rules}}
    path.write_text(json.dumps({"made_with": made_with, "result": result, "asked": {"known": 1}, "size": {"pages": 1}, "runs": runs}), encoding="utf-8")
    return str(path)


def test_a_better_run_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    compare_runs.main([saved(tmp_path, "a", 1, 1, [False]), saved(tmp_path, "b", 2, 0, [True])])
    out = capsys.readouterr().out
    assert "better" in out and "worse" not in out


def test_more_leaks_is_worse(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        compare_runs.main([saved(tmp_path, "a", 1, 0, [True]), saved(tmp_path, "b", 1, 1, [True])])


def test_a_question_that_fails_in_most_runs_is_named(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        compare_runs.main([saved(tmp_path, "a", 1, 0, [True, True, False]), saved(tmp_path, "b", 1, 0, [True, False, False])])
    assert "Now failing: q1" in capsys.readouterr().out


def test_runs_with_different_questions_are_not_compared(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="q1, q2"):
        compare_runs.main([saved(tmp_path, "a", 1, 0, [True]), saved(tmp_path, "b", 2, 0, [True], question="q2")])


def test_runs_scored_by_different_question_files_are_not_compared(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="different question files"):
        compare_runs.main([saved(tmp_path, "a", 1, 0, [True]), saved(tmp_path, "b", 2, 0, [True], rules="b")])


def test_runs_of_a_different_length_are_not_compared(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="number of runs"):
        compare_runs.main([saved(tmp_path, "a", 1, 0, [True, True, True]), saved(tmp_path, "b", 1, 0, [True])])


def test_only_files_in_the_results_folder_are_read(tmp_path: Path) -> None:
    saved(tmp_path, "a", 1, 0, [True])
    compare_runs.main(["/somewhere/else/a.json", "../a.json"])


def test_a_saved_run_missing_a_number_is_not_compared(tmp_path: Path) -> None:
    before = Path(saved(tmp_path, "a", 1, 0, [True]))
    content = json.loads(before.read_text(encoding="utf-8"))
    del content["result"]["leaks"]
    before.write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(KeyError, match="leaks"):
        compare_runs.main([str(before), saved(tmp_path, "b", 1, 1, [True])])

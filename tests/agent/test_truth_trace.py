import json
from pathlib import Path

import pytest

from app.agent.truth_run import QUESTIONS, Question
from app.agent.truth_trace import Seen, failed_numbers, first_bad_box, main, watching
from app.ask_notes import answer as ask_notes
from app.core.run_record import file_hashes

QUESTION = Question(type="fact", q="What dose?", true="300 mg", source=[], expect="answer", must=[["300 mg"]], never=[])
SAVED = ["Gabapentin 300 mg at night."]


@pytest.mark.parametrize(
    ("tools", "seen", "box"),
    [
        (["askDatabase"], Seen(), "tool choice"),
        (["askNotes"], Seen(scopes=["out_of_scope"]), "off-topic check"),
        (["askNotes"], Seen(passages=["Another passage"]), "search"),
        (["askNotes"], Seen(passages=SAVED, replies=["200 mg"]), "model"),
        (["askNotes"], Seen(passages=SAVED, replies=["300 mg"], rejected=True), "answer check"),
        (["askNotes"], Seen(passages=SAVED, replies=["300 mg"]), "after askNotes"),
    ],
)
def test_the_first_box_that_loses_the_fact(tools: list[str], seen: Seen, box: str) -> None:
    assert first_bad_box(QUESTION, tools, seen, SAVED, ok=False) == box


def test_a_fact_in_no_saved_passage_points_at_the_saved_passages() -> None:
    assert first_bad_box(QUESTION, ["askNotes"], Seen(passages=["x"]), ["x"], ok=False) == "saved passages"


def test_an_answer_to_something_not_there_points_at_the_missing_check() -> None:
    question = QUESTION.model_copy(update={"expect": "refuse"})
    box = first_bad_box(question, ["askNotes"], Seen(passages=["x"]), [], ok=False)
    assert box == "no check that the passage is about the thing asked"


def test_watching_records_the_reply_and_puts_the_function_back(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = lambda messages, stream, model=None: ("raw", False)  # noqa: E731
    monkeypatch.setattr(ask_notes, "generate", fake)
    seen = Seen()
    with watching(seen):
        ask_notes.generate([{"content": "a"}, {"content": "b"}, {"content": "try again"}], None)
    assert seen.replies == ["raw"] and seen.retries == ["try again"]
    assert ask_notes.generate is fake


def test_only_the_untrue_questions_are_traced(tmp_path: Path) -> None:
    path = tmp_path / "results.json"
    outcomes = [{"number": 1, "true_ok": True}, {"number": 2, "true_ok": False}]
    path.write_text(json.dumps({"setup": {"question_files": file_hashes([QUESTIONS])}, "outcomes": outcomes}))
    assert failed_numbers(path) == {2}
    path.write_text(json.dumps({"setup": {"question_files": {}}, "outcomes": outcomes}))
    with pytest.raises(ValueError, match="was not made with"):
        failed_numbers(path)


def test_a_result_file_outside_the_results_folder_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--email", "name@example.com", "--results", str(tmp_path / "results.json")])
    assert "--results must be a file in" in capsys.readouterr().err


def test_a_reply_the_checks_turned_down_is_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    refused = ask_notes.AskResult(answer=ask_notes.REFUSAL, citations=[], refused=True)
    monkeypatch.setattr(ask_notes, "answer_from_chunks", lambda question, chunks, *a: refused)
    seen = Seen()
    with watching(seen):
        ask_notes.answer_from_chunks("q", [])
    assert seen.rejected and seen.searched == ["q"]

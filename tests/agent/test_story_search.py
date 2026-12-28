import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.agent import story_search
from app.agent.search_run import Marked, Passage
from app.agent.story_search import Recorded, as_the_agent, load_results, measure, reaches, searched_words
from app.agent.truth_run import Question
from app.ask_notes import answer as ask_notes
from app.ask_notes.retrieve import RetrievedChunk


def chunk(title: str, text: str) -> RetrievedChunk:
    return RetrievedChunk.model_construct(title=title, text=text, section_title=None)


FACTS = [[Passage(source="a-letter", text="60 degrees"), Passage(source="b-letter", text="sixty degrees")]]
ONE = Question(type="t", q="q", true="t", source=[], expect="answer", must=[], never=[])
TWO = ONE.model_copy(update={"then": "t"})


def test_the_words_must_be_in_their_own_document() -> None:
    assert reaches(FACTS, [chunk("a-letter.pdf", "Raise at 60  Degrees.")])
    assert not reaches(FACTS, [chunk("b-letter.pdf", "Raise at 60 degrees.")])
    assert not reaches([*FACTS, [Passage(source="a-letter", text="knee")]], [chunk("a-letter.pdf", "60 degrees")])


@pytest.mark.parametrize("question, recorded, words", [
    (ONE, None, ["q"]),
    (TWO, None, ["q", "t"]),
    (ONE, Recorded(searched=["first", "second"]), ["first", "second"]),
    (ONE, Recorded(searched=[]), []),
    (TWO, Recorded(searched=["first", "second"]), ["first", "second"]),
    (TWO, Recorded(searched=["first"]), []),
    (TWO, Recorded(searched=["first", "half"], opening_searches=2), []),
    (TWO, Recorded(searched=["second"], opening_searches=0), ["second"]),
])
def test_the_recorded_searches_of_both_turns_are_replayed(
    question: Question, recorded: Recorded | None, words: list[str]
) -> None:
    assert searched_words(question, recorded) == words


def test_measure_lists_missed_and_unsearched_apart() -> None:
    needed = [Marked(number=n, q="q", facts=FACTS) for n in (1, 2, 3)]
    results = {1: Recorded(searched=["q"]), 2: Recorded(searched=[])}
    row = measure(needed, [ONE] * 3, results, 8, lambda words, keep: [chunk("a-letter.pdf", "nothing")])
    assert (row["reached"], row["of"], row["missed"], row["not_searched"], row["not_in_results"]) == (0, 3, [1], [2], [3])


def results_file(folder: Path, question_file: str, searched: object) -> Path:
    path = folder / "truth.json"
    outcome = {"number": 1, "run": 1, "seen": {"searched": searched}}
    path.write_text(json.dumps({"setup": {"question_files": {question_file: "hash"}}, "outcomes": [outcome]}), encoding="utf-8")
    return path


def test_only_a_well_formed_story_result_is_replayed(tmp_path: Path) -> None:
    story = "eval/truth/story/golden-v2.json"
    assert load_results(results_file(tmp_path, story, ["q"]))[1].searched == ["q"]
    with pytest.raises(SystemExit, match="not a truth test"):
        load_results(results_file(tmp_path, "eval/truth/questions.json", ["q"]))
    with pytest.raises(ValidationError):
        load_results(results_file(tmp_path, story, "q"))


def test_main_reads_the_committed_story_set(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(story_search, "require_eval_database", lambda reader: None)
    monkeypatch.setattr(story_search, "terminal_user", lambda email, option: "user")
    monkeypatch.setattr(story_search, "require_env", lambda name: "model")
    monkeypatch.setattr(story_search, "as_the_agent", lambda model, user: lambda words, keep: [])
    story_search.main(["--email", "a@example.com", "--keep", "5"])
    assert json.loads(capsys.readouterr().out)["reached"] == 0


def test_a_named_body_part_narrows_the_search(monkeypatch: pytest.MonkeyPatch) -> None:
    hip = RetrievedChunk.model_construct(chunk_id=1, title="a.pdf", text="hip", section_title=None, body_part="hip", own_part=None)
    knee = hip.model_copy(update={"chunk_id": 2, "text": "knee", "body_part": "knee"})
    monkeypatch.setattr(story_search, "known_body_parts", lambda user: ["hip", "knee"])
    monkeypatch.setattr(ask_notes, "search_chunks",
                        lambda words, model, filters, keep, user: [hip] if filters else [hip, knee])
    search = as_the_agent("model", "user")
    assert search("How is my hip?", 5) == [hip]
    assert search("How am I?", 5) == [hip, knee]

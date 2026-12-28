import pytest

from app.agent import story_search
from app.agent.story_search import as_the_agent, measure, reaches, searched_words
from app.ask_notes import answer as ask_notes
from app.ask_notes.retrieve import RetrievedChunk


def chunk(title: str, text: str) -> RetrievedChunk:
    return RetrievedChunk.model_construct(title=title, text=text, section_title=None)


FACTS = [[{"source": "a-letter", "text": "60 degrees"}, {"source": "b-letter", "text": "sixty degrees"}]]


def test_the_words_must_be_in_their_own_document() -> None:
    assert reaches(FACTS, [chunk("a-letter.pdf", "Raise at 60  Degrees.")])
    assert not reaches(FACTS, [chunk("b-letter.pdf", "Raise at 60 degrees.")])
    assert not reaches([*FACTS, [{"source": "a-letter", "text": "knee"}]], [chunk("a-letter.pdf", "60 degrees")])


def test_a_follow_up_is_scored_on_its_last_search() -> None:
    results = [{"number": 1, "run": 1, "seen": {"searched": ["first", "second"]}}]
    assert searched_words({"q": "q", "then": "t"}, results, 1) == ["second"]
    assert searched_words({"q": "q"}, results, 1) == ["first", "second"]
    assert searched_words({"q": "q"}, [], 1) == ["q"]


def test_measure_lists_what_was_missed() -> None:
    needed = [{"number": 1, "facts": FACTS}]
    row = measure(needed, [{"q": "q"}], [], 8, lambda words, keep: [chunk("a-letter.pdf", "nothing")])
    assert (row["keep"], row["reached"], row["missed"]) == (8, 0, [1])


def test_a_named_body_part_narrows_the_search(monkeypatch: pytest.MonkeyPatch) -> None:
    hip = RetrievedChunk.model_construct(chunk_id=1, title="a.pdf", text="hip", section_title=None, body_part="hip", own_part=None)
    knee = hip.model_copy(update={"chunk_id": 2, "text": "knee", "body_part": "knee"})
    monkeypatch.setattr(story_search, "known_body_parts", lambda user: ["hip", "knee"])
    monkeypatch.setattr(ask_notes, "search_chunks",
                        lambda words, model, filters, keep, user: [hip] if filters else [hip, knee])
    search = as_the_agent("model", "user")
    assert search("How is my hip?", 5) == [hip]
    assert search("How am I?", 5) == [hip, knee]

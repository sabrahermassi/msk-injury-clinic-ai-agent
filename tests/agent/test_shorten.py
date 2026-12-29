"""A prompt that is too long: what is cut, and what never is."""

from typing import Any

import pytest

from app.agent.shorten import END_OF_DATA, shorten
from app.core import llm

RULES = {"role": "system", "content": "The rules."}
QUESTION = {"role": "user", "content": "How is my knee?"}
TAIL = f'{END_OF_DATA} The user\'s message was: "How is my knee?".]'


def rows(count: int) -> dict[str, Any]:
    body = "\n".join(["SQL: SELECT 1", f"{count} rows:", "a | b", *(f"{i} | {'x' * 50}" for i in range(count))])
    return {"role": "tool", "tool_name": "askDatabase", "content": body + TAIL}


def notes(count: int) -> dict[str, Any]:
    body = "\n".join([f"Found {count} notes, best first:", *(f"{i}. note {i}, {'y' * 50}" for i in range(1, count + 1))])
    return {"role": "tool", "tool_name": "searchNotes", "content": body + TAIL}


def fit(monkeypatch: pytest.MonkeyPatch, limit: int, messages: list[dict[str, Any]], older: int) -> list[dict[str, Any]]:
    monkeypatch.setattr(llm, "MAX_PROMPT_CHARS", limit)
    return shorten(messages, None, older)


def test_a_prompt_that_fits_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    messages = [RULES, QUESTION, rows(3)]
    assert fit(monkeypatch, 10_000, messages, 0) == messages


def test_database_rows_go_first(monkeypatch: pytest.MonkeyPatch) -> None:
    old = {"role": "user", "content": "An earlier question."}
    result = fit(monkeypatch, 800, [RULES, old, QUESTION, rows(20), notes(3)], 1)
    assert result[:3] == [RULES, old, QUESTION] and result[4] == notes(3)
    cut = result[3]["content"]
    assert "0 | x" in cut and "19 | x" not in cut and "more left out to fit)" in cut and cut.endswith(TAIL)
    assert llm.prompt_chars(result) <= 800


def test_then_the_oldest_chat_messages_and_the_lowest_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = {"role": "user", "content": "z" * 500}, {"role": "assistant", "content": "Kept."}
    result = fit(monkeypatch, 500, [RULES, first, second, QUESTION, notes(10)], 2)
    assert result[0] == RULES and QUESTION in result and first not in result and second not in result
    cut = result[-1]["content"]
    assert "1. note 1," in cut and "10. note 10," not in cut
    assert llm.prompt_chars(result) <= 500


def test_the_rules_and_the_question_are_never_cut_and_the_model_is_not_called(monkeypatch: pytest.MonkeyPatch) -> None:
    result = fit(monkeypatch, 10, [RULES, QUESTION], 0)
    assert result == [RULES, QUESTION]
    monkeypatch.setattr(llm, "Client", None)  # calling it would fail loudly
    for call in (lambda: llm.chat(result), lambda: llm.chat_with_tools(result, None), lambda: next(llm.chat_stream(result)),
                 lambda: llm.chat_with_tools_stream(result, None, print)):
        with pytest.raises(llm.PromptTooLongError, match="Ask a narrower question"):
            call()


def test_a_note_of_several_lines_is_dropped_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    found = notes(3)
    found["content"] = found["content"].replace("2. note 2, ", "2. note 2, Pain stopped.\nCorrection: it did not. ")
    result = fit(monkeypatch, llm.prompt_chars([RULES, QUESTION, found]) - 1, [RULES, QUESTION, found], 0)
    cut = result[-1]["content"]
    assert "3. note 3," not in cut and "Correction" in cut
    result = fit(monkeypatch, llm.prompt_chars(result) - 1, [RULES, QUESTION, found], 0)
    cut = result[-1]["content"]
    assert "1. note 1," in cut and "Pain stopped" not in cut and "Correction" not in cut and "(2 more left out" in cut

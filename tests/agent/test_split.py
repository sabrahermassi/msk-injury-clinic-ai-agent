"""Splitting two questions joined with "and". A fake model: no Ollama."""

import json

import pytest

from app.agent import split
from app.agent.split import halves, split_question

QUESTION = "What did the nerve study show, and what did the epidural later do?"


def model_says(monkeypatch: pytest.MonkeyPatch, first: str, second: str) -> None:
    monkeypatch.setattr(split, "chat", lambda messages, **options: json.dumps({"first": first, "second": second}))


def test_two_questions_become_two() -> None:
    assert halves(QUESTION) == ["What did the nerve study show", "what did the epidural later do?"]


@pytest.mark.parametrize("question", [
    "What did the scan of my back and hips show?",
    "My knee hurt on the stairs, and what a day it was",
    "Did it help and did it?",
    "What hurt, and what did I do, and what did the doctor say about it?",
])
def test_one_question_is_left_whole(question: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(split, "chat", lambda *args, **options: pytest.fail("no model call"))
    assert split_question(question) == []


def test_the_models_full_questions_are_used(monkeypatch: pytest.MonkeyPatch) -> None:
    parts = ["What did the nerve study show?", "What did the epidural later do following the nerve study?"]
    model_says(monkeypatch, *parts)
    assert split_question(QUESTION) == parts


@pytest.mark.parametrize("second", [
    "What did the injection do?",  # a word of the question is gone
    "What did the epidural later do in 2019?",  # a number of its own
    "What did the epidural later do? http://example.com",
])
def test_a_rewrite_that_changes_the_question_is_not_used(second: str, monkeypatch: pytest.MonkeyPatch) -> None:
    model_says(monkeypatch, "What did the nerve study show?", second)
    assert split_question(QUESTION) == []


def test_a_broken_reply_leaves_the_question_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(split, "chat", lambda *args, **options: "not json")
    assert split_question(QUESTION) == []


def test_later_may_be_named_as_after_the_first_thing(monkeypatch: pytest.MonkeyPatch) -> None:
    parts = ["What did the nerve study show?", "What did the epidural do after the nerve study?"]
    model_says(monkeypatch, *parts)
    assert split_question(QUESTION) == parts


def test_after_is_not_added_without_later(monkeypatch: pytest.MonkeyPatch) -> None:
    question = "What did the nerve study show, and what did the epidural do?"
    model_says(monkeypatch, "What did the nerve study show?", "What did the epidural do after the nerve study?")
    assert split_question(question) == []

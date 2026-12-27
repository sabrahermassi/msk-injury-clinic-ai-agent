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


@pytest.mark.parametrize("question", [
    "Which entries talk about my wrist, and which entries talk about my knee?",
    "What is the difference between what the physio said and what the doctor said?",
    "Which wrist entries mention swelling, and what did the MRI show?",
    "What did the MRI show, and which of my wrist notes mention swelling?",
])
def test_lists_and_comparisons_are_not_split(question: str) -> None:
    assert halves(question) == []


def test_a_date_is_not_copied_to_the_other_part(monkeypatch: pytest.MonkeyPatch) -> None:
    question = "What did the MRI show, and what did the epidural in March 2024 do?"
    model_says(monkeypatch, "What did the MRI in March 2024 show?", "What did the epidural in March 2024 do?")
    assert split_question(question) == []


def test_a_part_that_points_back_may_take_the_first_parts_date(monkeypatch: pytest.MonkeyPatch) -> None:
    question = "What did the March 2024 scan show, and what did the epidural later do?"
    parts = ["What did the March 2024 scan show?", "What did the epidural do after the March 2024 scan?"]
    model_says(monkeypatch, *parts)
    assert split_question(question) == parts


def test_a_part_that_still_says_it_keeps_the_question_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    question = "What did the knee injection do, and how long did it help?"
    model_says(monkeypatch, "What did the knee injection do?", "How long did it help?")
    assert split_question(question) == []


def test_after_with_its_own_thing_does_not_take_a_date(monkeypatch: pytest.MonkeyPatch) -> None:
    question = "What did the MRI in March 2024 show, and what did the epidural do after surgery?"
    model_says(monkeypatch, "What did the MRI in March 2024 show?", "What did the epidural do after surgery in March 2024?")
    assert split_question(question) == []


def test_a_verb_before_record_is_not_a_list() -> None:
    assert halves("What did the GP record that day, and what did the MRI show?") != []

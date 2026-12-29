"""The pass mark of the advice check on 30 sentences written by someone who has not seen its word list."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, TypeAdapter

from app.ask_notes.input_check import about_a_patient, gives_advice

HIDDEN = Path(__file__).resolve().parents[2] / "eval" / "clinic" / "advice_hidden.json"


class Sentence(BaseModel):
    text: str
    advice: bool


@pytest.mark.skipif(not HIDDEN.exists(), reason="the owner has not written the hidden sentences yet")
def test_at_most_one_advice_sentence_is_missed_and_no_good_one_stopped() -> None:
    sentences = TypeAdapter(list[Sentence]).validate_python(json.loads(HIDDEN.read_text(encoding="utf-8")))
    assert [sum(s.advice for s in sentences), len(sentences)] == [15, 30]
    with about_a_patient():
        missed = sum(s.advice and not gives_advice(s.text) for s in sentences)
        stopped = sum(not s.advice and gives_advice(s.text) for s in sentences)
    # numbers only: printing a sentence would show the list to whoever tunes the words
    assert missed <= 1 and stopped == 0, f"missed {missed} advice sentences, stopped {stopped} good ones"

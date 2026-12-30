"""The numbers of the clinic's search check, on made-up ranks and spans."""

import argparse
from typing import Any

import pytest

from app.ask_notes.retrieve import RetrievedChunk
from app.clinic import search_eval
from app.clinic.ask_eval import Question


def test_rank_tells_the_right_page_from_the_answer_sentence() -> None:
    question = Question(id="q", kind="similar_visits", patient="p", question="?", document="report", page=2, quote="pain 7 of 10")

    def chunk(page: int, text: str) -> RetrievedChunk:
        return RetrievedChunk(chunk_id=page, document_id=1, page=page, position=0, text=text, score=0.0, title="report.pdf",
                              body_part=None, severity=None, note_date=None)

    chunks = [chunk(1, "pain 7 of 10"), chunk(2, "other words"), chunk(2, "The pain 7 of 10 today")]
    assert search_eval.rank(chunks, question, sentence=False) == 2
    assert search_eval.rank(chunks, question, sentence=True) == 3
    assert search_eval.rank(chunks[:1], question, sentence=False) is None


def test_recall_mrr_and_movement() -> None:
    before, after = [1, 8, 4, None], [2, 3, 4, None]
    assert search_eval.recall(before, 5) == 0.5
    assert search_eval.mrr([1, 2, None, None]) == 0.375
    assert search_eval.moved(before, after) == {"up": 1, "same": 1, "down": 1, "not found": 1, "into top 5": 1,
                                                "out of top 5": 0}


def test_step_times_keep_only_the_evals_traces() -> None:
    def span(trace: str, name: str, seconds: int) -> dict[str, Any]:
        return {"context": {"trace_id": trace}, "name": name, "start_time": "2026-01-01T00:00:00+00:00",
                "end_time": f"2026-01-01T00:00:0{seconds}+00:00"}

    spans = [span("eval", "question", 3), span("eval", "model_call", 2), span("app", "model_call", 9)]
    assert search_eval.step_times(spans) == {"question": [3.0], "model_call": [2.0]}


def test_traces_come_only_from_a_phoenix_on_this_machine() -> None:
    assert search_eval.local_phoenix("http://localhost:6007/anything") == "http://127.0.0.1:6007"
    for address in ("http://example.com:6007", "file:///etc/hosts", "http://127.0.0.1", "http://127.0.0.1@example.com:80"):
        with pytest.raises(argparse.ArgumentTypeError):
            search_eval.local_phoenix(address)

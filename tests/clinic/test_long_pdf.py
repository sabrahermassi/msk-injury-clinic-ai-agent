"""The very long made-up record: each planted fact is in it once, and its questions quote those facts. No Chrome."""

import importlib.util
from pathlib import Path

from app.clinic import ask_eval

SCRIPT = Path(__file__).parents[2] / "eval" / "clinic" / "make_long_pdf.py"
spec = importlib.util.spec_from_file_location("clinic_long_pdf", SCRIPT)
assert spec is not None and spec.loader is not None
long_pdf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(long_pdf)
QUESTIONS = ask_eval.CLINIC / "long_pdf_golden.json"


def test_each_fact_is_in_the_record_once() -> None:
    record = long_pdf.record()
    assert [record.count(fact) for fact in long_pdf.FACTS.values()] == [1, 1, 1]


def test_the_questions_quote_the_facts_of_that_record() -> None:
    every = [q for q in ask_eval.load_questions(QUESTIONS) if q.patient == long_pdf.PATIENT]
    questions = [q for q in every if q.id.startswith("long-")]
    assert [q.quote for q in questions] == list(long_pdf.FACTS.values())
    assert all(q.document == long_pdf.NAME for q in questions)
    assert all(q.patient == long_pdf.PATIENT for q in every)
    assert all(q.page for q in every if q.document)  # without a page the run can't score the answer


def test_every_session_is_before_the_record_is_written() -> None:
    last = long_pdf.story.long_date(long_pdf.FIRST_DAY + long_pdf.dt.timedelta(days=(long_pdf.SESSIONS - 1) * 6 // 5))
    assert f"Session {last}" in long_pdf.record()
    assert (long_pdf.FIRST_DAY + long_pdf.dt.timedelta(days=(long_pdf.SESSIONS - 1) * 6 // 5)).isoformat() < long_pdf.NAME[:10]


def test_the_right_elbow_episode_is_in_the_record_without_left_elbow_words() -> None:
    record = long_pdf.record()
    texts = [" ".join(parts) for parts in long_pdf.EPISODE.values()]
    assert all(part in record for parts in long_pdf.EPISODE.values() for part in parts)
    assert not any("left" in text.lower() for text in texts)

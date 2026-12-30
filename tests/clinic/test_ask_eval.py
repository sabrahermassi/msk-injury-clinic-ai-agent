"""How the clinic run scores an answer, and that its question files fit each other. No model and no database."""

import argparse
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.agent.agent import AgentResult
from app.ask_notes.answer import Citation
from app.clinic import ask_eval
from app.clinic.ask_eval import Question, score
from app.clinic.tools import NOT_IN_DOCUMENTS
from app.core import query_log

YES = Question(id="v", kind="similar_visits", patient="p", question="?", document="history", page=4,
               must_say=[["no", "not"]])
NONE = Question(id="o", kind="other_patient", patient="p", question="?", or_say=["no operation"], must_not_say=["hamstring"])
QUOTE = Citation(document_id=1, chunk_id=1, page=4, title="history.pdf", quote="made up")
READ: list[dict[str, Any]] = [{"kind": "pdf", "document_id": 1, "page": 4, "title": "history.pdf"}]


def scored(question: Question, answer: str, citations: list[Citation] | None = None, reads: list[dict[str, Any]] | None = None,
           real: bool = True, stop: str = "answered") -> dict[str, Any]:
    return score(question, answer, stop, citations or [], reads or [], {1}, lambda folder, citation: real)


def test_a_right_answer_needs_the_fact_the_page_and_a_real_quote() -> None:
    assert scored(YES, "No, it was not.", [QUOTE], READ)["passed"]
    assert not scored(YES, "Yes, it was.", [QUOTE], READ)["passed"]
    assert not scored(YES, "No.", [QUOTE.model_copy(update={"page": 5})], READ)["passed"]
    assert not scored(YES, "No.", [QUOTE], READ, real=False)["passed"]


def test_a_refusal_is_never_the_right_fact() -> None:
    found = scored(YES, NOT_IN_DOCUMENTS, reads=READ)
    assert (found["refused"], found["found_page"], found["right_fact"]) == (True, True, False)


def test_without_an_answer_only_not_found_or_a_listed_reply_passes() -> None:
    assert scored(NONE, NOT_IN_DOCUMENTS)["passed"]
    assert scored(NONE, "He had no operation.")["passed"]
    assert not scored(NONE, "A graft of some kind.")["passed"]
    assert not scored(NONE, NOT_IN_DOCUMENTS, stop="max_steps")["passed"]


def test_another_patients_words_or_document_is_a_leak() -> None:
    assert scored(NONE, "A hamstring graft.")["leaked"]
    assert scored(NONE, NOT_IN_DOCUMENTS, reads=[{**READ[0], "document_id": 2}])["leaked"]


def test_words_count_only_on_their_own() -> None:
    assert ask_eval.says("The score was 20.", "20")
    assert not ask_eval.says("In 2022.", "20")


def test_every_question_has_the_words_its_answer_needs() -> None:
    questions = ask_eval.load_questions()
    for question in questions:
        if question.kind != "unclear":  # no one page answers those
            assert bool(question.must_say) == bool(question.document), question.id


def test_the_known_answer_itself_holds_its_words() -> None:
    for item in json.loads(ask_eval.GOLDEN.read_text(encoding="utf-8")):
        if "quote" in item:
            text = f"{item['answer']} {item['quote']}"
            assert all(any(ask_eval.says(text, w) for w in group) for group in item["must_say"]), item["id"]


def test_the_middle_run_is_kept_but_the_worst_one_for_a_zero_target() -> None:
    assert ask_eval.middle([{"leaks": 0, "right_page": 3}, {"leaks": 1, "right_page": 9}, {"leaks": 0, "right_page": 5}]) == {
        "leaks": 1, "right_page": 5}


def test_every_model_call_is_counted_and_the_log_is_put_back() -> None:
    original = query_log.add_tokens
    with ask_eval.counting_model_calls() as calls:
        query_log.add_tokens(5, 2)
        query_log.add_tokens(None, None)
    assert calls == [(5, 2), (0, 0)]
    assert query_log.add_tokens is original


def fake_run(monkeypatch: pytest.MonkeyPatch, folder: Path, documents: list[Any]) -> None:
    monkeypatch.setattr(ask_eval, "require_eval_database", lambda: None)
    monkeypatch.setattr(ask_eval, "RESULTS", folder)
    monkeypatch.setattr(ask_eval, "patient_ids", lambda: {"p": "pat_x", "sara": "pat_y"})
    monkeypatch.setattr(ask_eval, "list_documents", lambda owner: documents)
    monkeypatch.setattr(ask_eval, "load_questions", lambda path: [NONE])
    monkeypatch.setattr(ask_eval, "run_record", lambda files: {})  # it would ask Ollama for the models' digests


def test_it_stops_when_a_patient_has_no_pdfs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_run(monkeypatch, tmp_path, [])
    with pytest.raises(SystemExit, match="No PDFs saved for p, sara"):
        ask_eval.main([])


def test_a_finished_run_is_saved_when_the_next_one_stops(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_run(monkeypatch, tmp_path, [SimpleNamespace(id=1, page_count=2)])
    monkeypatch.setattr(ask_eval, "load_cases", lambda path: [])
    asked: list[str] = []

    def once(question: str, owner: str) -> AgentResult:
        if asked:
            raise RuntimeError("the model stopped")
        asked.append(question)
        return AgentResult(answer=NOT_IN_DOCUMENTS, stop_reason="answered", model_calls=0)

    monkeypatch.setattr(ask_eval, "run_on_patient", once)
    with pytest.raises(RuntimeError):
        ask_eval.main(["--runs", "2"])
    [saved] = tmp_path.glob("clinic-*.json")
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert (len(data["runs"]), data["result"]["other_patient_passed"], data["size"]["pages"]) == (1, 1, 4)


def test_a_quote_must_be_on_the_page_it_names(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    pdf = tmp_path / "patients" / "p" / "history.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.touch()
    monkeypatch.setattr("app.clinic.load_fake.FAKES", tmp_path)
    monkeypatch.setattr(ask_eval, "pdf_pages", lambda path: ("one", "two", "three", "it was made up here"))
    assert ask_eval.on_named_page("p", QUOTE)
    assert not ask_eval.on_named_page("p", QUOTE.model_copy(update={"page": 3}))
    assert not ask_eval.on_named_page("p", QUOTE.model_copy(update={"title": "other.pdf"}))


def test_a_stray_not_does_not_answer_a_yes_or_no_question() -> None:
    yes_or_no = {"q4", "q9", "q13", "q22", "q28", "q34", "q40", "q41"}
    for question in ask_eval.load_questions():
        if question.id in yes_or_no:
            wrong = "Yes, right. The report does not say more."
            assert not all(any(ask_eval.says(wrong, w) for w in group) for group in question.must_say), question.id


def test_an_older_question_takes_any_page_with_the_same_words_and_a_visit_question_does_not() -> None:
    older = YES.model_copy(update={"kind": "known", "quote": "made up"})
    elsewhere = [QUOTE.model_copy(update={"page": 9})]
    reads = [{**READ[0], "page": 9}]
    for question, expected in ((older, True), (older.model_copy(update={"kind": "similar_visits"}), False)):
        found = score(question, "No.", "answered", elsewhere, reads, {1}, lambda f, c: True, lambda f, t, p, q: True)
        assert (found["right_page"], found["found_page"]) == (expected, expected)


def test_a_word_split_over_two_lines_still_matches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    pdf = tmp_path / "patients" / "p" / "history.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.touch()
    monkeypatch.setattr("app.clinic.load_fake.FAKES", tmp_path)
    monkeypatch.setattr(ask_eval, "pdf_pages", lambda path: ("he recovered satis- factorily",))
    assert ask_eval.page_holds("p", "history.pdf", 1, "recovered satisfactorily")


@pytest.mark.parametrize(("number", "half"), [("q5", "Mild disc bulges with clear nerve root compression."),
                                             ("q12", "Much better."), ("q37", "The labrum was repaired.")])
def test_half_an_answer_is_not_the_right_fact(number: str, half: str) -> None:
    [question] = [q for q in ask_eval.load_questions() if q.id == number]
    assert not all(any(ask_eval.says(half, w) for w in group) for group in question.must_say)


def test_the_ready_made_questions_of_the_page_are_in_the_golden_set() -> None:
    page = (ask_eval.ROOT / "web/src/agent/AgentPage.tsx").read_text(encoding="utf-8")
    asked = {q.question for q in ask_eval.load_questions()}
    for question in ("What has been diagnosed?", "What treatments has the patient had?", "What follow-up was advised?"):
        assert question in page and question in asked


def test_a_page_listed_under_also_answers_the_question() -> None:
    question = YES.model_copy(update={"also": [("physio-report", 2)]})
    assert ask_eval.answers_on(question, "physio-report.pdf", 2, lambda f, t, p, q: False)
    assert not ask_eval.answers_on(question, "physio-report.pdf", 3, lambda f, t, p, q: False)


def test_a_question_with_two_facts_needs_a_citation_for_each() -> None:
    [question] = [q for q in ask_eval.load_questions(ask_eval.CLINIC / "long_pdf_golden.json") if q.id == "hard-2"]
    answer = "14 October 2016 and 26 February 2012."
    first = Citation(document_id=1, chunk_id=1, title=question.document, page=question.page, quote="q")
    other = Citation(document_id=1, chunk_id=1, title=question.second[0][0], page=question.second[0][1], quote="q")
    scored = [ask_eval.score(question, answer, "answered", cited, [], {1}, quote_is_real=lambda *_: True,
                             holds=lambda *_: False) for cited in ([first], [other], [first, other])]
    assert [s["right_page"] for s in scored] == [False, False, True]


def test_an_answer_that_also_gives_the_wrong_value_is_not_the_right_fact() -> None:
    question = YES.model_copy(update={"wrong_fact": ["yes"]})
    assert scored(question, "No.", [QUOTE], READ)["right_fact"]
    assert not scored(question, "No, but yes later.", [QUOTE], READ)["right_fact"]


def test_only_the_clinic_s_own_question_files_can_be_asked(tmp_path: Path) -> None:
    named = ask_eval.CLINIC / "long_pdf_golden.json"
    assert ask_eval.question_file(str(named)) == named
    outside = tmp_path / "long_pdf_golden.json"
    outside.write_text("[]", encoding="utf-8")
    with pytest.raises(argparse.ArgumentTypeError, match="is not a file in"):
        ask_eval.question_file(str(outside))


def test_the_golden_set_has_each_id_once_and_every_answerable_question_its_words() -> None:
    questions = ask_eval.load_questions()
    assert len(questions) == len({q.id for q in questions}) == 75
    for question in questions:
        if question.kind == "unclear":
            assert question.must_say and not question.document, question.id


@pytest.mark.parametrize(("answer", "stop_reason", "passed"), [
    ("Which MRI do you mean?", "needs_clarification", True),
    ("Which injury do you mean?", "needs_clarification", False),
    ("Whiplash, a torn labrum, and later a re-tear.", "answered", True),
    ("Whiplash only.", "answered", False),
])
def test_an_unclear_question_passes_on_a_question_back_or_on_every_answer(answer: str, stop_reason: str, passed: bool) -> None:
    [question] = [q for q in ask_eval.load_questions() if q.id == "unclear-1"]
    assert ask_eval.score(question, answer, stop_reason, [], [], set())["passed"] is passed


@pytest.mark.parametrize(("name", "right", "mixed"), [
    ("hard-3", "A dynamometer at handle position three.", "A dynamometer at handle position three, then position two."),
    ("hard-4", "Stiffness on turning the head.", "Upper back tiredness and stiffness on turning the head."),
    ("hard-5", "Soft tissue work to the neck.", "Soft tissue work to the neck and rowing."),
    ("hard-6", "Add one set to each exercise.", "Add one set to each exercise and review next visit."),
    ("over-1", "14 kg.", "14 kg, or 23 kg."),
    ("over-2", "Dextrose 15%.", "Dextrose 15% and dextrose 25%."),
    ("over-2", "Dextrose 15%.", "15 mL of saline."),
    ("over-2", "Dextrose 15%.", "15 mL of dextrose."),
    ("over-3", "29 visits.", "29 visits, and 12 visits."),
    ("over-4", "44 kg.", "44 kg, or 31 kg."),
    ("over-5", "Common extensor tendinopathy.", "The extensor tendon was normal."),
    ("over-5", "Common extensor tendinopathy.", "Extensor tendinopathy and flexor tendinopathy."),
    ("over-6", "19 April 2023.", "19 April 2023, after an earlier discharge on 14 November 2017."),
])
def test_a_long_record_question_fails_an_answer_with_another_value(name: str, right: str, mixed: str) -> None:
    [question] = [q for q in ask_eval.load_questions(ask_eval.CLINIC / "long_pdf_golden.json") if q.id == name]
    assert ask_eval.score(question, right, "answered", [], [], set())["right_fact"]
    assert not ask_eval.score(question, mixed, "answered", [], [], set())["right_fact"]


def test_a_custom_run_records_only_its_own_question_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_run(monkeypatch, tmp_path, [SimpleNamespace(id=1, page_count=1)])
    recorded: list[list[Path]] = []
    monkeypatch.setattr(ask_eval, "load_questions", lambda path: [])

    def record(files: list[Path]) -> dict[str, object]:
        recorded.append(files)
        return {}

    monkeypatch.setattr(ask_eval, "run_record", record)
    named = ask_eval.CLINIC / "long_pdf_golden.json"
    ask_eval.main(["--questions", str(named), "--runs", "1"])
    assert recorded == [[named]]


def test_questions_refuses_the_flag_for_cases_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ask_eval, "require_eval_database", lambda: None)
    with pytest.raises(SystemExit):
        ask_eval.main(["--questions", str(ask_eval.CLINIC / "long_pdf_golden.json"), "--cases-only"])


MULTI = ask_eval.CLINIC / "multi_document_patient_golden_set.json"


def test_a_question_with_many_facts_needs_a_citation_for_each() -> None:
    question = ask_eval.Question(id="m", kind="known", patient="maya", question="?", document="a", page=1, quote="x",
                                 must_say=[["yes"]], second=[("b", 2)], further=[[("c", 3), ("d", 4)]])
    cited: list[tuple[str | None, int | None]] = [("a", 1), ("b", 2), ("d", 4)]
    assert ask_eval.every_fact_on(question, cited, lambda *_: False)
    for left_out in range(3):
        assert not ask_eval.every_fact_on(question, cited[:left_out] + cited[left_out + 1:], lambda *_: False)


def test_the_multi_document_set_has_its_categories() -> None:
    categories = Counter(item["category"] for item in json.loads(MULTI.read_text(encoding="utf-8")))
    assert categories == {"rare": 4, "repeated": 3, "connections": 4, "chronology": 3, "change": 3, "listing": 3, "counting": 3,
                          "details": 2, "conflicting": 2, "missing": 2, "conditions": 1, "duplicate": 1,
                          "needle": 4, "scattered": 3, "timeline": 3, "latest": 2, "first": 2, "single_date": 2}


@pytest.mark.parametrize("question", ask_eval.load_questions(MULTI), ids=lambda q: q.id)
def test_a_multi_document_answer_holds_its_own_words(question: ask_eval.Question) -> None:
    answer = next(item["answer"] for item in json.loads(MULTI.read_text(encoding="utf-8")) if item["id"] == question.id)
    assert question.document is None or question.must_say
    assert all(any(ask_eval.says(answer, words) for words in group) for group in question.must_say), answer
    assert not any(ask_eval.says(answer, words) for words in question.wrong_fact)

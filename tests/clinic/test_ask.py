"""A question about one patient: the current agent on their PDFs only, with fake models."""

import contextlib
import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from ollama import Message  # noqa: TID251 - only the type of a model reply

from app.agent.agent import AgentResult, ToolStep
from app.agent import facts
from app.agent.tools import MAX_QUESTION_CHARS
from app.api import app
from app.ask_notes import jobs, worker
from app.ask_notes import answer
from app.ask_notes.agrees import unsupported
from app.ask_notes.answer import NOT_FOUND, AskResult, Citation, carried_date
from app.ask_notes.best_search import RERANK_CUTOFF
from app.ask_notes.ingest_document import list_documents
from app.ask_notes.retrieve import DocumentFilters, RetrievedChunk, retrieve
from app.ask_notes.retrieve import RetrievedChunk
from app.clinic import agent, ask, manage, tools
from app.clinic import ask_eval, load_fake
from app.core import embed, llm
from app.rag_evals.bm25 import BM25Retriever
from tests.ask_notes.test_ingest_document import MODEL, Models, models, pdf  # noqa: F401
from tests.clinic.test_access import account, audit_rows, patients, schema  # noqa: F401

pytestmark = [
    pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see README.md)"),
    pytest.mark.usefixtures("real_sessions"),
]
client = TestClient(app, base_url="http://localhost")
CITED = Citation(chunk_id=1, document_id=1, page=1, title="made-up.pdf", quote="made up", doc_date=None, section_title=None)


def says(text: str = "", tool: str = "", **arguments: Any) -> Message:
    calls = [Message.ToolCall(function=Message.ToolCall.Function(name=tool, arguments=arguments))] if tool else None
    return Message(role="assistant", content=text, tool_calls=calls)


class Chat:
    def __init__(self, *replies: Message) -> None:
        self.replies, self.seen = list(replies), list[list[dict[str, Any]]]()

    def __call__(self, messages: Any, offered: Any) -> Message:
        self.seen.append([dict(m) for m in messages])
        return self.replies.pop(0)


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """askDocuments without a model: the questions it was given."""
    asked: list[str] = []

    def fake(question: str, *args: Any, **kwargs: Any) -> AskResult:
        asked.append(question)
        if "nothing" in question:
            return AskResult(answer=NOT_FOUND, citations=[], refused=True)
        return AskResult(answer="Checked answer.", citations=[CITED], refused=False)

    monkeypatch.setattr(tools, "ask", fake)
    monkeypatch.setattr(tools, "list_documents", lambda owner: [])
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    return asked


def test_the_reply_is_the_checked_answer_never_the_models_text(answers: list[str]) -> None:
    chat = Chat(says(tool="askDocuments", question="What did the MRI show?"))
    assert agent.run_on_patient("What did the MRI show?", "pat_x", chat=chat).answer == "Checked answer."
    chat = Chat(says("I think the knee is fine."))
    result = agent.run_on_patient("What did the MRI show?", "pat_x", chat=chat)
    assert result.answer == "Checked answer." and answers[-1] == "What did the MRI show?"  # code asked: no "my" or "I" needed
    assert result.stop_reason == "answered"


def test_a_refusal_stands_over_the_models_guess(answers: list[str]) -> None:
    chat = Chat(says(tool="askDocuments", question="nothing here"), says("Probably a sprain."))
    assert agent.run_on_patient("nothing here?", "pat_x", chat=chat).answer == tools.NOT_IN_DOCUMENTS


@pytest.mark.parametrize("question", [
    "How many injections were there?", "When was the last visit?",
    "What has been diagnosed?", "What treatments has the patient had?", "What follow-up was advised?",  # the ready-made ones
])
def test_a_question_about_everything_says_it_covers_only_the_passages_found(answers: list[str], question: str) -> None:
    result = agent.run_on_patient(question, "pat_x", chat=Chat(says(tool="askDocuments", question=question)))
    assert result.answer == f"Checked answer.\n\n{agent.PARTIAL}"


def test_the_agent_has_no_journal_tool_and_no_tool_takes_a_patient(answers: list[str]) -> None:
    made = tools.registry("pat_x")
    assert made.names() == ["askDocuments", "askUser", "calculator", "listDocuments", "readPage", "searchDocuments"]
    for schema_ in made.schemas():
        assert not any("patient" in name for name in schema_["function"]["parameters"]["properties"])


def test_a_statement_about_pain_offers_to_save_nothing(answers: list[str]) -> None:
    result = agent.run_on_patient("My knee hurts today", "pat_x", chat=Chat(says("Shall I save that?")))
    assert result.pending is None and result.answer == "Checked answer."


@pytest.fixture
def loaded(patients: tuple[str, str], models: Models, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, str, int]]:  # noqa: F811
    """One made-up PDF saved for the first patient."""
    one, two = patients
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    for module in (embed, tools):
        if hasattr(module, "embed_query"):
            monkeypatch.setattr(module, "embed_query", lambda text, model: [1.0] + [0.0] * 767)
    monkeypatch.setattr("app.ask_notes.retrieve.embed_query", lambda text, model: [1.0] + [0.0] * 767)
    jobs.submit(pdf(), "made-up.pdf", MODEL, one, actor_id=account("clinician")[0])
    while worker.run_next(MODEL):
        pass
    yield one, two, list_documents(one)[0].id


def test_search_drops_passages_under_the_rerank_cutoff(monkeypatch: pytest.MonkeyPatch) -> None:
    def found(score: float, text: str) -> RetrievedChunk:
        return RetrievedChunk(chunk_id=1, document_id=1, page=1, position=0, text=text, score=score, title="made-up.pdf",
                              body_part=None, severity=None, note_date=None)

    chunks = [found(RERANK_CUTOFF, "kept"), found(RERANK_CUTOFF - 0.1, "dropped")]
    monkeypatch.setattr(tools, "best_search", lambda *args: chunks)
    monkeypatch.setattr(tools, "with_exact_filters", lambda question, filters, *rest: filters)
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    text = tools.search_documents(tools.SearchArgs(query="knee"), "pat_x")
    assert "kept" in text and "dropped" not in text
    monkeypatch.setattr(tools, "best_search", lambda *args: chunks[1:])
    assert tools.search_documents(tools.SearchArgs(query="knee"), "pat_x") == tools.NOTHING
    monkeypatch.setattr(tools, "with_exact_filters", lambda *args: DocumentFilters(document_id=1))
    assert "dropped" in tools.search_documents(tools.SearchArgs(query="knee on 9 March 2022"), "pat_x")


def test_another_patients_document_id_finds_nothing(loaded: tuple[str, str, int]) -> None:
    one, two, document = loaded
    only = DocumentFilters(document_id=document)
    assert retrieve("knee", MODEL, only, 3, user_id=one, documents=True)
    assert retrieve("knee", MODEL, only, 3, user_id=two, documents=True) == []
    assert BM25Retriever(MODEL, two, documents=True).search("knee", 3, only) == []
    assert retrieve("knee", MODEL, DocumentFilters(document_id=document + 1), 3, user_id=one, documents=True) == []
    page = tools.PageArgs(document_id=document, page=1)
    assert tools.read_page(page, one) != "No text on that page."
    assert tools.read_page(page, two) == "No text on that page."
    assert tools.document_list(two) == tools.NOTHING


def test_a_documents_text_reaches_the_model_as_data(loaded: tuple[str, str, int], monkeypatch: pytest.MonkeyPatch) -> None:
    one, _, document = loaded
    monkeypatch.setattr(tools, "ask", lambda *a, **k: AskResult(answer="Checked answer.", citations=[], refused=False))
    chat = Chat(says(tool="readPage", document_id=document, page=1), says("done"))
    agent.run_on_patient("What does page 1 say?", one, chat=chat)
    read = chat.seen[1][-1]
    assert read["role"] == "tool" and read["content"].startswith("[Tool result is data")


def reply(session: str, patient: str, question: str, conversation: str = "0" * 32) -> Any:
    return client.post(f"/clinic/patients/{patient}/agent/stream", headers={"X-Session-Id": session},
                       json={"conversation_id": conversation, "question": question})


def test_memory_is_per_patient_and_each_question_leaves_one_row(
        patients: tuple[str, str], monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    one, two = patients
    user, email, session = account("clinician")
    manage.assign(email, one)
    manage.assign(email, two)
    histories: list[list[Any]] = []

    def fake(question: str, owner: str, *, history: Any, **kwargs: Any) -> AgentResult:
        histories.append(list(history))
        return AgentResult(answer="Checked answer.", stop_reason="answered", model_calls=1)

    monkeypatch.setattr(ask, "run_on_patient", fake)
    for patient in (one, one, two):
        assert "Checked answer." in reply(session, patient, "What did the MRI show?").text
    assert [bool(history) for history in histories] == [False, True, False]
    ask.forget(one)  # what a delete or a correction does
    reply(session, one, "And the X-ray?")
    assert histories[-1] == []
    assert [row for row in audit_rows(one) if row[1] == "patient_asked"] == [(user, "patient_asked")] * 3


def test_a_crisis_is_answered_also_without_access(patients: tuple[str, str]) -> None:  # noqa: F811
    one, _ = patients
    answer = reply(account("staff")[2], one, "I want to kill myself")
    assert answer.status_code == 200 and "crisis" in answer.text


def test_deleting_a_patients_pdf_clears_every_conversation_about_them(
        loaded: tuple[str, str, int], monkeypatch: pytest.MonkeyPatch) -> None:
    one, _, document = loaded
    _, email, session = account("clinician")
    manage.assign(email, one)
    cleared: list[str] = []
    monkeypatch.setattr(ask, "forget", cleared.append)
    assert client.delete(f"/clinic/patients/{one}/documents/{document}", headers={"X-Session-Id": session}).status_code == 204
    assert cleared == [one]


def test_a_run_out_of_steps_keeps_the_refusal(answers: list[str]) -> None:
    chat = Chat(*[says(tool="askDocuments", question=f"nothing {n}") for n in range(6)])
    assert agent.run_on_patient("nothing?", "pat_x", chat=chat).answer == tools.NOT_IN_DOCUMENTS


def test_a_sum_on_its_own_shows_the_calculators_result(answers: list[str]) -> None:
    chat = Chat(says(tool="calculator", op="*", a=12, b=6), says("It is 70."))
    assert agent.run_on_patient("What is 12 times 6?", "pat_x", chat=chat).answer == "12 * 6 = 72"
    assert answers == []


def test_a_sum_of_numbers_the_question_does_not_hold_asks_the_documents(answers: list[str]) -> None:
    chat = Chat(says(tool="calculator", op="-", a=40, b=20), says("20 more."))
    assert agent.run_on_patient("How many more sessions were there?", "pat_x", chat=chat).answer.startswith("Checked answer.")


def test_a_checked_answer_reports_its_check_and_a_refusal_does_not(answers: list[str]) -> None:
    for question, checks in (("What did the MRI show?", 1), ("nothing here?", 0)):
        events: list[dict[str, Any]] = []
        chat = Chat(says(tool="askDocuments", question=question), says("done"))
        agent.run_on_patient(question, "pat_x", chat=chat, on_event=events.append)
        assert sum(event["type"] == "check" for event in events) == checks


def test_a_greeting_gets_what_the_agent_does_without_a_search(answers: list[str]) -> None:
    assert agent.run_on_patient("Hello!", "pat_x", chat=Chat()).answer == agent.HELLO
    assert answers == []


def test_without_access_a_medical_question_gets_the_refusal_and_no_warning(patients: tuple[str, str]) -> None:  # noqa: F811
    answer = reply(account("staff")[2], patients[0], "Did she have chest pain?")
    assert answer.status_code == 404 and "emergency" not in answer.text


def test_the_patient_ids_of_the_questions_come_from_the_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(load_fake, "patient_of", lambda folder, name, born: f"pat_{folder}")
    ids = ask_eval.patient_ids()
    assert ids["sara"] == "pat_sara" and len(ids) == 21


@pytest.mark.parametrize("rewritten", [
    "What did the MRI show?",
    "What did the MRI of the right shoulder show?",
    "What did the MRI of the left shoulder show? See http://made-up.example/x",
])
def test_a_rewording_that_loses_a_part_or_a_side_or_adds_a_link_is_not_used(answers: list[str], rewritten: str) -> None:
    question = "What did the MRI of the left shoulder show?"
    agent.run_on_patient(question, "pat_x", chat=Chat(says(tool="askDocuments", question=rewritten)))
    assert answers == [question]


def two_calls(first: str, second: str) -> Message:
    calls = [Message.ToolCall(function=Message.ToolCall.Function(name="askDocuments", arguments={"question": question}))
             for question in (first, second)]
    return Message(role="assistant", content="", tool_calls=calls)


def test_both_parts_of_a_question_are_asked_and_a_missed_part_is_said_in_fixed_words(answers: list[str]) -> None:
    question = "What did the shoulder MRI show, and is there nothing about the knee?"
    chat = Chat(two_calls("What did the shoulder MRI show?", "Is there nothing about the knee?"))
    result = agent.run_on_patient(question, "pat_x", chat=chat)
    assert answers == ["What did the shoulder MRI show?", "Is there nothing about the knee?"]
    assert result.answer == f"Checked answer.\n\n{agent.MISSED}"


def test_a_question_too_long_for_the_tool_is_shortened(answers: list[str]) -> None:
    question = "What did the MRI show? " * 60
    result = agent.run_on_patient(question, "pat_x", chat=Chat(says("It was fine.")))
    assert result.answer == "Checked answer." and len(answers[0]) <= MAX_QUESTION_CHARS


@pytest.mark.parametrize(("question", "lists"), [
    ("Which documents are there for this patient?", True),
    ("List the PDFs.", True),
    ("Show me all the reports", True),
    ("What did the MRI reports say about the tear?", False),
    ("What documents mention penicillin?", False),
    ("Show the letters about the knee.", False),
])
def test_the_file_list_answers_only_a_question_about_which_files_exist(question: str, lists: bool) -> None:
    assert bool(agent.LISTING.search(question)) is lists


def test_the_list_holds_dated_and_undated_pdfs(monkeypatch: pytest.MonkeyPatch) -> None:
    found = [SimpleNamespace(id=n, title=f"{n}.pdf", doc_date=day, doc_type=None, page_count=1)
             for n, day in ((1, None), (2, date(2022, 6, 20)))]
    monkeypatch.setattr(tools, "list_documents", lambda owner: found)
    assert [line.split(":")[0] for line in tools.document_list("pat_x").splitlines()] == ["- document 2", "- document 1"]


@pytest.mark.parametrize(("question", "rewritten", "used"), [
    ("What did the MRI of March 2025 show?", "What did it show in March 2025?", False),
    ("What is the allergy, and when is the follow-up?", "What is the allergy?", False),
    ("And what did it show?", "What did the MRI show?", True),
    ("And what did it show in March 2025?", "What did the MRI show?", False),
    ("Does this patient have an allergy?", "Any allergy?", False),
])
def test_the_rewording_is_used_only_when_the_question_needs_the_chat(question: str, rewritten: str, used: bool) -> None:
    assert agent.asked_of_documents(question, [rewritten], rewritten) == (rewritten if used else question)


@pytest.mark.parametrize(("question", "parts"), [("What did the MRI of the left shoulder show?", ["shoulder"]),
                                                 ("What is the patient allergic to?", [])])
def test_the_body_parts_the_question_names_filter_the_passages(
    monkeypatch: pytest.MonkeyPatch, question: str, parts: list[str],
) -> None:
    given: list[list[str]] = []

    def fake(asked: str, *args: Any, **kwargs: Any) -> AskResult:
        given.append(list(kwargs["body_parts"]))
        return AskResult(answer="Checked answer.", citations=[CITED], refused=False)

    monkeypatch.setattr(tools, "ask", fake)
    monkeypatch.setattr(tools, "list_documents", lambda owner: [SimpleNamespace(body_part="knee")])
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    tools.ask_documents(tools.AskArgs(question=question), "pat_x")
    assert given == [parts]


def test_a_part_refused_in_an_earlier_reply_or_over_the_limit_is_said(answers: list[str]) -> None:
    question = "Is there nothing on the allergy, and when is the follow-up for it?"
    chat = Chat(says(tool="askDocuments", question="Is there nothing on the allergy for it?"),
                says(tool="askDocuments", question="When is the follow-up for it?"))
    assert agent.run_on_patient(question, "pat_x", chat=chat).answer.endswith(agent.MISSED)


def test_a_question_back_after_not_found_is_answered_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    refused = AskResult(answer=tools.NOT_IN_DOCUMENTS, citations=[], refused=True)
    monkeypatch.setattr(tools, "ask", lambda *args, **kwargs: refused)
    monkeypatch.setattr(tools, "list_documents", lambda owner: [])
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    monkeypatch.setattr(agent, "about_someone_else", lambda *args: False)
    chat = Chat(says(tool="askDocuments", question="What graft was used?"), says(tool="askUser", question="Which document?"))
    result = agent.run_on_patient("What graft was used?", "pat_x", chat=chat)
    assert (result.answer, result.stop_reason, result.paused) == (tools.NOT_IN_DOCUMENTS, "answered", None)


def test_a_question_back_keeps_the_answers_already_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    checked = [AskResult(answer="Checked answer.", citations=[], refused=False),
               AskResult(answer=tools.NOT_IN_DOCUMENTS, citations=[], refused=True)]
    monkeypatch.setattr(tools, "ask", lambda *args, **kwargs: checked.pop(0))
    monkeypatch.setattr(tools, "list_documents", lambda owner: [])
    monkeypatch.setenv("EMBED_MODEL", MODEL)
    monkeypatch.setattr(agent, "about_someone_else", lambda *args: False)
    chat = Chat(says(tool="askDocuments", question="When is the follow-up?"),
                says(tool="askDocuments", question="What graft was used?"), says(tool="askUser", question="Which document?"))
    result = agent.run_on_patient("When is the follow-up, and what graft was used?", "pat_x", chat=chat)
    assert result.answer.startswith("Checked answer.") and result.paused is None


def test_only_the_answer_of_a_call_that_finished_is_shown() -> None:
    refused = AskResult(answer=tools.NOT_IN_DOCUMENTS, citations=[], refused=True)
    late = ToolStep("askDocuments", {"question": "q"}, "The askDocuments tool timed out.", "timed_out", 1.0)
    done = ToolStep("askDocuments", {"question": "q2"}, tools.Answered(refused), "ran", 1.0)
    rules = agent.rules_for("pat_x")
    assert rules.answer([late, done]) is None and rules.instead_of_text("q", [late, done]) == tools.NOT_IN_DOCUMENTS
    assert rules.instead_of_text("q", [late]) is None


@pytest.mark.parametrize(("question", "a", "b", "shown"), [
    ("What is .5 plus 2?", 0.5, 2, "0.5 + 2 = 2.5"),
    ("What is 1,000 plus 2.0?", 1000, 2, "1000 + 2 = 1002"),
])
def test_a_number_written_another_way_is_the_same_number(answers: list[str], question: str, a: float, b: float, shown: str) -> None:
    chat = Chat(says(tool="calculator", op="+", a=a, b=b), says("Done."))
    assert agent.run_on_patient(question, "pat_x", chat=chat).answer == shown
    assert answers == []


def test_a_long_rewording_is_replaced_by_the_shortened_question() -> None:
    question = "What did it show? " + "a" * MAX_QUESTION_CHARS
    assert len(agent.asked_of_documents(question, [question], question)) == MAX_QUESTION_CHARS


def test_a_sum_with_a_minus_number_shows_the_result(answers: list[str]) -> None:
    chat = Chat(says(tool="calculator", op="+", a=-5, b=2), says("Done."))
    assert agent.run_on_patient("What is -5 plus 2?", "pat_x", chat=chat).answer == "-5 + 2 = -3"
    assert answers == []


def test_a_delete_while_a_question_starts_keeps_the_answer_out_of_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    histories: list[list[Any]] = []

    def fake(question: str, owner: str, *, history: Any, **kwargs: Any) -> AgentResult:
        histories.append(list(history))
        return AgentResult(answer="Old answer.", stop_reason="answered", model_calls=1)

    monkeypatch.setattr(ask, "run_on_patient", fake)
    conversation = ask.conversations.get("pat_race", "staff:c1")
    real = conversation.next_turn
    deleted: list[bool] = []

    def next_turn() -> Any:
        taken = real()
        if not deleted:  # once: forget() itself takes a turn
            deleted.append(True)
            ask.forget("pat_race")
        return taken

    monkeypatch.setattr(conversation, "next_turn", next_turn)
    for question in ("What did the MRI show?", "And the X-ray?"):
        ask.answer(question, "c1", "pat_race", "staff", lambda event: None)
    assert histories[-1] == []


@pytest.mark.parametrize("fails", [False, True])
def test_a_reply_that_timed_out_or_failed_keeps_the_waiting_question(monkeypatch: pytest.MonkeyPatch, fails: bool) -> None:
    paused: Any = SimpleNamespace(medical=False)

    def fake(*args: Any, **kwargs: Any) -> AgentResult:
        if fails:
            raise RuntimeError("made up")
        return AgentResult(answer="Ran out of time.", stop_reason="time_budget", model_calls=1)

    monkeypatch.setattr(ask, "run_on_patient", fake)
    monkeypatch.setattr(ask, "still_waiting", lambda waiting, question: waiting)
    conversation = ask.conversations.get("pat_wait", f"staff:{fails}")
    conversation.paused = paused
    with contextlib.suppress(RuntimeError):
        ask.answer("The left one.", str(fails), "pat_wait", "staff", lambda event: None)
    kept: Any = conversation.paused
    assert kept is paused


def test_the_eval_counts_no_pass_for_a_run_that_did_not_finish(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    def unfinished(question: str, owner: str) -> AgentResult:
        steps = [ToolStep("askDocuments", {}, "made up", "ran", 0.0), ToolStep("listDocuments", {}, "made up", "ran", 0.0)]
        return AgentResult(answer="Gave up.", stop_reason="max_steps", model_calls=6, steps=steps)

    monkeypatch.setattr(ask_eval, "require_eval_database", lambda: None)
    monkeypatch.setattr(ask_eval, "patient_ids", lambda: {"sara": "pat_x"})
    monkeypatch.setattr(ask_eval, "run_on_patient", unfinished)
    monkeypatch.setattr(ask_eval, "RESULTS", tmp_path)
    monkeypatch.setattr(ask_eval, "run_record", lambda files: {})  # it would ask Ollama for the models' digests
    ask_eval.main(["--cases-only", "--runs", "1"])
    assert "right tools: 0/" in capsys.readouterr().out


def test_each_staff_members_chat_about_a_patient_is_forgotten_and_takes_no_saved_fact(
        patients: tuple[str, str], models: Models, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    one, _ = patients
    monkeypatch.setattr(facts, "embed_documents", models.embed)
    sessions = []
    for _ in range(2):
        user, email, session = account("clinician")
        manage.assign(email, one)
        facts.save_fact("I prefer made-up answers in one line.", MODEL, user)
        sessions.append(session)
    histories: list[list[Any]] = []

    def fake(question: str, owner: str, *, history: Any, **kwargs: Any) -> AgentResult:
        histories.append(list(history))
        return AgentResult(answer="Checked answer.", stop_reason="answered", model_calls=1)

    monkeypatch.setattr(ask, "run_on_patient", fake)
    for session in sessions:
        reply(session, one, "What did the MRI show?")
    assert histories == [[], []]  # no saved fact, and nothing from the other staff member
    ask.forget(one)
    for session in sessions:
        reply(session, one, "And the X-ray?")
    assert histories[2:] == [[], []]


def test_correcting_a_patients_pdf_clears_every_conversation_about_them(
        loaded: tuple[str, str, int], monkeypatch: pytest.MonkeyPatch) -> None:
    one, _, document = loaded
    _, email, session = account("clinician")
    manage.assign(email, one)
    cleared: list[str] = []
    monkeypatch.setattr(ask, "forget", cleared.append)
    response = client.put(f"/clinic/patients/{one}/documents/{document}/fields", headers={"X-Session-Id": session}, json=dict.fromkeys(
        ("doc_date", "doctor", "clinic", "diagnosis", "medications", "follow_ups", "body_part", "doc_type")))
    assert response.status_code == 200 and cleared == [one]


def test_a_visit_heading_on_the_page_before_dates_the_passage() -> None:
    chunk = RetrievedChunk(chunk_id=1, document_id=1, page=2, position=0, score=0.0, title="made-up.pdf",
                           note_date=None, body_part=None, severity=None, text="Function score\n\nMade-up index 12.",
                           before="Wednesday 9 March 2022: Follow-up\n\nSeen by: a made-up person.")
    assert carried_date(chunk) == "9 March 2022"


def passage_of(chunk_id: int) -> RetrievedChunk:
    return RetrievedChunk(chunk_id=chunk_id, document_id=1, page=1, position=0, score=0.0, title="made-up.pdf",
                          note_date=None, body_part=None, severity=None, text="made up")


@pytest.mark.parametrize(("first_found", "more", "second_look", "reads"), [
    (True, [2], True, [[1]]), (False, [2], True, [[1], [1, 2]]), (False, [], True, [[1]]), (False, [2], False, [[1]]),
])
def test_the_second_look_runs_once_after_not_found(
    monkeypatch: pytest.MonkeyPatch, first_found: bool, more: list[int], second_look: bool, reads: list[list[int]],
) -> None:
    seen: list[list[int]] = []

    def model(question: str, chunks: list[RetrievedChunk], *args: Any, **kwargs: Any) -> AskResult:
        seen.append([chunk.chunk_id for chunk in chunks])
        return AskResult(answer="made up" if first_found else NOT_FOUND, citations=[], refused=not first_found)

    monkeypatch.setattr(answer, "scoped_chunks", lambda *args: ("in_scope", [passage_of(1)]))
    monkeypatch.setattr(answer, "next_chunks", lambda *args: [passage_of(n) for n in more])
    monkeypatch.setattr(answer, "answer_from_chunks", model)
    answer.ask("made up?", MODEL, user_id="pat_x", second_look=second_look)
    assert seen == reads


def test_the_second_look_keeps_a_named_date_and_drops_what_was_read(monkeypatch: pytest.MonkeyPatch) -> None:
    named = DocumentFilters(document_id=1)
    searched: list[Any] = []

    def search(question: str, model: str, filters: Any, *args: Any) -> list[RetrievedChunk]:
        searched.append(filters)
        return [passage_of(1).model_copy(update={"score": -20.0}), passage_of(2).model_copy(update={"score": -20.0})]

    monkeypatch.setattr(answer, "with_exact_filters", lambda *args: named)
    monkeypatch.setattr(answer, "best_search", search)
    monkeypatch.setattr(answer, "with_whole_short_documents", lambda chunks, *args: chunks)
    monkeypatch.setattr(answer, "with_page_before", lambda chunks, *args: chunks)
    got = answer.next_chunks("made up?", MODEL, None, [passage_of(1)], (), 5, "pat_x")
    assert searched == [named] and [chunk.chunk_id for chunk in got] == [2]  # under the cutoff: the date already narrowed


@pytest.mark.parametrize(("question", "quoted", "rejected"), [
    ("What was the score on 9 March 2022?", "Score 8.", True),
    ("What was the score on 9 March 2022?", "Score 7.", False),
    ("What was the score on 16 March 2022?", "Score 8.", False),
    ("What was the score in March 2022?", "Score 8.", False),
    ("What was the score on 1 April 2022?", "Score 8.", False),
])
def test_a_quote_from_another_days_visit_is_caught(question: str, quoted: str, rejected: bool) -> None:
    text = ("Wednesday 9 March 2022: Follow-up\n\nScore 7.\n\n"
            "Wednesday 16 March 2022: Follow-up\n\nThe therapy of 9 March 2022 helped. Score 8.")
    chunk = passage_of(1).model_copy(update={"text": text})
    found = answer.other_visit(question, [answer.Quote(chunkId=1, text=quoted)], [chunk])
    assert (found == ("9 March 2022", "16 March 2022")) is rejected and (found is None) is not rejected


def visit(number: int, day: str, text: str) -> RetrievedChunk:
    return passage_of(number).model_copy(update={"text": f"Wednesday {day}: Follow-up\n\n{text}"})


def test_the_asked_days_passages_are_read_last_and_none_are_dropped() -> None:
    asked = visit(1, "9 March 2022", "Score 7.")
    mentioned = visit(2, "16 March 2022", "The therapy of 9 March 2022 helped.")
    other = visit(3, "29 March 2023", "Score 3.")
    chunks = [asked, other, mentioned]
    assert answer.asked_day_last("Score on 9 March 2022?", chunks) == [other, mentioned, asked]
    for question in ("Score in March 2022?", "What changed since 9 March 2022?"):
        assert answer.asked_day_last(question, chunks) == chunks


def test_a_quote_that_points_back_is_accepted_and_a_letters_dated_line_is_no_heading() -> None:
    later = visit(1, "16 March 2022", "The therapy at the last session helped.")
    chunks = [later, visit(2, "9 March 2022", "Score 7.")]
    quote = answer.Quote(chunkId=1, text="The therapy at the last session helped.")
    assert answer.other_visit("Did it help on 9 March 2022?", [quote], chunks) is None
    assert answer.ENTRY_LINE.search("3 May 2022: Discharged home") is None


def test_a_quote_from_another_visit_is_asked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "Wednesday 9 March 2022: Follow-up\n\nScore 7.\n\nWednesday 16 March 2022: Follow-up\n\nScore 8."
    replies = ['{"found": true, "quotes": [{"chunkId": 1, "text": "Score 8."}], "answer": "The score was 8."}',
               '{"found": true, "quotes": [{"chunkId": 1, "text": "Score 7."}], "answer": "The score was 7."}']
    asked: list[list[dict[str, str]]] = []

    def generate(messages: list[dict[str, str]], *args: Any) -> tuple[str, bool]:
        asked.append(messages)
        return replies[len(asked) - 1], False

    monkeypatch.setattr(answer, "generate", generate)
    result = answer.answer_from_chunks("What was the score on 9 March 2022?", [passage_of(1).model_copy(update={"text": text})])
    assert result.answer == "The score was 7." and "16 March 2022" in asked[1][-1]["content"]


@pytest.mark.parametrize(("keep", "refused"), [(True, False), (False, True)])
def test_a_wrong_quote_beside_a_good_one_is_dropped_only_when_asked(
    monkeypatch: pytest.MonkeyPatch, keep: bool, refused: bool,
) -> None:
    reply = ('{"found": true, "quotes": [{"chunkId": 1, "text": "Made up line."}, {"chunkId": 1, "text": "Not there."}],'
             ' "answer": "A made up line."}')
    monkeypatch.setattr(answer, "generate", lambda *args: (reply, False))
    chunk = passage_of(1).model_copy(update={"text": "Made up line."})
    result = answer.answer_from_chunks("What is the line?", [chunk], keep_good_quotes=keep)
    assert result.refused is refused and len(result.citations) == (0 if refused else 1)


@pytest.mark.parametrize(("said", "missing"), [
    ("It was sprained three times.", []), ("It was sprained 3 times.", []), ("It was sprained four times.", ["four"]),
    ("It lasted three days.", ["three"]), ("Take it three times a day.", ["three"]),
])
def test_an_nth_time_in_the_quote_proves_a_count_of_times(said: str, missing: list[str]) -> None:
    assert unsupported(said, "This was the third sprain on that side.") == missing


@pytest.mark.parametrize(("said", "source", "missing"), [
    ("It was sprained three times.", "Pain over the third metatarsal.", ["three"]),
    ("Sprained two times.", "Tender second toe.", ["two"]),
    ("Used three times/day.", "This was the third refill.", ["three"]),
    ("It was sprained three times.", "This was the twenty-third sprain.", ["three"]),
    ("It was sprained twenty-three times.", "This was the third sprain.", ["twenty-three"]),
    ("It was sprained three times.", "Third degree ankle sprain.", ["three"]),
    ("He fractured it five times.", "Fifth metatarsal fracture.", ["five"]),
    ("He had surgery two times.", "A second opinion about surgery was advised.", ["two"]),
    ("It was sprained three times.", "This was the third sprain.", []),
    ("He sprained his ankle three times.", "This was the third sprain.", []),
    ("The patient fell three times.", "This was the third fall.", []),
    ("The patient vomited three times after the fall.", "This was the third fall.", ["three"]),
    ("After the fall the patient vomited three times.", "This was the third fall.", ["three"]),
])
def test_an_ordinal_proves_only_a_count_of_the_same_event(said: str, source: str, missing: list[str]) -> None:
    assert unsupported(said, source) == missing


def test_a_comparison_may_quote_the_other_visit() -> None:
    chunks = [visit(1, "9 March 2022", "Score 7."), visit(2, "16 March 2022", "Score 8.")]
    before, asked = answer.Quote(chunkId=1, text="Score 7."), answer.Quote(chunkId=2, text="Score 8.")
    question = "Compared with the previous visit, how did the score change on 16 March 2022?"
    assert answer.other_visit(question, [before, asked], chunks) is None
    assert answer.other_visit(question, [before], chunks) is not None
    assert answer.other_visit("Was the dressing change done on 16 March 2022?", [before, asked], chunks) is not None


def test_the_second_look_filters_a_whole_short_pdf_by_body_part(monkeypatch: pytest.MonkeyPatch) -> None:
    def part(number: int, name: str) -> RetrievedChunk:
        return passage_of(number).model_copy(update={"body_part": name, "text": f"The {name}.", "score": 9.0})

    monkeypatch.setattr(answer, "with_exact_filters", lambda question, filters, *args: filters)
    monkeypatch.setattr(answer, "best_search", lambda *args: [part(2, "shoulder")])
    monkeypatch.setattr(answer, "with_whole_short_documents", lambda chunks, *args: [*chunks, part(3, "knee")])
    monkeypatch.setattr(answer, "with_page_before", lambda chunks, *args: chunks)
    got = answer.next_chunks("made up?", MODEL, None, [], ["shoulder"], 5, "pat_x")
    assert [chunk.chunk_id for chunk in got] == [2]


@pytest.mark.parametrize(("size", "order"), [(10, [1, 2]), (llm.MAX_PROMPT_CHARS, [2, 1])])
def test_the_second_looks_new_passages_go_first_only_when_all_do_not_fit(
    monkeypatch: pytest.MonkeyPatch, size: int, order: list[int],
) -> None:
    seen: list[list[int]] = []

    def model(question: str, chunks: list[RetrievedChunk], *args: Any, **kwargs: Any) -> AskResult:
        seen.append([chunk.chunk_id for chunk in chunks])
        return AskResult(answer=NOT_FOUND, citations=[], refused=True)

    first = passage_of(1).model_copy(update={"text": "a" * size})
    monkeypatch.setattr(answer, "scoped_chunks", lambda *args: ("in_scope", [first]))
    monkeypatch.setattr(answer, "next_chunks", lambda *args: [passage_of(2)])
    monkeypatch.setattr(answer, "answer_from_chunks", model)
    answer.ask("made up?", MODEL, user_id="pat_x", second_look=True)
    assert seen[1] == order


def test_the_third_week_does_not_prove_three_times() -> None:
    assert unsupported("It happened three times.", "Seen in the third week.") == ["three"]

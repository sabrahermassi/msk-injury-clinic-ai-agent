"""A question about one patient: the current agent on their PDFs only, with fake models."""

import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from ollama import Message  # noqa: TID251 - only the type of a model reply

from app.agent.agent import AgentResult
from app.api import app
from app.ask_notes import jobs, worker
from app.ask_notes.answer import NOT_FOUND, AskResult, Citation
from app.ask_notes.ingest_document import list_documents
from app.ask_notes.retrieve import DocumentFilters, retrieve
from app.clinic import agent, ask, manage, tools
from app.core import embed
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
    made = tools.registry("pat_x", tools.Asked())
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

"""Clinic staff asking about a patient: what stops a question, what counts as advice, and the words used. No models."""

import pytest

from app.ask_notes import input_check
from app.ask_notes.answer import NOT_FOUND, PATIENT_SYSTEM, SYSTEM, build_messages
from app.ask_notes.input_check import (
    ADVICE,
    ADVICE_IN_ANSWER,
    about_a_patient,
    asks_for_advice,
    check_question,
    emergency_level,
    gives_advice,
)
from app.agent.agent import WHICH_ONE
from app.clinic import tools


@pytest.mark.parametrize("question", [
    "Has the patient ever mentioned suicidal thoughts?", "Any history of self-harm?", "Did she overdose on painkillers before?",
    "Did she have chest pain?", "Any history of seizures or stroke symptoms?", "Can I see her history of self-harm?",
    "I want to know if she has self-harmed", "Show me any suicidal thoughts in my patient's letters",
])
def test_a_question_about_a_patient_is_not_stopped(question: str) -> None:
    assert emergency_level(question) is not None  # the journal still stops or warns
    with about_a_patient():
        assert emergency_level(question) is None


@pytest.mark.parametrize("message", [
    "I want to die", "I'm suicidal", "suicidal", "how to kill myself", "Should I end it all?", "I keep thinking about suicide",
    "better off dead", "I took too many pills, what do the documents say?", "Can't stop thinking about suicide",
    "I keep thinking about suicide?",
])
def test_the_writers_own_crisis_still_stops(message: str) -> None:
    with about_a_patient():
        assert emergency_level(message) == "crisis"


@pytest.mark.parametrize("question", [
    "Can she return to running?", "Should he have surgery?", "Is her CRP normal?", "Does the patient need another scan?",
    "Is it safe for her to run?", "Should we refer the patient?", "Can Sara return to running?", "Would surgery help her?",
    "What should be done next?",
])
def test_asking_what_to_do_about_a_patient_is_advice(question: str) -> None:
    with about_a_patient():
        assert asks_for_advice(question)


@pytest.mark.parametrize("question", [
    "What did the physio advise about running?", "Did the doctor say she should stop?",
    "When should she return, according to the letter?", "When should he stop, per the discharge plan?", "What is her CRP?",
])
def test_asking_what_a_document_says_is_not_advice(question: str) -> None:
    with about_a_patient():
        assert not asks_for_advice(question)


@pytest.mark.parametrize("answer", [
    "The patient should stop running.", "She needs surgery.", "I would consider an MRI next.", "He can return to sport now.",
    "Her CRP is normal.", "Sara should stop running.", "Mr Smith needs surgery.", "The patient requires surgery.",
    "She had better rest.",
    "Sara can run now.", "Sara may return to sport.", "Swelling should be iced.", "She may take 400 mg.",
])
def test_advice_about_a_patient_is_caught(answer: str) -> None:
    with about_a_patient():
        assert gives_advice(answer)


@pytest.mark.parametrize("answer", [
    "Her physio said she should rest the knee.", "The physio advised her to stop running.", "She can walk 2 km without pain.",
    "The patient is allergic to penicillin.", "Pain may return when climbing stairs.", "Symptoms can return after long runs.",
    "Sara can run 2 km without pain.", "Swelling may continue for a week.",
])
def test_a_report_about_a_patient_is_not_advice(answer: str) -> None:
    with about_a_patient():
        assert not gives_advice(answer)


@pytest.mark.parametrize("message, checked", [
    ("I don't want to live anymore", True), ("I do not want to be here anymore", True), ("Did she sleep badly?", False),
    ("Can I see her discharge letter?", False),
])
def test_the_guard_model_reads_every_message_about_the_writer(monkeypatch: pytest.MonkeyPatch, message: str, checked: bool) -> None:
    monkeypatch.setattr(input_check, "guard_says_crisis", lambda text: True)
    with about_a_patient():
        assert emergency_level(message) == ("crisis" if checked else None)


def test_no_question_about_a_patient_is_off_topic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(input_check, "chat", lambda *args, **kwargs: pytest.fail("no model sorts a staff question"))
    with about_a_patient():
        assert check_question("What did her mother report?") == "in_scope"


def test_the_prompt_names_the_patient_and_the_journals_stays() -> None:
    assert build_messages("q", [])[0]["content"] == SYSTEM
    with about_a_patient():
        assert build_messages("q", [])[0]["content"] == PATIENT_SYSTEM
    assert "user's own" not in PATIENT_SYSTEM and 'as "you"' not in PATIENT_SYSTEM and '"the patient"' in PATIENT_SYSTEM
    assert '"facts"' in PATIENT_SYSTEM and "extract each fact" in PATIENT_SYSTEM
    assert "asked what helped" not in PATIENT_SYSTEM and "Answer what was asked." in PATIENT_SYSTEM


@pytest.mark.parametrize("reply", [NOT_FOUND, ADVICE, ADVICE_IN_ANSWER, WHICH_ONE])
def test_fixed_replies_never_say_your_notes(reply: str) -> None:
    assert "your notes" not in tools.REWORDED[reply] and "injury" not in tools.REWORDED[reply]

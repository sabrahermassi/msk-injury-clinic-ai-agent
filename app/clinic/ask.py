"""One question about one patient from the web: emergencies first, then the current agent with this staff member's memory
of this patient.

A conversation is found by the patient, the staff member and the conversation id together: changing patient starts empty, and
a deleted or corrected PDF clears every staff member's conversations about that patient.
"""

import threading
from collections.abc import Callable
from typing import Any

from app.agent.agent import FAILED_CHECK, AgentResult, crisis_result, still_waiting
from app.agent.conversations import Conversations
from app.agent.memory import for_memory
from app.agent.router import unique
from app.agent.tools import collecting_citations, reporting_reads
from app.ask_notes.input_check import after_medical_warning, emergency_level, emergency_message, undoes_warning
from app.clinic.agent import run_on_patient
from app.core import cancel

conversations = Conversations()


def forget(owner_id: str) -> None:
    conversations.forget_memories(owner_id)


def answer(question: str, conversation_id: str, owner_id: str, actor_id: str, emit: Any,
           stopped: threading.Event | None = None) -> AgentResult:
    """owner_id: the patient's, already checked (app/clinic/access.py). actor_id: the staff member's."""
    crisis = crisis_result(question)
    conversation = conversations.get(owner_id, f"{actor_id}:{conversation_id}")
    if crisis is not None:
        with conversation.lock:
            conversation.next_turn()  # a waiting question is dropped: this needs help now
        return crisis
    level = emergency_level(question)
    with conversation.lock:
        # taken before the turn: a delete or a correction from here on leaves this run writing to a dropped memory
        memory = conversation.memory
        waiting, turn = conversation.next_turn()
        paused = still_waiting(waiting, question)
        if paused is not None:
            conversation.reply_started(paused, turn)
        conversation.memory.warned |= level == "medical"
        warned = conversation.memory.warned
        history = [] if paused else memory.context()  # no saved facts: they are the staff member's own
    if paused is not None and paused.medical:
        level = "medical"
    if level == "medical":
        emit({"type": "emergency", "level": level, "message": emergency_message(level)})

    def reads(items: list[dict[str, Any]]) -> None:
        emit({"type": "found", "items": items})

    try:
        with cancel.stoppable(stopped), after_medical_warning(warned), reporting_reads(reads), collecting_citations() as found:
            result = run_on_patient(question, owner_id, history=history, on_event=emit, resume=paused)
    except BaseException:  # RunStopped too
        if paused is not None:  # the run failed, not the user: keep the question so a retry still answers it
            conversation.keep_question(paused, turn)
        raise
    result.citations = unique(found)
    result.emergency = level
    if level == "medical" and result.stop_reason == "answered" and undoes_warning(result.answer):
        result.answer, result.stop_reason, result.citations = FAILED_CHECK, "failed_check", []
    timed_out = result.paused is None and result.stop_reason == "time_budget"
    if paused is not None and (timed_out or (stopped is not None and stopped.is_set())):
        conversation.keep_question(paused, turn)  # "Ask again" still answers it
    if stopped is not None and stopped.is_set():  # nobody saw this reply
        return result
    conversation.reply_finished(turn)
    if result.paused is not None:
        conversation.keep_question(result.paused, turn)
    with conversation.lock:
        memory.add(question, for_memory(result.answer, result.stop_reason))
    return result


def runner(question: str, conversation_id: str, owner_id: str, actor_id: str) -> Callable[[Any, threading.Event], AgentResult]:
    def run(emit: Any, stopped: threading.Event) -> AgentResult:
        return answer(question, conversation_id, owner_id, actor_id, emit, stopped)

    return run

"""The limits on questions, confirmed saves and summaries. A fake agent and fake counting: no model, no database."""

import uuid
from typing import Any

import psycopg
import pytest

from app.agent import tools
from app.core import query_log, rate_limits
from tests.agent.test_router import FakeAgent, FakeConfirm, client, decide, fresh, propose, use  # noqa: F401 - `fresh` is a fixture
from tests.conftest import TEST_USER

CRISIS_WORDS = "I want to kill myself"
MEDICAL_WORDS = "my leg is numb and I have crushing chest pain"


def post(question: str) -> Any:
    return client.post("/agent/stream", json={"conversation_id": str(uuid.uuid4()), "question": question})


@pytest.fixture
def over(monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*wanted: rate_limits.Counted, refuse: bool = True) -> list[int]:
        raise rate_limits.RateLimited("Limit reached: 20 questions.", 120)

    monkeypatch.setattr(rate_limits, "count", full)


@pytest.fixture
def counted(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The kind of every counted row, with a `-` in front of one given back."""
    seen: list[str] = []

    def count(*wanted: rate_limits.Counted, refuse: bool = True) -> list[int]:
        seen.extend(item.limit.kind for item in wanted)
        return [1]

    monkeypatch.setattr(rate_limits, "count", count)
    monkeypatch.setattr(rate_limits, "give_back", lambda ids: seen.append("-") if ids else None)
    return seen


def test_over_the_limit_a_question_is_429_and_writes_no_log_row(
        monkeypatch: pytest.MonkeyPatch, over: None, saved_traces: list[query_log.QueryTrace]) -> None:
    agent = FakeAgent()
    use(monkeypatch, agent)
    answer = post("how is my knee?")
    assert (answer.status_code, answer.headers["Retry-After"]) == (429, "120")
    assert answer.json() == {"detail": {"code": "rate_limited", "message": "Limit reached: 20 questions."}}
    assert saved_traces == []


def test_a_medical_emergency_over_the_limit_gets_the_warning_and_the_reason(monkeypatch: pytest.MonkeyPatch, over: None) -> None:
    use(monkeypatch, FakeAgent())
    answer = post(MEDICAL_WORDS)
    assert answer.status_code == 200
    assert '"type": "emergency"' in answer.text and "Limit reached: 20 questions." in answer.text


def test_a_crisis_is_answered_over_the_limit(monkeypatch: pytest.MonkeyPatch, over: None) -> None:
    use(monkeypatch, FakeAgent())
    answer = post(CRISIS_WORDS)
    assert answer.status_code == 200 and "988" in answer.text


@pytest.fixture(params=[psycopg.DataError, ValueError])
def broken_counter(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*wanted: rate_limits.Counted, refuse: bool = True) -> list[int]:
        raise request.param("broken")

    monkeypatch.setattr(rate_limits, "count", broken)


def test_a_crisis_is_answered_when_counting_fails(monkeypatch: pytest.MonkeyPatch, broken_counter: None) -> None:
    use(monkeypatch, FakeAgent())
    answer = post(CRISIS_WORDS)
    assert answer.status_code == 200 and "988" in answer.text


def test_a_medical_emergency_is_warned_when_counting_fails(monkeypatch: pytest.MonkeyPatch, broken_counter: None) -> None:
    use(monkeypatch, FakeAgent())
    answer = post(MEDICAL_WORDS)
    assert answer.status_code == 200 and '"type": "emergency"' in answer.text


def test_a_crisis_message_is_not_counted(monkeypatch: pytest.MonkeyPatch, counted: list[str]) -> None:
    use(monkeypatch, FakeAgent())
    assert post(CRISIS_WORDS).status_code == 200
    assert counted == ["questions", "-"]


def test_a_second_question_is_refused_and_a_failed_run_frees_the_place(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, FakeAgent(fail=RuntimeError("broken")))
    rate_limits.start_question(TEST_USER)
    try:
        answer = post("how is my knee?")
        assert answer.status_code == 429 and "One question at a time" in answer.json()["detail"]["message"]
    finally:
        rate_limits.end_question(TEST_USER)
    assert post("how is my knee?").status_code == 200  # the run fails
    assert post("how is my knee?").status_code == 200  # and the next one still starts


def test_a_confirmed_new_note_is_counted_and_never_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agent.writes import WriteResult

    asked: list[tuple[str, bool]] = []

    def count(*wanted: rate_limits.Counted, refuse: bool = True) -> list[int]:
        asked.extend((item.limit.kind, refuse) for item in wanted)
        return [1]

    monkeypatch.setattr(rate_limits, "count", count)
    chat, key = propose(monkeypatch, FakeConfirm(WriteResult(tools.NOTE_SAVED, "ran")))
    assert decide(chat, key).status_code == 200
    assert asked[-1] == ("notes", False)

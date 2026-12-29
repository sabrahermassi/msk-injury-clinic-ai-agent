"""Live traces: the spans of a step hold ids, numbers and fixed names, never text. No Phoenix: spans are kept in memory."""

import time
from collections.abc import Callable, Iterator

import pytest
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core import query_log, tracing
from app.core.step_log import logged
from app.ask_notes.retrieve import RetrievedChunk

MARK = "MARKEDTEXT"


@pytest.fixture
def spans() -> Iterator[Callable[[], list[ReadableSpan]]]:
    exporter = InMemorySpanExporter()
    tracing.shutdown()
    tracing.setup(exporter)

    def finished() -> list[ReadableSpan]:
        tracing.shutdown()  # sends what is waiting
        return list(exporter.get_finished_spans())

    yield finished
    tracing.shutdown()


def everything_in(span: ReadableSpan) -> str:
    return f"{span.name} {dict(span.attributes or {})} {span.status.description} {[dict(e.attributes or {}) for e in span.events]}"


@logged
def run_agent(question: str) -> str:
    chat(question)
    return search_chunks(question)[0].text


@logged
def chat(question: str) -> str:
    query_log.add_tokens(12, 3)
    return MARK


@logged
def search_chunks(question: str) -> list[RetrievedChunk]:
    return [RetrievedChunk(chunk_id=7, note_id=2, position=0, text=MARK, score=0.5, body_part=MARK, severity=None, note_date=None)]


@logged
def check_answer(answer: str) -> None:
    raise ValueError(f"bad answer: {answer}")


@logged
def not_a_step() -> None:
    pass


def test_steps_are_nested_in_order_with_tokens_and_ids_and_no_text(spans: Callable[[], list[ReadableSpan]]) -> None:
    with query_log.tracing("agent", "test-user"):
        run_agent(MARK)
        not_a_step()
        with pytest.raises(ValueError):
            check_answer(MARK)

    found = {span.name: span for span in spans()}
    assert set(found) == {"agent", "model_call", "search", "answer_check"}
    outer, model, search = found["agent"], found["model_call"], found["search"]
    assert outer.context is not None and model.parent is not None and search.parent is not None
    assert model.parent.span_id == search.parent.span_id == outer.context.span_id
    assert outer.start_time and model.start_time and search.end_time and outer.end_time
    assert outer.start_time <= model.start_time <= search.end_time <= outer.end_time
    assert model.attributes is not None and search.attributes is not None
    assert (model.attributes["llm.token_count.prompt"], model.attributes["llm.token_count.completion"]) == (12, 3)
    assert (search.attributes["chunk.ids"], search.attributes["chunk.scores"]) == ((7,), (0.5,))
    assert len({span.attributes["request_id"] for span in found.values() if span.attributes}) == 1
    assert found["answer_check"].status.description == "ValueError"
    assert not any(MARK in everything_in(span) for span in found.values())


def test_a_phoenix_that_is_down_delays_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    tracing.shutdown()
    monkeypatch.setenv("PHOENIX_ENDPOINT", "http://127.0.0.1:9/v1/traces")  # nothing listens on port 9
    tracing.setup()
    try:
        started = time.perf_counter()
        for _ in range(20):
            assert run_agent("How is my knee?") == MARK
        assert time.perf_counter() - started < 1
    finally:
        tracing.shutdown()


def test_without_an_address_nothing_is_traced(monkeypatch: pytest.MonkeyPatch) -> None:
    tracing.shutdown()
    monkeypatch.delenv("PHOENIX_ENDPOINT", raising=False)
    tracing.setup()
    with tracing.step("question") as opened:
        assert opened.span is None


def test_the_fingerprint_is_the_same_for_one_user_and_differs_between_users(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINGERPRINT_KEY", "test-key")
    mine = query_log.fingerprint("one", "How is  my knee? ")
    assert mine == query_log.fingerprint("one", "how is my knee?")
    assert mine != query_log.fingerprint("two", "how is my knee?")
    assert mine is not None and "knee" not in mine


def test_with_no_key_there_is_no_fingerprint_and_one_warning(monkeypatch: pytest.MonkeyPatch,
                                                            caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.delenv("FINGERPRINT_KEY", raising=False)
    monkeypatch.setattr(query_log, "_no_key_warned", False)
    assert query_log.fingerprint("one", "knee") is None and query_log.fingerprint("one", "knee") is None
    assert [record.getMessage() for record in caplog.records].count(
        "FINGERPRINT_KEY is not set: no question fingerprint is stored") == 1

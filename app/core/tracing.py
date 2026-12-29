"""Live traces: one span per step, sent to the owner's Phoenix. Ids, numbers and fixed names only, never text.

Off unless PHOENIX_ENDPOINT is set. Spans are sent from a background thread, so a Phoenix that is down or slow
never delays or breaks an answer.
"""

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.trace import Span, Status, StatusCode, Tracer

logger = logging.getLogger(__name__)

PROJECT = "injury-journal"
SEND_TIMEOUT_S = 5  # for one send: a stopping service can wait about 30 s for what is still queued
UNKNOWN_TOOL = "unknown_tool"
# The only names a step's span can have. A logged function that is not here makes no span.
STEP_NAMES = {
    "emergency_level": "input_check", "crisis_result": "crisis_check", "guard_says_crisis": "safety_model",
    "full_question": "follow_up_rewrite", "when_question": "question_split", "split_question": "question_split",
    "run_hybrid": "router", "run_agent": "agent", "check_question": "scope_check", "ask": "ask_notes",
    "search_chunks": "search", "best_search": "hybrid_search", "retrieve": "vector_search",
    "BM25Retriever.search": "keyword_search", "WeightedRetriever.search": "fused_search",
    "CrossEncoderRetriever.search": "rerank", "only_about": "body_part_search", "embed_query": "embed_question",
    "answer_from_chunks": "answer", "chat": "model_call", "chat_stream": "model_call", "chat_with_tools": "model_call",
    "chat_with_tools_stream": "model_call", "ToolRegistry.run": "tool_call", "check_answer": "answer_check",
    "find_bad_quotes": "quote_check", "check_pdf_isolated": "text_check", "fields_of": "fields",
    "embed_documents": "vectors",
}
# How Phoenix draws each one; a name that is not here is a plain step.
KINDS = {"model_call": "LLM", "safety_model": "GUARDRAIL", "tool_call": "TOOL", "embed_question": "EMBEDDING",
         "vectors": "EMBEDDING", "search": "RETRIEVER", "hybrid_search": "RETRIEVER", "vector_search": "RETRIEVER",
         "keyword_search": "RETRIEVER", "fused_search": "RETRIEVER", "rerank": "RERANKER", "agent": "AGENT"}

_tracer: Tracer | None = None
_provider: TracerProvider | None = None
_request: ContextVar[str] = ContextVar("trace_request", default="")
# Tokens in and out of every model call so far in this context: a step's own are the difference.
_tokens: ContextVar[tuple[int, int]] = ContextVar("trace_tokens", default=(0, 0))


def setup(exporter: SpanExporter | None = None) -> None:
    """Start sending, when PHOENIX_ENDPOINT is set. exporter: a test's own. Safe to call twice."""
    global _tracer, _provider
    if _tracer is not None:
        return
    if exporter is None:
        endpoint = os.environ.get("PHOENIX_ENDPOINT", "").strip()  # noqa: TID251 - optional
        if not endpoint:
            return
        key = os.environ.get("PHOENIX_API_KEY", "").strip()  # noqa: TID251 - only when Phoenix's login is on
        headers = {"authorization": f"Bearer {key}"} if key else None
        exporter = OTLPSpanExporter(endpoint=endpoint, headers=headers, timeout=SEND_TIMEOUT_S)
    _provider = TracerProvider(resource=Resource.create({"openinference.project.name": PROJECT}))
    _provider.add_span_processor(BatchSpanProcessor(exporter))
    _tracer = _provider.get_tracer(__name__)


def shutdown() -> None:
    """Send what is waiting and stop."""
    global _tracer, _provider
    if _provider is not None:
        _provider.shutdown()
    _tracer = _provider = None


def set_request(request_id: object) -> None:
    """The request id every later span of this context carries."""
    _request.set(str(request_id))


def count_tokens(input_tokens: int, output_tokens: int) -> None:
    before = _tokens.get()
    _tokens.set((before[0] + input_tokens, before[1] + output_tokens))


class Step:
    """One open span, or nothing when tracing is off or the step has no name."""

    def __init__(self, name: str | None) -> None:
        self.span: Span | None = None
        self.name = name
        self.tokens = _tokens.get()
        if _tracer is None or name is None:
            return
        self.span = _tracer.start_span(name, record_exception=False, set_status_on_exception=False)
        self.note(**{"openinference.span.kind": KINDS.get(name, "CHAIN"), "request_id": _request.get() or None})

    def note(self, **attributes: Any) -> None:
        """Only numbers, ids and fixed words may be passed: nothing here checks for text."""
        if self.span is not None:
            for key, value in attributes.items():
                if value is not None:
                    self.span.set_attribute(key, value)

    def failed(self, error: BaseException) -> None:
        """The error's type, never its message or stack: they can hold text."""
        if self.span is not None:
            self.span.set_status(Status(StatusCode.ERROR, type(error).__name__))
            self.note(**{"error.type": type(error).__name__})

    def found(self, result: Any) -> None:
        """The ids and scores of the chunks a search gave."""
        if self.span is None or not isinstance(result, list) or not result:
            return
        ids = [getattr(item, "chunk_id", None) for item in result]
        scores = [getattr(item, "score", None) for item in result]
        if all(isinstance(i, int) for i in ids) and all(isinstance(s, int | float) for s in scores):
            self.note(**{"chunk.ids": ids, "chunk.scores": [float(s) for s in scores]})  # type: ignore[arg-type]

    def end(self) -> None:
        if self.span is None:
            return
        now = _tokens.get()
        if self.name == "model_call":
            self.note(**{"llm.token_count.prompt": now[0] - self.tokens[0],
                         "llm.token_count.completion": now[1] - self.tokens[1]})
        self.span.end()


@contextmanager
def step(name: str | None) -> Iterator[Step]:
    """A span that the steps inside it hang under. An error is marked and raised again."""
    opened = Step(name)
    try:
        if opened.span is None:
            yield opened
        else:
            with trace.use_span(opened.span, record_exception=False, set_status_on_exception=False):
                yield opened
    except BaseException as error:
        opened.failed(error)
        raise
    finally:
        opened.end()


def note(**attributes: Any) -> None:
    """Add to the span that is open now, if any."""
    if _tracer is None:
        return
    span = trace.get_current_span()
    for key, value in attributes.items():
        if value is not None:
            span.set_attribute(key, value)

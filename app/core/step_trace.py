"""Record each step a pipeline takes: what went in, what came out, how long, and the error if it failed.

It keeps text, so only eval runs on made-up data use it. It watches from outside: the app's own code is not changed.
"""

import dataclasses
import importlib
import inspect
import json
import sys
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from typing import Any

from pydantic import BaseModel

from app.core.step_log import safely

TEXT_SHOWN = 2000
ITEMS_SHOWN = 30
REPEAT_CHARS = 120
REPEAT_SHOWN = 60

QUESTION_STEPS = (
    "app.ask_notes.input_check:emergency_level",
    "app.agent.agent:crisis_result",
    "app.agent.agent:code_reply",
    "app.agent.follow_up:full_question",
    "app.agent.split:split_question",
    "app.agent.hybrid:run_hybrid",
    "app.agent.agent:run_agent",
    "app.core.llm:chat_with_tools_stream",
    "app.core.llm:chat_with_tools",
    "app.core.llm:chat",
    "app.core.llm:chat_stream",
    "app.agent.tools:ToolRegistry.run",
    "app.ask_notes.answer:ask",
    "app.ask_notes.input_check:check_question",
    "app.ask_notes.answer:search_chunks",
    "app.core.embed:embed_query",
    "app.rag_evals.bm25:BM25Retriever.search",
    "app.ask_notes.retrieve:retrieve",
    "app.rag_evals.fusion:WeightedRetriever.search",
    "app.rag_evals.cross_encoder:CrossEncoderRetriever.search",
    "app.ask_notes.answer:only_about",
    "app.ask_notes.retrieve:with_whole_short_documents",
    "app.ask_notes.answer:answer_from_chunks",
    "app.ask_notes.answer:generate",
    "app.ask_notes.answer:find_bad_quotes",
    "app.agent.agent:check_answer",
)
UPLOAD_STEPS = (
    "app.ask_notes.ingest_document:ingest_document",
    "app.ask_notes.pdf_check:check_bytes",
    "app.ask_notes.pdf_check:check_pdf_isolated",
    "app.ask_notes.pdf_chunker:chunk_pdf",
    "app.ask_notes.pdf_fields:fields_of",
    "app.ask_notes.pdf_fields:extract_fields",
    "app.core.llm:chat",
    "app.ask_notes.pdf_chunker:join_small_chunks",
    "app.ask_notes.pdf_prefix:texts_to_embed",
    "app.core.embed:embed_documents",
)
NOTE_STEPS = (
    "app.ask_notes.ingest:ingest_note",
    "app.ask_notes.ingest:read_fields",
    "app.semantic_search.extraction.extract:extract",
    "app.core.llm:chat",
    "app.semantic_search.extraction.check:check_fields",
    "app.ask_notes.chunker:chunk_note",
    "app.core.embed:embed_documents",
)


# a timed-out tool's thread outlives its question and keeps its context: its later steps must not join the next one's
RECORDING: ContextVar[object | None] = ContextVar("recording", default=None)


def short(value: Any) -> Any:
    """A value as JSON can hold it, with long text and long lists cut. Vectors are only counted."""
    if isinstance(value, str):
        return value if len(value) <= TEXT_SHOWN else f"{value[:TEXT_SHOWN]}… ({len(value)} characters)"
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    if isinstance(value, BaseModel):
        return short(value.model_dump())
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: short(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(k): short(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        items = list(value)
        if len(items) > 8 and all(isinstance(item, float) for item in items):
            return f"<{len(items)} numbers>"
        cut = [short(item) for item in items[:ITEMS_SHOWN]]
        return cut + [f"… {len(items) - ITEMS_SHOWN} more"] if len(items) > ITEMS_SHOWN else cut
    return f"<{type(value).__name__}>"


def once(value: Any, step: int, first: dict[str, int]) -> Any:
    """The value with each long text or record written only where it first appears: one answer repeats its prompt and passages."""
    if isinstance(value, str | dict):
        whole = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
        if len(whole) > REPEAT_CHARS:
            where = first.setdefault(whole, step)
            if where != step:
                return f"<same as in step {where}: {(value if isinstance(value, str) else whole)[:REPEAT_SHOWN]}…>"
    if isinstance(value, dict):
        return {k: once(v, step, first) for k, v in value.items()}
    if isinstance(value, list):
        return [once(v, step, first) for v in value]
    return value


def failure(error: BaseException) -> str:
    return f"{type(error).__name__}: {short(str(error))}"


def whole_reply(parts: list[Any]) -> Any:
    """A streamed reply as one value."""
    return short("".join(parts) if all(isinstance(p, str) for p in parts) else parts)


def places(target: str) -> list[tuple[Any, str]]:
    """Where "module:function" or "module:Class.method" is bound: its owner, and every app module that imported the function."""
    module_name, _, path = target.partition(":")
    owner: Any = importlib.import_module(module_name)
    *classes, name = path.split(".")
    for part in classes:
        owner = getattr(owner, part)
    original = getattr(owner, name)
    if classes:
        return [(owner, name)]
    return [(module, attr) for key, module in list(sys.modules.items()) if key.startswith("app.")
            for attr, value in list(vars(module).items()) if value is original]


@contextmanager
def recording(targets: tuple[str, ...], into: list[dict[str, Any]]) -> Iterator[None]:
    """Append one record per call to `into`, in the order the calls start. The functions are put back afterwards."""
    depth = 0
    changed: list[tuple[Any, str, Any]] = []
    first: dict[str, int] = {}
    mine = object()

    def watched(name: str, original: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            nonlocal depth
            if RECORDING.get() not in (None, mine):
                return original(*args, **kwargs)
            given = [safely(short, a) for a in args] + [f"{k}={safely(short, v)!r}" for k, v in kwargs.items() if not callable(v)]
            record: dict[str, Any] = {"step": name, "depth": depth, "in": given, "start": time.time()}
            into.append(record)
            number = len(into)
            record["in"] = once(given, number, first)
            started = time.perf_counter()

            def done(**result: Any) -> None:
                kept = {key: once(value, number, first) for key, value in result.items()}  # once() on the whole can give text
                record.update(seconds=round(time.perf_counter() - started, 3), **kept)

            depth += 1
            try:
                out = original(*args, **kwargs)
            except BaseException as error:
                done(error=safely(failure, error))
                raise
            finally:
                depth -= 1
            if not inspect.isgenerator(out):
                done(out=safely(short, out))
                return out

            def passed_on() -> Generator[Any, Any, Any]:
                parts: list[Any] = []
                try:
                    result: Any = yield from collected(out, parts)
                    done(out=safely(whole_reply, parts))
                    return result
                except Exception as error:
                    done(out=safely(short, parts), error=safely(failure, error))
                    raise

            return passed_on()

        return call

    token = RECORDING.set(mine)
    try:
        for target in targets:
            label = target.partition(":")[2]
            found = places(target)
            original = getattr(*found[0])
            replacement = watched(label, original)
            for owner, attr in found:
                changed.append((owner, attr, original))
                setattr(owner, attr, replacement)
        yield
    finally:
        for owner, attr, original in reversed(changed):
            setattr(owner, attr, original)
        RECORDING.reset(token)


def collected(source: Any, parts: list[Any]) -> Any:
    """Pass a generator on, keeping what it yields; its return value comes through."""
    while True:
        try:
            item = next(source)
        except StopIteration as stop:
            return stop.value
        parts.append(item)
        yield item


def as_text(steps: list[dict[str, Any]]) -> str:
    """The steps as an indented list a person can read."""
    lines = []
    for number, step in enumerate(steps, 1):
        pad = "    " * step["depth"]
        lines.append(f"{pad}{number}. {step['step']}  ({step.get('seconds', '?')} s)")
        lines.append(f"{pad}   in:  {step['in']}")
        if "out" in step:
            lines.append(f"{pad}   out: {step['out']}")
        if "error" in step:
            lines.append(f"{pad}   ERROR: {step['error']}")
    return "\n".join(lines)

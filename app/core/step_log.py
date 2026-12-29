"""One log line when an action starts and one when it ends or fails, for the upload and the question pipelines.

Notes are health data, so a line holds ids, counts, times, fixed labels and error types: never text.
"""

import inspect
import logging
import time
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from functools import partial, wraps
from typing import Any, ParamSpec, TypeVar, cast

from app.core import query_log, tracing

logger = logging.getLogger("app.steps")

P = ParamSpec("P")
R = TypeVar("R")
ITEMS_SHOWN = 20
# The app's own fixed words, written as they are only where our code sets the value: a question can be one of them too.
LABELS = frozenset({
    "in_scope", "out_of_scope", "urgent", "medical", "crisis", "normal", "answered", "refused", "not_found", "failed_check",
    "time_budget", "ran", "error", "calculator", "searchNotes", "askNotes", "addNote", "rememberFact", "askDatabase", "askUser",
})
# Fields of a result that hold no text.
FIELDS = ("id", "chunk_id", "document_id", "chunks", "created", "refused", "stop_reason", "status", "emergency", "page")
COUNTED = ("citations", "steps", "pages", "blank_pages")
# Steps whose returned string is a label, and the position of an argument that is a tool's name.
LABEL_RESULTS = ("emergency_level", "check_question")
LABEL_ARGUMENT = {"ToolRegistry.run": 1}

_run: ContextVar[tuple[str, int]] = ContextVar("step_run", default=("", 0))


def setup() -> None:
    """Show the app's INFO lines. Without this Python shows only warnings and errors. Safe to call twice."""
    app = logging.getLogger("app")
    app.setLevel(logging.INFO)
    if not app.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        app.addHandler(handler)


def described(value: Any, label: bool = False) -> str:
    """A value without its text. label: our code set it, so one of LABELS is written as it is."""
    if value is None or isinstance(value, bool | int | float):
        return str(value)
    if isinstance(value, str):
        return value if label and value in LABELS else f"str[{len(value)}]"
    if isinstance(value, bytes):
        return f"bytes[{len(value)}]"
    if isinstance(value, dict):
        return f"dict[{len(value)}]"
    if isinstance(value, list | tuple | set):
        ids = [getattr(item, "chunk_id", getattr(item, "id", None)) for item in list(value)[:ITEMS_SHOWN]]
        known = [i for i in ids if isinstance(i, int)]
        return f"list[{len(value)}]" + (f" ids={known}" if known else "")
    found = [f"{name}={described(getattr(value, name), label=True)}" for name in FIELDS if isinstance(getattr(value, name, None), bool | int | str)]
    found += [f"{name}={len(getattr(value, name))}" for name in COUNTED if isinstance(getattr(value, name, None), list)]
    if getattr(value, "document", None) is not None:
        found.append(f"document_id={getattr(value.document, 'id', None)}")
    return f"{type(value).__name__}({' '.join(found)})"


def safely(describe: Callable[[Any], Any], value: Any) -> Any:
    """What describe makes of the value. Recording only reports: a mistake here must never fail the step being recorded."""
    try:
        return describe(value)
    except Exception as error:  # noqa: BLE001 - see the docstring; only the type is logged, the message can hold text
        logger.warning("step value not recorded: %s", type(error).__name__)
        return f"<not recorded: {type(error).__name__}>"


def run_id() -> tuple[str, int]:
    """The id that joins one question's or upload's lines, and how deep this action is inside it."""
    run, depth = _run.get()
    trace = query_log.current()
    if trace is not None:
        return str(trace.request_id)[:8], depth
    return run or uuid.uuid4().hex[:8], depth


def logged(function: Callable[P, R]) -> Callable[P, R]:
    """Log this action's start, then its end with the time taken, or its failure with the error's type."""
    name = function.__qualname__
    span_name = tracing.STEP_NAMES.get(name)

    def noted(opened: tracing.Step, args: tuple[Any, ...], result: Any) -> None:
        opened.found(result)
        if name == "ToolRegistry.run":  # the model writes the name: only one the app has is kept
            known = safely(lambda given: given[1] if given[1] in given[0].names() else tracing.UNKNOWN_TOOL, args)
            opened.note(**{"tool.name": known})
        if name == "guard_says_crisis" and result is None:  # off, failed or too slow: the lists decided alone
            opened.note(skipped=True)

    def begin(args: tuple[Any, ...], kwargs: dict[str, Any]) -> tuple[str, int, float]:
        run, depth = run_id()
        given = [safely(partial(described, label=i == LABEL_ARGUMENT.get(name)), a) for i, a in enumerate(args)]
        given += [f"{k}={safely(described, v)}" for k, v in kwargs.items()]
        logger.info("run=%s depth=%d step=%s start in=%s", run, depth, name, ", ".join(given))
        return run, depth, time.perf_counter()

    def end(run: str, depth: int, started: float, result: str) -> None:
        logger.info("run=%s depth=%d step=%s done ms=%.0f out=%s", run, depth, name, (time.perf_counter() - started) * 1000, result)

    def failed(run: str, depth: int, started: float, error: BaseException) -> None:
        ms = (time.perf_counter() - started) * 1000
        logger.warning("run=%s depth=%d step=%s failed ms=%.0f error=%s", run, depth, name, ms, type(error).__name__)

    if inspect.isgeneratorfunction(function):
        @wraps(function)
        def streamed(*args: P.args, **kwargs: P.kwargs) -> Any:
            run, depth, started = begin(args, kwargs)
            opened = tracing.Step(span_name)  # not made the current span: that would leak out between two pieces
            try:
                result = yield from cast(Any, function)(*args, **kwargs)
            except BaseException as error:  # GeneratorExit too: a stream stopped early
                opened.failed(error)
                failed(run, depth, started, error)
                raise
            finally:
                opened.end()
            end(run, depth, started, "stream")
            return result

        return cast(Callable[P, R], streamed)

    @wraps(function)
    def call(*args: P.args, **kwargs: P.kwargs) -> R:
        run, depth, started = begin(args, kwargs)
        token = _run.set((run, depth + 1))
        try:
            with tracing.step(span_name) as opened:
                if name == "ToolRegistry.run":
                    noted(opened, args, None)  # also when the tool fails
                result = function(*args, **kwargs)
                noted(opened, args, result)
        except BaseException as error:
            failed(run, depth, started, error)
            raise
        finally:
            _run.reset(token)
        end(run, depth, started, safely(partial(described, label=name in LABEL_RESULTS), result))
        return result

    return call

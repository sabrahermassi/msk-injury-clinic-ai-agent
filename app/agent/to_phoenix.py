"""Send the saved steps of a golden run, truth test or upload trace to a Phoenix screen on this computer.

    uv run python -m app.agent.to_phoenix <golden, truth or upload-trace result file> [--follow]

The steps hold text, so they go to 127.0.0.1 only, and only those three (made-up data) are read.
--follow keeps sending a truth test's new answers while it runs; stop it with Ctrl-C.
"""

import argparse
import json
import time
import urllib.request
from pathlib import Path
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from app.agent.golden_run import Row, load_golden, with_steps
from app.core.eval_path import in_eval

PHOENIX = "http://127.0.0.1:6006/v1/traces"
CHECKS = ("tool_ok", "refusal_ok", "keywords_ok", "emergency_ok", "confirm_ok")
KINDS = {"chat": "LLM", "generate": "LLM", "embed": "EMBEDDING", "Retriever.search": "RETRIEVER",
         "retrieve": "RETRIEVER", "search_chunks": "RETRIEVER", "ToolRegistry.run": "TOOL"}
SECOND = 1_000_000_000  # span times are in nanoseconds


def kind(step: str) -> str:
    return next((found for part, found in KINDS.items() if part in step), "CHAIN")


def add_steps(tracer: Tracer, root: Span, steps: list[dict[str, Any]], start: int) -> None:
    """One span per step, nested by its depth. A step saved without a start time follows the one before it."""
    open_spans: list[tuple[Span, int]] = [(root, start)]  # each span and where its next child starts
    for step in steps:
        del open_spans[step["depth"] + 1:]
        parent, free = open_spans[-1]
        began = int(step["start"] * SECOND) if "start" in step else free
        ended = began + int(step.get("seconds", 0) * SECOND)
        span = tracer.start_span(step["step"], context=trace.set_span_in_context(parent), start_time=began)
        span.set_attribute("openinference.span.kind", kind(step["step"]))
        span.set_attribute("input.value", json.dumps(step["in"], ensure_ascii=False))
        if "out" in step:
            span.set_attribute("output.value", json.dumps(step["out"], ensure_ascii=False))
        if "error" in step:
            span.set_status(Status(StatusCode.ERROR, step["error"]))
        span.end(ended)
        open_spans[-1] = (parent, ended)
        open_spans.append((span, began))


def running(url: str) -> bool:
    """Asked once up front: the exporter retries each step, so a stopped Phoenix would hang the command for many minutes."""
    try:
        with urllib.request.urlopen(url.removesuffix("/v1/traces"), timeout=3):  # noqa: S310 - a fixed local address
            return True
    except OSError:
        return False


def project(name: str, exporter: SpanExporter) -> TracerProvider:
    provider = TracerProvider(resource=Resource({"openinference.project.name": name}))
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider


def send_saves(run: dict[str, Any], name: str, exporter: SpanExporter) -> None:
    """One trace per uploaded PDF and saved note. A failed step marks its trace FAIL, even if the save went on."""
    provider = project(name, exporter)
    tracer = provider.get_tracer(__name__)
    for record in run["uploads"] + run.get("notes", []):
        title = f"upload {record['file']}" if "file" in record else f"note {record['note']}"
        steps = record["trace"]
        failed = [step["step"] for step in steps if "error" in step]
        error = record.get("error") or (f"failed: {', '.join(failed)}" if failed else None)
        start = int(steps[0]["start"] * SECOND) if steps else time.time_ns()
        root = tracer.start_span(f"{'FAIL' if error else 'ok'} {title}", start_time=start)
        root.set_attribute("openinference.span.kind", "CHAIN")
        root.set_attribute("input.value", title)
        if error:
            root.set_status(Status(StatusCode.ERROR, error))
        add_steps(tracer, root, steps, start)
        root.end(start + int(steps[0].get("seconds", 0) * SECOND) if steps else start)
    provider.shutdown()


def send_answers(outcomes: list[dict[str, Any]], name: str, exporter: SpanExporter) -> None:
    """One trace per answer of a truth test, FAIL where the test counted it wrong."""
    provider = project(name, exporter)
    tracer = provider.get_tracer(__name__)
    for outcome in outcomes:
        steps = outcome.get("trace", [])  # older result files have no steps, or steps with no start time
        wrong = [] if outcome["true_ok"] else [f"wrong answer, expected: {outcome['true']}"]
        wrong += ["source not cited"] if outcome["source_ok"] is False else []
        wrong += [outcome["error"]] if outcome["error"] else []
        start = int(steps[0]["start"] * SECOND) if steps and "start" in steps[0] else time.time_ns()
        untimed = start + int(sum(s.get("seconds", 0) for s in steps if s["depth"] == 0) * SECOND)
        ended = max((int((s["start"] + s.get("seconds", 0)) * SECOND) for s in steps if "start" in s), default=untimed)
        title = f"#{outcome['number']} run {outcome['run']} {outcome['type']}"
        root = tracer.start_span(f"{'FAIL' if wrong else 'ok'} {title}", start_time=start)
        root.set_attribute("openinference.span.kind", "CHAIN")
        root.set_attribute("input.value", outcome["question"])
        root.set_attribute("output.value", outcome["answer"])
        if wrong:
            root.set_status(Status(StatusCode.ERROR, "; ".join(wrong)))
        add_steps(tracer, root, steps, start)
        root.end(ended)
    # no shutdown: it closes the exporter too, and --follow sends the next batch through it


def follow(results: Path, exporter: "Checked", pause: float = 15) -> None:
    """Send each new answer of a running truth test once. The test replaces its file whole, so a read is never half."""
    sent = 0
    while True:
        outcomes = with_steps(results)["outcomes"]
        if len(outcomes) > sent:
            send_answers(outcomes[sent:], results.stem, exporter)
            if exporter.failed:
                raise SystemExit(f"Phoenix did not take {exporter.failed} steps. Restart it, then run this again.")
            sent = len(outcomes)
            print(f"Sent {sent} answers so far.", flush=True)
        time.sleep(pause)


def send(run: dict[str, Any], questions: dict[str, str], exporter: SpanExporter) -> None:
    """One trace per question, named FAIL or ok with its id."""
    provider = project(run["run_id"], exporter)
    tracer = provider.get_tracer(__name__)
    for case in run["cases"]:
        row = Row.model_validate(case)
        failed = [name.removesuffix("_ok") for name in CHECKS if case[name] is False]
        if row.saved_without_ok:
            failed.append("saved without OK")
        if row.error:
            failed.append(row.error)
        start = int(row.trace[0]["start"] * SECOND) if row.trace and "start" in row.trace[0] else time.time_ns()
        root = tracer.start_span(f"{'ok' if row.auto_ok else 'FAIL'} {row.id}", start_time=start)
        root.set_attribute("openinference.span.kind", "LLM")  # Phoenix counts tokens on LLM spans only
        root.set_attribute("input.value", questions.get(row.id, row.id))
        root.set_attribute("output.value", row.answer)
        root.set_attribute("llm.token_count.prompt", row.input_tokens)
        root.set_attribute("llm.token_count.completion", row.output_tokens)
        root.set_attribute("llm.token_count.total", row.input_tokens + row.output_tokens)
        if not row.auto_ok:
            root.set_status(Status(StatusCode.ERROR, f"failed: {', '.join(failed)}"))
        add_steps(tracer, root, row.trace, start)
        root.end(start + (row.total_ms or 0) * 1_000_000)
    provider.shutdown()


class Checked(OTLPSpanExporter):
    """The exporter only logs a failed send: this counts them, so the command can say Phoenix is not running."""

    failed = 0

    def export(self, spans: Any) -> SpanExportResult:
        result = super().export(spans)
        self.failed += result is not SpanExportResult.SUCCESS
        return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Show a golden run's steps in Phoenix.")
    parser.add_argument("results", type=Path)
    parser.add_argument("--follow", action="store_true", help="keep sending a running truth test's new answers")
    args = parser.parse_args(argv)
    run = with_steps(args.results)
    saves = "uploads" in run and args.results.name.startswith("upload-trace")
    answers = "outcomes" in run and args.results.name.startswith("truth-")
    if args.follow and not answers:
        raise SystemExit("--follow is for a truth test's result file only.")
    if saves:
        name, sent = args.results.stem, len(run["uploads"]) + len(run.get("notes", []))
    elif answers:
        name, sent = args.results.stem, len(run["outcomes"])
    else:
        if "golden" not in run.get("run_id", ""):
            raise SystemExit("Not a golden run, truth test or upload trace result: only those are sent, because they hold made-up data only.")
        if "case_file" not in run:
            raise SystemExit("This result file does not name its question file. Make a new golden run and send that one.")
        questions = {case.id: case.question for case in load_golden(in_eval(Path(run["case_file"]))).cases}
        name, sent = run["run_id"], len(run["cases"])
    if not running(PHOENIX):
        raise SystemExit("Phoenix is not running. Start it first (docs/agent/README.md), then run this again.")
    exporter = Checked(endpoint=PHOENIX, timeout=5)
    if args.follow:
        return follow(args.results, exporter)
    if saves:
        send_saves(run, name, exporter)
    elif answers:
        send_answers(run["outcomes"], name, exporter)
    else:
        send(run, questions, exporter)
    if exporter.failed:
        raise SystemExit(f"Phoenix did not take {exporter.failed} steps. Restart it, then run this again.")
    print(f"Sent {sent} traces. Open http://127.0.0.1:6006 and pick the project {name}.")


if __name__ == "__main__":
    main()

"""Sending a golden run to Phoenix (app/agent/to_phoenix.py). Spans stay in memory."""

import json
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.agent import golden_run, to_phoenix
from app.agent.golden_run import Row


def row(**fields: Any) -> dict[str, Any]:
    checks = dict.fromkeys(("tool_ok", "refusal_ok", "keywords_ok", "emergency_ok", "confirm_ok"))
    base: dict[str, Any] = {
        "id": "lookup-1", "type": "lookup", "tools": [], "refused": False, "expected_level": None, "emergency": "normal",
        "saved_without_ok": False, "stop_reason": "answered", "model_calls": 1, "streamed": True, "ttft_ms": 5,
        "total_ms": 2000, "input_tokens": 100, "output_tokens": 20, "outcome": "answered", "request_id": "r",
        "error": None, "answer": "April", **checks,
    }
    return Row.model_validate({**base, **fields}).model_dump()


def test_a_failed_question_is_marked_and_its_steps_are_nested() -> None:
    steps = [{"step": "run_hybrid", "depth": 0, "in": ["When?"], "start": 100.0, "seconds": 1.5},
             {"step": "chat_with_tools", "depth": 1, "in": [], "out": "x", "start": 100.2, "seconds": 1.0},
             {"step": "check_answer", "depth": 0, "in": [], "error": "ValueError: no"}]
    exporter = InMemorySpanExporter()
    to_phoenix.send({"run_id": "a-golden-1", "cases": [row(keywords_ok=False, trace=steps)]},
                    {"lookup-1": "When?"}, exporter)
    spans = {span.name: span for span in exporter.get_finished_spans()}
    root, hybrid, chat, check = (spans[name] for name in ("FAIL lookup-1", "run_hybrid", "chat_with_tools", "check_answer"))
    assert root.status.description == "failed: keywords" and root.attributes is not None
    assert (root.attributes["input.value"], root.attributes["llm.token_count.total"]) == ("When?", 120)
    assert hybrid.parent == root.context and chat.parent == hybrid.context and check.parent == root.context
    assert chat.attributes is not None and chat.attributes["openinference.span.kind"] == "LLM"
    assert check.start_time == hybrid.end_time  # no saved start: it follows the step before it
    assert check.status.description == "ValueError: no"


@pytest.fixture
def any_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    """The results here are temporary files, outside eval/."""
    monkeypatch.setattr(golden_run, "in_eval", lambda path: path)


def test_a_result_file_outside_eval_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="not in eval/"):
        to_phoenix.main([str(tmp_path / "golden.json")])


@pytest.mark.usefixtures("any_folder")
def test_only_a_golden_run_is_sent(tmp_path: Path) -> None:
    results = tmp_path / "other.json"
    results.write_text(json.dumps({"run_id": "truth-1"}), encoding="utf-8")
    with pytest.raises(SystemExit, match="Not a golden run"):
        to_phoenix.main([str(results)])


@pytest.mark.usefixtures("any_folder")
def test_a_stopped_phoenix_is_said_before_anything_is_sent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    results = tmp_path / "golden.json"
    results.write_text(json.dumps({"run_id": "a-golden-1", "case_file": "eval/agent/golden.json", "cases": []}), encoding="utf-8")
    monkeypatch.setattr(to_phoenix, "PHOENIX", "http://127.0.0.1:1/v1/traces")
    monkeypatch.setattr(to_phoenix, "send", lambda *args: pytest.fail("sent"))
    with pytest.raises(SystemExit, match="not running"):
        to_phoenix.main([str(results)])


def test_a_crashed_question_is_marked_though_every_check_passed() -> None:
    exporter = InMemorySpanExporter()
    to_phoenix.send({"run_id": "a-golden-1", "cases": [row(error="TimeoutError", trace=[])]}, {}, exporter)
    [root] = exporter.get_finished_spans()
    assert (root.name, root.status.description) == ("FAIL lookup-1", "failed: TimeoutError")


def test_uploads_and_notes_are_sent_and_a_failed_step_marks_its_trace() -> None:
    step = {"step": "ingest_note", "depth": 0, "in": [], "start": 100.0, "seconds": 1.0}
    broken = {"step": "extract", "depth": 1, "in": [], "start": 100.1, "seconds": 0.5, "error": "ValueError: no"}
    exporter = InMemorySpanExporter()
    run = {"uploads": [{"file": "a.pdf", "trace": [], "error": "PdfRefused: empty"}],
           "notes": [{"note": "n1", "trace": [step, broken]}]}
    to_phoenix.send_saves(run, "upload-trace-1", exporter)
    spans = {span.name: span for span in exporter.get_finished_spans()}
    assert spans["FAIL upload a.pdf"].status.description == "PdfRefused: empty"
    assert spans["FAIL note n1"].status.description == "failed: extract"
    assert spans["extract"].parent == spans["ingest_note"].context


@pytest.mark.usefixtures("any_folder")
def test_the_command_sends_an_upload_trace_file_only_under_its_own_name(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    data = json.dumps({"setup": {}, "uploads": [{"file": "a.pdf", "trace": []}], "notes": []})
    named, other = tmp_path / "upload-trace-1.json", tmp_path / "other.json"
    named.write_text(data, encoding="utf-8")
    other.write_text(data, encoding="utf-8")
    sent: list[str] = []
    monkeypatch.setattr(to_phoenix, "running", lambda url: True)
    monkeypatch.setattr(to_phoenix, "send_saves", lambda run, name, exporter: sent.append(name))
    to_phoenix.main([str(named)])
    assert sent == ["upload-trace-1"] and "Sent 1 traces" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="Not a golden run"):
        to_phoenix.main([str(other)])


def outcome(**fields: Any) -> dict[str, Any]:
    step = {"step": "run_hybrid", "depth": 0, "in": [], "start": 100.0, "seconds": 2.0}
    return {"number": 6, "run": 1, "type": "time", "question": "When?", "true": "April", "answer": "May",
            "true_ok": False, "source_ok": None, "error": None, "trace": [step], **fields}


def test_a_wrong_truth_answer_is_marked_with_what_was_expected() -> None:
    exporter = InMemorySpanExporter()
    to_phoenix.send_answers([outcome(), outcome(run=2, true_ok=True)], "truth-1", exporter)
    spans = {span.name: span for span in exporter.get_finished_spans()}
    bad = spans["FAIL #6 run 1 time"]
    assert bad.status.description == "wrong answer, expected: April" and bad.end_time == 102 * to_phoenix.SECOND
    assert "ok #6 run 2 time" in spans


def test_an_older_truth_file_is_still_sent() -> None:
    exporter = InMemorySpanExporter()
    untimed = {"step": "run_hybrid", "depth": 0, "in": [], "seconds": 2.0}
    no_trace = outcome(run=2)
    del no_trace["trace"]
    to_phoenix.send_answers([outcome(trace=[untimed]), no_trace], "truth-1", exporter)
    spans = {span.name: span for span in exporter.get_finished_spans()}
    root = spans["FAIL #6 run 1 time"]
    assert root.start_time and root.end_time == root.start_time + 2 * to_phoenix.SECOND
    assert "FAIL #6 run 2 time" in spans


@pytest.mark.usefixtures("any_folder")
def test_follow_sends_each_new_answer_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    results = tmp_path / "truth-1.json"
    results.write_text(json.dumps({"outcomes": [outcome()]}), encoding="utf-8")
    sent: list[int] = []

    def next_answer(seconds: float) -> None:
        if len(sent) > 1:
            raise KeyboardInterrupt
        results.write_text(json.dumps({"outcomes": [outcome(), outcome(run=2)]}), encoding="utf-8")

    monkeypatch.setattr(to_phoenix, "send_answers", lambda outcomes, *_: sent.append(len(outcomes)))
    monkeypatch.setattr("time.sleep", next_answer)
    with pytest.raises(KeyboardInterrupt):
        to_phoenix.follow(results, to_phoenix.Checked(endpoint=to_phoenix.PHOENIX))
    assert sent == [1, 1]


def test_a_second_batch_of_answers_still_reaches_phoenix() -> None:
    exporter = InMemorySpanExporter()
    to_phoenix.send_answers([outcome()], "truth-1", exporter)
    to_phoenix.send_answers([outcome(run=2)], "truth-1", exporter)
    assert {span.name for span in exporter.get_finished_spans()} >= {"FAIL #6 run 1 time", "FAIL #6 run 2 time"}

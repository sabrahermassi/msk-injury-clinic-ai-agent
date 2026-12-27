import contextvars
from collections.abc import Iterator
from datetime import date

import pytest

from app.ask_notes import answer as ask_notes
from app.ask_notes import input_check
from app.core import step_trace

VERDICT = "app.ask_notes.input_check:check_question"


def test_every_step_name_exists() -> None:
    for target in step_trace.QUESTION_STEPS + step_trace.UPLOAD_STEPS + step_trace.NOTE_STEPS:
        assert step_trace.places(target), target


def test_a_call_is_recorded_wherever_the_function_was_imported(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = lambda question, model=None: "in_scope"  # noqa: E731
    monkeypatch.setattr(input_check, "check_question", fake)
    monkeypatch.setattr(ask_notes, "check_question", fake)
    steps: list[dict[str, object]] = []
    with step_trace.recording((VERDICT,), steps):
        getattr(ask_notes, "check_question")("When?")  # noqa: B009 - the name it imported
    [step] = steps
    assert (step["step"], step["in"], step["out"], step["depth"]) == ("check_question", ["When?"], "in_scope", 0)
    assert getattr(ask_notes, "check_question") is fake and input_check.check_question is fake


def test_a_failed_step_keeps_its_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(question: str, model: str | None = None) -> str:
        raise TimeoutError("too slow")

    monkeypatch.setattr(input_check, "check_question", broken)
    steps: list[dict[str, object]] = []
    with step_trace.recording((VERDICT,), steps), pytest.raises(TimeoutError):
        input_check.check_question("When?")
    assert steps[0]["error"] == "TimeoutError: too slow"


def test_a_streamed_reply_is_recorded_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    def pieces(question: str, model: str | None = None) -> Iterator[str]:
        yield "3 April "
        yield "2022"

    monkeypatch.setattr(input_check, "check_question", pieces)
    steps: list[dict[str, object]] = []
    with step_trace.recording((VERDICT,), steps):
        assert "".join(input_check.check_question("When?")) == "3 April 2022"
    assert steps[0]["out"] == "3 April 2022"
    assert "3 April 2022" in step_trace.as_text(steps)


def test_long_values_are_cut_and_vectors_only_counted() -> None:
    assert step_trace.short("x" * 3000).endswith("(3000 characters)")
    assert step_trace.short([0.1] * 768) == "<768 numbers>"
    assert step_trace.short({"day": date(2026, 3, 3), "data": b"abc"}) == {"day": "2026-03-03", "data": "<3 bytes>"}
    assert step_trace.short(list(range(40)))[-1] == "… 10 more"


def test_a_repeated_long_text_is_written_once() -> None:
    first: dict[str, int] = {}
    text = "p" * 500
    assert step_trace.once({"in": [text]}, 1, first) == {"in": [text]}
    again = step_trace.once([text, "short"], 2, first)
    assert again == [f"<same as in step 1: {'p' * step_trace.REPEAT_SHOWN}…>", "short"]


def test_a_repeated_record_is_written_once() -> None:
    first: dict[str, int] = {}
    chunk = {"chunk_id": 1, "text": "p" * 100, "section": "s" * 40}
    assert step_trace.once(chunk, 1, first) == chunk
    assert step_trace.once([chunk], 3, first)[0].startswith("<same as in step 1: ")


def test_a_step_that_returns_its_inner_steps_long_result_does_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    passages = ["a long passage " * 20]
    monkeypatch.setattr(input_check, "emergency_level", lambda text: passages)
    monkeypatch.setattr(input_check, "check_question", lambda question, model=None: input_check.emergency_level(question))
    steps: list[dict[str, object]] = []
    with step_trace.recording((VERDICT, "app.ask_notes.input_check:emergency_level"), steps):
        assert getattr(input_check, "check_question")("When?") is passages  # noqa: B009
    assert steps[1]["out"] == passages and "<same as in step 2:" in str(steps[0]["out"])


def test_a_long_text_returned_twice_is_written_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(input_check, "check_question", lambda question, model=None: "x" * 200)
    steps: list[dict[str, object]] = []
    with step_trace.recording((VERDICT,), steps):
        input_check.check_question("When?")
        input_check.check_question("When?")
    assert str(steps[1]["out"]).startswith("<same as in step 1:")


def test_a_mistake_in_recording_never_fails_the_step(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(value: object) -> object:
        raise TypeError("a mistake in the trace")

    monkeypatch.setattr(input_check, "emergency_level", lambda text: "medical")
    monkeypatch.setattr(step_trace, "short", broken)
    records: list[dict[str, object]] = []
    with step_trace.recording(("app.ask_notes.input_check:emergency_level",), records):
        assert input_check.emergency_level("one") == "medical"
    assert records[0]["out"] == "<not recorded: TypeError>"


def test_a_late_thread_adds_nothing_to_the_next_recording(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(input_check, "check_question", lambda question, model=None: "in_scope")
    first: list[dict[str, object]] = []
    second: list[dict[str, object]] = []
    with step_trace.recording((VERDICT,), first):
        late = contextvars.copy_context()  # what a tool's worker thread gets
    with step_trace.recording((VERDICT,), second):
        assert late.run(lambda: input_check.check_question("old")) == "in_scope"
        input_check.check_question("new")
    assert [step["in"] for step in second] == [["new"]] and first == []

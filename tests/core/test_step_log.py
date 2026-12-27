import logging
from collections.abc import Iterator

import pytest

from app.core import step_log


def test_a_step_is_logged_without_its_text(caplog: pytest.LogCaptureFixture) -> None:
    @step_log.logged
    def read(note: str, top: int) -> list[str]:
        return [note]

    with caplog.at_level(logging.INFO, logger="app.steps"):
        assert read("my knee hurts", 5) == ["my knee hurts"]
    start, done = (record.getMessage() for record in caplog.records)
    assert "start in=str[13], 5" in start and "done" in done and "out=list[1]" in done
    assert "knee" not in caplog.text


def test_a_failure_logs_the_error_type_only(caplog: pytest.LogCaptureFixture) -> None:
    @step_log.logged
    def broken() -> None:
        raise ValueError("my knee hurts")

    with caplog.at_level(logging.INFO, logger="app.steps"), pytest.raises(ValueError):
        broken()
    assert "failed" in caplog.text and "error=ValueError" in caplog.text and "knee" not in caplog.text


def test_steps_inside_a_step_share_its_run_id(caplog: pytest.LogCaptureFixture) -> None:
    @step_log.logged
    def inner() -> str:
        return "done"

    @step_log.logged
    def outer() -> str:
        return inner()

    with caplog.at_level(logging.INFO, logger="app.steps"):
        outer()
    runs = {record.getMessage().split()[0] for record in caplog.records}
    assert len(runs) == 1 and "depth=1" in caplog.text


def test_a_streamed_step_passes_every_piece_on() -> None:
    @step_log.logged
    def pieces() -> Iterator[str]:
        yield "a"
        yield "b"

    assert list(pieces()) == ["a", "b"]


def test_a_stream_stopped_early_still_ends_its_log(caplog: pytest.LogCaptureFixture) -> None:
    @step_log.logged
    def pieces() -> Iterator[str]:
        yield "a"
        yield "b"

    with caplog.at_level(logging.INFO, logger="app.steps"):
        stream = pieces()
        next(stream)
        stream.close()  # type: ignore[attr-defined]
    assert "failed" in caplog.text and "error=GeneratorExit" in caplog.text


def test_a_users_word_that_is_also_a_label_is_not_written(caplog: pytest.LogCaptureFixture) -> None:
    @step_log.logged
    def answer(question: str) -> str:
        return question

    with caplog.at_level(logging.INFO, logger="app.steps"):
        answer("crisis")
    assert "crisis" not in caplog.text and "in=str[6]" in caplog.text and "out=str[6]" in caplog.text


def test_the_apps_own_labels_and_tool_names_are_written(caplog: pytest.LogCaptureFixture) -> None:
    def check_question(question: str) -> str:
        return "in_scope"

    def run(registry: None, name: str) -> str:
        return "text"

    run.__qualname__ = "ToolRegistry.run"
    check_question.__qualname__ = "check_question"
    with caplog.at_level(logging.INFO, logger="app.steps"):
        step_log.logged(check_question)("When?")
        step_log.logged(run)(None, "askNotes")
    assert "out=in_scope" in caplog.text and "in=None, askNotes" in caplog.text


def test_a_mistake_in_logging_never_fails_the_step(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(value: object) -> str:
        raise TypeError("a mistake in the log")

    @step_log.logged
    def read(note: str) -> str:
        return note

    monkeypatch.setattr(step_log, "described", broken)
    assert read("my knee hurts") == "my knee hurts"

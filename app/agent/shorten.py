"""Make a prompt that is too long fit: the oldest database rows go first, then the oldest chat messages, then the
lowest-ranked search results. The rules and the question are never cut."""

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from app.core import llm, tracing

END_OF_DATA = "\n[End of data."
ROW_COUNT = re.compile(r"^\d+ rows?\b.*:$")  # askDatabase: then the column names, then one line per row
FOUND_NOTE = re.compile(r"^\d+\. note \d+")  # searchNotes: best first
LEFT_OUT = "({} more left out to fit)"


def first_row(lines: list[str]) -> int:
    counted = next((i for i, line in enumerate(lines) if ROW_COUNT.match(line)), None)
    return len(lines) if counted is None else counted + 2


def first_note(lines: list[str]) -> int:
    return next((i for i, line in enumerate(lines) if FOUND_NOTE.match(line)), len(lines))


def cut_lines(content: str, starts: Callable[[list[str]], int], over: int) -> str:
    """Drop lines from the end of the list in this tool result until `over` characters are gone or none is left."""
    body, marker, tail = content.rpartition(END_OF_DATA)
    if not marker:
        body, tail = content, ""
    lines = body.split("\n")
    start, dropped, saved = starts(lines), 0, 0
    while len(lines) > start and saved <= over + len(LEFT_OUT):
        saved += len(lines.pop()) + 1
        dropped += 1
    if not dropped:
        return content
    return "\n".join([*lines, LEFT_OUT.format(dropped)]) + marker + tail


def shorten(
    messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]] | None, older: int
) -> list[dict[str, Any]]:
    """A copy that fits, or as short as it can be made. older: how many chat messages follow the rules."""
    kept = [dict(m) for m in messages]

    def over() -> int:
        return llm.prompt_chars(kept, tools) - llm.MAX_PROMPT_CHARS

    def cut_results(tool: str, starts: Callable[[list[str]], int]) -> None:
        for message in kept:  # oldest first
            if over() > 0 and message.get("role") == "tool" and message.get("tool_name") == tool:
                message["content"] = cut_lines(str(message["content"]), starts, over())

    if over() <= 0:
        return kept
    tracing.note(**{"prompt.shortened": True})
    cut_results("askDatabase", first_row)
    while older and over() > 0:
        del kept[1]
        older -= 1
    cut_results("searchNotes", first_note)
    return kept

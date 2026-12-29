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


def row_starts(lines: list[str]) -> list[int]:
    """Where each database row begins: a row is one line."""
    counted = next((i for i, line in enumerate(lines) if ROW_COUNT.match(line)), None)
    return [] if counted is None else list(range(counted + 2, len(lines)))


def note_starts(lines: list[str]) -> list[int]:
    """Where each found note begins: its text can run over several lines."""
    return [i for i, line in enumerate(lines) if FOUND_NOTE.match(line)]


def cut_records(content: str, starts: Callable[[list[str]], list[int]], over: int) -> str:
    """Drop whole records from the end of this tool result until `over` characters are gone or none is left."""
    body, marker, tail = content.rpartition(END_OF_DATA)
    if not marker:
        body, tail = content, ""
    lines = body.split("\n")
    begins, dropped, saved = starts(lines), 0, 0
    note = llm.size(LEFT_OUT.format(len(begins)))  # the line that says so takes room too
    while begins and saved <= over + note:
        start = begins.pop()
        saved += sum(llm.size(line) + 1 for line in lines[start:])
        del lines[start:]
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

    def cut_results(tool: str, starts: Callable[[list[str]], list[int]]) -> None:
        for message in kept:  # oldest first
            if over() > 0 and message.get("role") == "tool" and message.get("tool_name") == tool:
                message["content"] = cut_records(str(message["content"]), starts, over())

    if over() <= 0:
        return kept
    tracing.note(**{"prompt.shortened": True})
    cut_results("askDatabase", row_starts)
    while older and over() > 0:
        del kept[1]
        older -= 1
    cut_results("searchNotes", note_starts)
    return kept

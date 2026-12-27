"""Print the steps behind one answer or one upload, from a result file.

    uv run python -m app.agent.show_trace <result file> <question number or id, or PDF name> [--run 1]
"""

import argparse
import json
from pathlib import Path
from typing import Any

from app.agent.golden_run import traces_path
from app.core.eval_path import in_eval
from app.core.step_trace import as_text


def chosen(data: dict[str, Any], wanted: str, run: int) -> dict[str, Any]:
    """The outcome of a question (truth test), or the record of a PDF (upload trace)."""
    if "uploads" in data:
        found = [u for u in data["uploads"] if wanted in u["file"]]
    elif "cases" in data:
        found = [c for c in data["cases"] if c["id"] == wanted]
    else:
        found = [o for o in data["outcomes"] if str(o["number"]) == wanted and o["run"] == run]
    if len(found) != 1:
        raise ValueError(f"{len(found)} records match {wanted!r}")
    record: dict[str, Any] = found[0]
    return record


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Show the steps behind one answer or one upload.")
    parser.add_argument("results", type=Path, help="a result file in eval/")
    parser.add_argument("which", help="a question number or id, or part of a PDF's name")
    parser.add_argument("--run", type=int, default=1)
    args = parser.parse_args(argv)
    results = in_eval(args.results)
    traced = traces_path(results)
    data = json.loads((traced if traced.exists() else results).read_text(encoding="utf-8"))
    record = chosen(data, args.which, args.run)
    for key in ("id", "question", "true", "answer", "true_ok", "source_ok", "cited", "file", "error"):
        if key in record:
            print(f"{key}: {record[key]}")
    print()
    print(as_text(record.get("trace", [])))


if __name__ == "__main__":
    main()

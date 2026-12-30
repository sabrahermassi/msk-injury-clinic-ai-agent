"""Two saved clinic runs side by side: each number as better, same or worse, and the questions that now fail.

    uv run python -m app.clinic.compare_runs <accepted run>.json <new run>.json

Both are file names in eval/clinic/results/. Exits with 1 when a number or a question is worse. It reads result files only: no database and no model.
"""

import argparse
import os

from pydantic import BaseModel

from app.clinic.ask_eval import RESULTS

MORE_IS_BETTER = ("right_page", "right_fact", "not_found_passed", "other_patient_passed", "unclear_passed", "right_tools")
LESS_IS_BETTER = ("page_not_found", "found_but_wrong", "wrong_refusals", "leaks", "bad_quotes")
SHOWN_ONLY = ("median_seconds", "model_calls")  # time changes from run to run, so it gets no verdict


class Row(BaseModel):
    id: str
    passed: bool


class Case(BaseModel):
    id: str
    right: bool


class Run(BaseModel):
    rows: list[Row]
    cases: list[Case]


class MadeWith(BaseModel):
    question_files: dict[str, str]


class Saved(BaseModel):
    made_with: MadeWith
    result: dict[str, float]
    asked: dict[str, int]
    size: dict[str, int]
    runs: list[Run]


def passing(saved: Saved) -> dict[str, bool]:
    """Each question and tool case: did it pass in most of the runs."""
    seen: dict[str, list[bool]] = {}
    for run in saved.runs:
        for row in run.rows:
            seen.setdefault(row.id, []).append(row.passed)
        for case in run.cases:
            seen.setdefault(case.id, []).append(case.right)
    return {number: sum(results) * 2 > len(results) for number, results in seen.items()}


def verdict(name: str, before: float, after: float) -> str:
    if before == after:
        return "same"
    return "better" if (after > before) == (name in MORE_IS_BETTER) else "worse"


def compare(before: Saved, after: Saved) -> tuple[list[str], bool]:
    """The lines to print, and whether anything is worse."""
    old_passing, new_passing = passing(before), passing(after)
    if differ := sorted(set(old_passing) ^ set(new_passing)):
        raise SystemExit(f"The two runs asked different questions, so their counts can't be compared: {', '.join(differ)}")
    if before.made_with != after.made_with:
        raise SystemExit("The two runs were scored by different question files, so their counts can't be compared: run both again.")
    if len(before.runs) != len(after.runs):  # a leak or a bad quote counts from any run, so fewer runs look better
        raise SystemExit("The two runs have a different number of runs, so their counts can't be compared: use the same --runs.")
    lines = []
    if before.size != after.size:
        lines.append("Warning: the two runs read different documents.")
    worse = False
    for name in (*MORE_IS_BETTER, *LESS_IS_BETTER):
        if name == "unclear_passed" and name not in before.result:  # only a set with unclear questions has it
            continue
        old, new = before.result[name], after.result[name]
        found = verdict(name, old, new)
        worse = worse or found == "worse"
        lines.append(f"{name:<22} {old:>6g} -> {new:<6g} {found}")
    lines += [f"{name:<22} {before.result[name]:>6g} -> {after.result[name]:<6g}" for name in SHOWN_ONLY]
    failing = sorted(number for number, ok in new_passing.items() if not ok and old_passing[number])
    if failing:
        lines.append(f"Now failing: {', '.join(failing)}")
    return lines, worse or bool(failing)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare two saved clinic runs.")
    parser.add_argument("accepted")
    parser.add_argument("new")
    args = parser.parse_args(argv)
    paths = [RESULTS / os.path.basename(name) for name in (args.accepted, args.new)]  # nothing outside the results folder
    lines, worse = compare(*(Saved.model_validate_json(path.read_text(encoding="utf-8")) for path in paths))
    print("\n".join(lines))
    if worse:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

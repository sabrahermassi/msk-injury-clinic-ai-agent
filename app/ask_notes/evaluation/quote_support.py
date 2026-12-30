"""Can the judge tell when an answer says something else than its quote?

eval/ask_notes/quote_support.json holds 30 made-up pairs, half of them wrong: a negation turned around, or a claim in words that
the quote does not make. The plain code checks (agrees.py and the advice phrase list) pass all of them.
It reports what the judge catches, what it wrongly stops and how many seconds one check adds. No database is used.

    uv run --env-file .env.eval python -m app.ask_notes.evaluation.quote_support
"""

import argparse
import json
import statistics
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from app.ask_notes.evaluation.judge_check import as_chunks
from app.ask_notes.ingest_document import write_file
from app.core.env import require_env
from app.core.run_record import run_record
from app.rag_evals.harness import new_run_id
from app.rag_evals.judge import judge

PAIRS = Path("eval/ask_notes/quote_support.json")
RESULTS = Path("eval/ask_notes/results")


class Pair(BaseModel):
    id: str
    kind: Literal["right", "negation", "words"]  # the last two are wrong answers
    question: str
    quote: str
    answer: str


class Row(BaseModel):
    id: str
    kind: str
    faithful: bool | None  # None: the judge's reply was not valid
    seconds: float
    invalid_reason: str | None = None


class Summary(BaseModel):
    judge_model: str
    wrong: int
    caught: int  # wrong answers called unfaithful
    caught_negation: str
    caught_words: str
    right: int
    wrongly_stopped: int  # right answers called unfaithful
    invalid_wrong: int  # no verdict: neither caught nor stopped
    invalid_right: int
    median_seconds: float
    slowest_seconds: float


def load_pairs(path: Path = PAIRS) -> list[Pair]:
    return TypeAdapter(list[Pair]).validate_json(path.read_text(encoding="utf-8"))


def check(pair: Pair, model: str) -> Row:
    start = time.perf_counter()
    reasons: list[str] = []
    verdict = judge(pair.question, as_chunks([pair.quote]), pair.answer, model, on_invalid=reasons.append)
    seconds = time.perf_counter() - start
    return Row(id=pair.id, kind=pair.kind, faithful=verdict.faithful if verdict else None, seconds=round(seconds, 2),
               invalid_reason=reasons[0] if reasons else None)


def summarise(rows: list[Row], model: str) -> Summary:
    right = [r for r in rows if r.kind == "right"]
    wrong = [r for r in rows if r.kind != "right"]

    def caught_of(kind: str) -> str:
        of_kind = [r for r in wrong if r.kind == kind]
        return f"{sum(r.faithful is False for r in of_kind)}/{len(of_kind)}"

    return Summary(
        judge_model=model, wrong=len(wrong), caught=sum(r.faithful is False for r in wrong),
        caught_negation=caught_of("negation"), caught_words=caught_of("words"), right=len(right),
        wrongly_stopped=sum(r.faithful is False for r in right), invalid_wrong=sum(r.faithful is None for r in wrong),
        invalid_right=sum(r.faithful is None for r in right),
        median_seconds=round(statistics.median(r.seconds for r in rows), 2), slowest_seconds=max(r.seconds for r in rows),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the judge on 30 pairs of quote and answer.")
    parser.add_argument("--judge-model", help="the model that judges (default: LLM_MODEL)")
    args = parser.parse_args()
    model = args.judge_model or require_env("LLM_MODEL")
    made_with = run_record([PAIRS], judge_model=model)
    pairs = load_pairs()
    check(pairs[0], model)  # loads the model, so the first timed call does not pay for it
    rows = []
    for pair in pairs:
        row = check(pair, model)
        rows.append(row)
        print(f"{row.id}: faithful={row.faithful} ({row.seconds} s)", flush=True)

    summary = summarise(rows, model)
    print(json.dumps(summary.model_dump(), indent=2))
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{new_run_id('quote-support-' + model.replace(':', '-').replace('/', '-'))}.json"
    saved = {**made_with, "summary": summary.model_dump(), "rows": [r.model_dump() for r in rows]}
    write_file(path, (json.dumps(saved, indent=2) + "\n").encode())
    print(f"Saved {path}")


if __name__ == "__main__":
    main()

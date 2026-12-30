"""Where the answer sits in the search before and after MiniLM, and how long and how many tokens a saved run took.

    uv run --env-file .env.eval python -m app.clinic.search_eval eval/clinic/results/<run>.json --traces http://127.0.0.1:6007

It searches with each question's own words; the agent writes its own, so a real run can differ.
--traces adds each step's time, from a Phoenix that was running during the run. Prints numbers and question ids only.
"""

import argparse
import json
import os
import statistics
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from app.ask_notes.answer import search_chunks
from app.ask_notes.best_search import RERANK_CUTOFF, retriever
from app.ask_notes.retrieve import RetrievedChunk
from app.clinic.ask_eval import RESULTS, Question, answers_on, load_questions, one_form, page_holds, patient_ids
from app.clinic.tools import FOUND
from app.core import tracing
from app.core.database_guard import require_eval_database
from app.core.env import require_env
from app.rag_evals.cross_encoder import MODELS, CrossEncoderRetriever, cross_rerank, load_scorer

TOPS = (1, 3, 5, 10, 20)


def rank(chunks: list[RetrievedChunk], question: Question, sentence: bool) -> int | None:
    """The position of the first passage from the right page; with `sentence`, one that also holds the answer's sentence."""
    for place, chunk in enumerate(chunks, 1):
        if answers_on(question, chunk.title, chunk.page, page_holds) and (
                not sentence or (question.quote is not None and one_form(question.quote) in one_form(chunk.text))):
            return place
    return None


def recall(ranks: list[int | None], k: int) -> float:
    return sum(r is not None and r <= k for r in ranks) / len(ranks)


def mrr(ranks: list[int | None]) -> float:
    return sum(1 / r for r in ranks if r is not None) / len(ranks)


def moved(before: list[int | None], after: list[int | None]) -> dict[str, int]:
    pairs = [(b, a) for b, a in zip(before, after, strict=True) if b is not None and a is not None]
    return {"up": sum(a < b for b, a in pairs), "same": sum(a == b for b, a in pairs), "down": sum(a > b for b, a in pairs),
            "not found": len(before) - len(pairs), "into top 5": sum(b > 5 >= a for b, a in pairs),
            "out of top 5": sum(a > 5 >= b for b, a in pairs)}


def percentiles(values: list[float]) -> str:
    cuts = statistics.quantiles(values, n=100, method="inclusive")
    return f"n={len(values)} p50={cuts[49]:.2f} p95={cuts[94]:.2f} p99={cuts[98]:.2f}"


def search_report() -> None:
    model = require_env("EMBED_MODEL")
    ids = patient_ids()
    scorer = load_scorer(MODELS["minilm"])
    ranks: defaultdict[tuple[bool, str], list[int | None]] = defaultdict(list)
    for question in load_questions():
        if question.document is None or question.page is None:
            continue
        owner = ids[question.patient]
        search = retriever(model, owner)
        assert isinstance(search, CrossEncoderRetriever)
        first = search.inner.search(question.question, search.candidates, None)
        reranked = cross_rerank(question.question, first, scorer)
        stages = {"before": first, "after": reranked,
                  "over cutoff": [c for c in reranked[:FOUND] if c.score >= RERANK_CUTOFF],
                  "given": search_chunks(question.question, model, None, FOUND, owner)}
        for sentence in (False, True):
            for stage, chunks in stages.items():
                ranks[sentence, stage].append(rank(chunks, question, sentence))
        print(question.id, "page", ranks[False, "before"][-1], ranks[False, "after"][-1],
              "sentence", ranks[True, "before"][-1], ranks[True, "after"][-1])
    for sentence, name in ((False, "right page"), (True, "answer sentence")):
        total = len(ranks[sentence, "before"])
        print(f"\n{name}, {total} questions")
        for stage in ("before", "after"):
            found = ranks[sentence, stage]
            places = {p: found.count(p) for p in sorted({r for r in found if r is not None})}
            print(stage, " ".join(f"recall@{k}={recall(found, k):.0%}" for k in TOPS), f"MRR={mrr(found):.2f}", places)
        print(moved(ranks[sentence, "before"], ranks[sentence, "after"]))
        for stage in ("over cutoff", "given"):
            print(stage, sum(r is not None for r in ranks[sentence, stage]), "of", total)


def step_times(spans: list[dict[str, Any]]) -> dict[str, list[float]]:
    """Seconds per step name, in the traces the eval started (they hold a "question" span)."""
    ours = {s["context"]["trace_id"] for s in spans if s["name"] == "question"}
    times: defaultdict[str, list[float]] = defaultdict(list)
    for span in spans:
        if span["context"]["trace_id"] in ours:
            start, end = (datetime.fromisoformat(span[key]) for key in ("start_time", "end_time"))
            times[span["name"]].append((end - start).total_seconds())
    return dict(times)


def read_spans(phoenix: str, since: datetime) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    query: dict[str, Any] = {"limit": 1000, "start_time": since.isoformat()}
    while True:
        url = f"{phoenix}/v1/projects/{tracing.PROJECT}/spans?{urllib.parse.urlencode(query)}"
        with urllib.request.urlopen(url, timeout=30) as response:
            page = json.load(response)
        spans += page["data"]
        if not page.get("next_cursor"):
            return spans
        query["cursor"] = page["next_cursor"]


def local_phoenix(address: str) -> str:
    """The address is rebuilt from its port alone, so a command can't send the script to another machine."""
    parts = urllib.parse.urlsplit(address)
    if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost") or parts.port is None:
        raise argparse.ArgumentTypeError("use the Phoenix on this machine, for example http://127.0.0.1:6007")
    return f"http://127.0.0.1:{int(parts.port)}"


def run_report(path: Path, phoenix: str | None) -> None:
    rows = [row for run in json.loads(path.read_text(encoding="utf-8"))["runs"] for row in run["rows"]]
    print("\nper question")
    for key in ("seconds", "model_calls", "input_tokens", "output_tokens"):
        print(key, percentiles([row[key] for row in rows]))
    if phoenix:
        # the file is named after the moment its run started, in local time
        since = datetime.strptime(path.stem.removeprefix("clinic-"), "%Y%m%d-%H%M%S").astimezone()
        print("\nseconds per step, in every run since this one started")
        for name, values in step_times(read_spans(phoenix, since)).items():
            if len(values) > 1:
                print(name, percentiles(values))


def main(argv: list[str] | None = None) -> None:
    require_eval_database()
    parser = argparse.ArgumentParser(description="Score the clinic's search, and time a saved run.")
    parser.add_argument("run", help="the file name of a saved result of app.clinic.ask_eval, in eval/clinic/results/")
    parser.add_argument("--traces", type=local_phoenix, help="the Phoenix that was running during the run, for example http://127.0.0.1:6007")
    args = parser.parse_args(argv)
    search_report()
    run_report(RESULTS / os.path.basename(args.run), args.traces)  # nothing outside the results folder


if __name__ == "__main__":
    main()

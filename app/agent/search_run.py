"""Does search bring the right passages? Count them for the truth test's questions, without asking the answering model.

eval/truth/passages.json says which passages hold each fact a question needs. Two lists are scored:
"ranked" is what search returns (top 1, 3 and 5), "given" is what the answering model would receive, with and without
whole short PDFs. A follow-up is searched as both its questions, as written. It runs only on an _eval database.
hit@k is the share of questions with any fact in the top k, MRR how high the first one is. The time is the ranked search.

    uv run --env-file .env.eval python -m app.agent.search_run --email you@example.com
"""

import argparse
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.agent.database import known_body_parts
from app.agent.golden_run import percentile
from app.agent.tools import parts_named, spelled
from app.agent.truth_run import QUESTIONS, RESULTS_DIR, Question, load_questions, same_document
from app.ask_notes import answer as ask_notes
from app.ask_notes.best_search import best_search
from app.ask_notes.exact_path import with_exact_filters
from app.ask_notes.ingest_document import list_documents
from app.ask_notes.retrieve import RetrievedChunk
from app.core.accounts import terminal_user
from app.core.database_guard import require_eval_database
from app.core.env import require_env
from app.core.eval_path import in_eval
from app.core.run_record import run_record
from app.core.search_filters import SearchFilters
from app.rag_evals.golden import normalize

PASSAGES = Path("eval/truth/passages.json")
TOP_K = 5  # what ask() asks for
CUTS = (1, 3, TOP_K)
GROUPS = ("typed notes", "PDFs", "both")


class Passage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str  # a file name without ".pdf", or "note YYYY-MM-DD"
    text: str  # words the passage holds; empty: any passage of that source


class Marked(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int
    q: str
    facts: list[list[Passage]]  # each fact the question needs, as the passages that hold it


class Found(BaseModel):
    number: int
    question: str
    group: str
    ranked: list[int | None]  # for each fact, the rank of the first passage holding it
    given: list[bool]
    given_without_whole: list[bool]
    passages: int  # how many the model would receive
    ms: int  # the ranked search


def load_marked(path: Path, questions: list[Question]) -> list[Marked]:
    """The marks, which must cover exactly the questions that expect an answer."""
    marked = [Marked.model_validate(item) for item in json.loads(path.read_text(encoding="utf-8"))]
    expected = {number: q.q for number, q in enumerate(questions, 1) if q.expect == "answer"}
    if {m.number: m.q for m in marked} != expected:
        raise ValueError(f"{path} no longer matches the questions: mark the passages again")
    return marked


def holds(chunk: RetrievedChunk, passage: Passage, titles: dict[int, str]) -> bool:
    source = f"note {chunk.note_date}" if chunk.document_id is None else titles.get(chunk.document_id, "")
    return same_document(passage.source, source) and normalize(passage.text) in normalize(chunk.text)


def first_rank(chunks: list[RetrievedChunk], fact: list[Passage], titles: dict[int, str]) -> int | None:
    return next((rank for rank, c in enumerate(chunks, 1) if any(holds(c, p, titles) for p in fact)), None)


def group_of(marked: Marked) -> str:
    kinds = {passage.source.startswith("note ") for fact in marked.facts for passage in fact}
    if len(kinds) == 2:
        return "both"
    return "typed notes" if True in kinds else "PDFs"


@contextmanager
def without_whole_documents() -> Iterator[None]:
    name = "with_whole_short_documents"
    original = getattr(ask_notes, name)
    setattr(ask_notes, name, lambda chunks, embed_model, user_id: chunks)
    try:
        yield
    finally:
        setattr(ask_notes, name, original)


def ranked_chunks(question: str, embed_model: str, user_id: str) -> list[RetrievedChunk]:
    filters = with_exact_filters(question, None, user_id, embed_model)
    return best_search(question, embed_model, filters, TOP_K, user_id)


def given_chunks(question: str, embed_model: str, user_id: str, parts: list[str]) -> list[RetrievedChunk]:
    """What ask() passes to the model, leaving out its scope check."""
    chunks = ask_notes.search_chunks(question, embed_model, None, TOP_K, user_id)
    if not parts:
        return chunks

    def search(part: str) -> list[RetrievedChunk]:
        return ask_notes.search_chunks(question, embed_model, SearchFilters(body_part=part), TOP_K, user_id)

    return ask_notes.only_about(parts, chunks, search, TOP_K)


def measure(marked: Marked, asked: str, embed_model: str, user_id: str, titles: dict[int, str], known: list[str]) -> Found:
    question = spelled(asked, known)
    parts = parts_named(question, known)
    started = time.perf_counter()
    ranked = ranked_chunks(question, embed_model, user_id)
    ms = round((time.perf_counter() - started) * 1000)
    given = given_chunks(question, embed_model, user_id, parts)
    with without_whole_documents():
        before = given_chunks(question, embed_model, user_id, parts)
    return Found(
        number=marked.number, question=asked, group=group_of(marked),
        ranked=[first_rank(ranked, fact, titles) for fact in marked.facts],
        given=[first_rank(given, fact, titles) is not None for fact in marked.facts],
        given_without_whole=[first_rank(before, fact, titles) is not None for fact in marked.facts],
        passages=len(given), ms=ms,
    )


def share(per_question: list[list[bool]]) -> str:
    """Recall, averaged over questions: a two-fact question with one fact found counts half."""
    if not per_question:
        return "-"
    return f"{sum(sum(facts) / len(facts) for facts in per_question) / len(per_question):.0%}"


def first_fact_rank(found: Found) -> int | None:
    return min((rank for rank in found.ranked if rank is not None), default=None)


def ranking(found: list[Found]) -> list[str]:
    """hit@k for each cut, then MRR."""
    if not found:
        return ["-"] * (len(CUTS) + 1)
    firsts = [first_fact_rank(f) for f in found]
    cells = [f"{sum(r is not None and r <= k for r in firsts) / len(firsts):.0%}" for k in CUTS]
    return [*cells, f"{sum(1 / r for r in firsts if r is not None) / len(firsts):.2f}"]


def report(found: list[Found]) -> str:
    heads = [f"recall@{k}" for k in CUTS] + ["given", "no whole PDF"]
    lines = [f"{'':<12} {'questions':>9} " + " ".join(f"{head:>12}" for head in heads)]
    for name in (*GROUPS, "all"):
        group = [f for f in found if name in (f.group, "all")]
        cells = [share([[r is not None and r <= k for r in f.ranked] for f in group]) for k in CUTS]
        cells += [share([f.given for f in group]), share([f.given_without_whole for f in group])]
        lines.append(f"{name:<12} {len(group):>9} " + " ".join(f"{cell:>12}" for cell in cells))
    lines.append(f"\n{'':<12} " + " ".join(f"{head:>9}" for head in [f"hit@{k}" for k in CUTS] + ["MRR"]))
    for name in (*GROUPS, "all"):
        cells = ranking([f for f in found if name in (f.group, "all")])
        lines.append(f"{name:<12} " + " ".join(f"{cell:>9}" for cell in cells))
    times = [f.ms for f in found]
    lines.append("\nSearch time, ms: " + ", ".join(f"p{p} {percentile(times, p / 100)}" for p in (50, 95, 99)))
    missed = [f for f in found if not all(f.given)]
    lines.append(f"\nThe model does not get every fact ({len(missed)}):")
    lines += [f"  #{f.number} {sum(f.given)}/{len(f.given)} {f.question}" for f in missed]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Count how often search brings the passages the truth test needs.")
    parser.add_argument("--email", required=True, help="the account on the _eval database that holds the notes and PDFs")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--passages", type=Path, default=PASSAGES)
    args = parser.parse_args(argv)
    args.questions, args.passages = in_eval(args.questions), in_eval(args.passages)
    require_eval_database(reader=True)
    user_id = terminal_user(args.email, "--email")
    embed_model = require_env("EMBED_MODEL")
    questions = load_questions(args.questions)
    marked = load_marked(args.passages, questions)
    setup: dict[str, Any] = run_record([args.questions, args.passages])
    titles = {document.id: document.title for document in list_documents(user_id)}
    known = known_body_parts(user_id)
    found = []
    ranked_chunks(questions[0].q, embed_model, user_id)  # loads the models, so the first time is not counted
    for mark in marked:
        question = questions[mark.number - 1]
        asked = f"{question.q} {question.then}" if question.then else question.q
        found.append(measure(mark, asked, embed_model, user_id, titles, known))
        print(f"#{mark.number} done", flush=True)
    path = RESULTS_DIR / f"search-{datetime.now(UTC):%Y-%m-%dT%H-%M-%S}.json"
    path.write_text(json.dumps({"setup": setup, "found": [f.model_dump() for f in found]}, indent=2) + "\n", encoding="utf-8")
    print(f"\n{report(found)}\n\nSaved to {path}")


if __name__ == "__main__":
    main()

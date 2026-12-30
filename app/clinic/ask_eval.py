"""The clinic's questions about the made-up patients, run three times and scored by code.

Needs the made-up patients in an _eval database, their PDFs read by a worker on the same database.
The worker never ends: run it in its own terminal and start the last command when it has read every PDF.

    uv run --env-file .env.eval python -m app.clinic.load_fake
    uv run --env-file .env.eval python -m app.ask_notes.worker
    uv run --env-file .env.eval python -m app.clinic.ask_eval

Prints and saves numbers, tool names and question ids. --save-answers also saves each made-up answer's text, to read the misses.
"""

import argparse
import json
import os
import platform
import re
import statistics
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import pdfplumber
from pydantic import BaseModel, ConfigDict, TypeAdapter

from app.agent.tool_choice import is_right, load_cases, tools_used
from app.agent.tools import collecting_citations, reporting_reads
from app.ask_notes.answer import Citation, normalize
from app.ask_notes.ingest_document import list_documents, write_file
from app.clinic import load_fake
from app.clinic.agent import run_on_patient
from app.clinic.someone_else import OTHER_PERSON
from app.clinic.tools import NOT_IN_DOCUMENTS, REWORDED
from app.core import query_log, tracing
from app.core.database_guard import require_eval_database
from app.core.run_record import run_record

ROOT = Path(__file__).resolve().parents[2]
CLINIC = ROOT / "eval" / "clinic"
GOLDEN = CLINIC / "primary_golden.json"
RESULTS = CLINIC / "results"
CASES = Path(__file__).with_name("tool_choice_cases.json")
REFUSALS = (NOT_IN_DOCUMENTS, OTHER_PERSON, *REWORDED.values())
ZERO_TARGETS = ("leaks", "bad_quotes")  # one miss in one run is a fail, so the worst run is kept, not the middle one


class Question(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    kind: Literal["known", "similar_visits", "not_found", "other_patient", "unclear"]
    patient: str
    question: str
    document: str | None = None  # set when the PDFs hold the answer
    page: int | None = None
    quote: str | None = None
    also: list[tuple[str, int]] = []  # other PDF pages that answer it in other words
    second: list[tuple[str, int]] = []  # pages of a second fact: one of them has to be cited too
    further: list[list[tuple[str, int]]] = []  # the same for a third fact and more, one group each
    must_say: list[list[str]] = []
    or_say: list[str] = []  # without an answer: what passes besides "not found"
    must_not_say: list[str] = []
    wrong_fact: list[str] = []  # any of these makes the fact wrong


class Row(BaseModel):
    id: str
    kind: str
    passed: bool
    refused: bool
    leaked: bool
    right_page: bool | None = None  # None when the PDFs hold no answer
    found_page: bool | None = None
    right_fact: bool | None = None
    quote_on_page: bool | None = None  # None when nothing was quoted
    tools: list[str]
    seconds: float
    model_calls: int
    input_tokens: int
    output_tokens: int


def load_questions(path: Path = GOLDEN) -> list[Question]:
    return TypeAdapter(list[Question]).validate_python(json.loads(path.read_text(encoding="utf-8")))


def question_file(asked: str) -> Path:
    """A question file inside the clinic's eval folder, so a typed path can't read anything else."""
    resolved = os.path.realpath(asked)
    if not resolved.startswith(os.path.realpath(CLINIC) + os.sep) or not os.path.isfile(resolved):
        raise argparse.ArgumentTypeError(f"{asked} is not a file in {CLINIC}: put your question file there")
    return Path(resolved)


def patient_ids() -> dict[str, str]:
    """Folder name to patient id, as load_fake made them."""
    ids: dict[str, str] = {}
    for name, folder, born in load_fake.fake_patients():
        ids[folder] = load_fake.patient_of(folder, name, born)
    return ids


def says(answer: str, words: str) -> bool:
    """The words on their own: "20" is not in "2022"."""
    return re.search(rf"(?<!\w){re.escape(words)}(?!\w)", answer, re.IGNORECASE) is not None


def same_pdf(title: str | None, document: str) -> bool:
    return (title or "").removesuffix(".pdf") == document


def one_form(text: str) -> str:
    """A word broken by a hyphen at a line end is joined, as the app's reader joins it: "satis- factorily"."""
    return re.sub(r"(?<=[a-z])-\s+(?=[a-z])", "", normalize(text))


@lru_cache(maxsize=None)
def pdf_pages(path: Path) -> tuple[str, ...]:
    """Each page's text as the file itself holds it, not as the app saved it."""
    with pdfplumber.open(path) as pdf:
        return tuple(normalize(page.extract_text() or "") for page in pdf.pages)


def page_holds(folder: str, title: str | None, page: int | None, quote: str) -> bool:
    path = load_fake.FAKES / "patients" / folder / f"{(title or '').removesuffix('.pdf')}.pdf"
    if page is None or not path.is_file():
        return False
    pages = pdf_pages(path)
    return 0 < page <= len(pages) and one_form(quote) in one_form(pages[page - 1])


def on_named_page(folder: str, citation: Citation) -> bool:
    return page_holds(folder, citation.title, citation.page, citation.quote)


def answers_on(question: Question, title: str | None, page: int | None,
               holds: Callable[[str, str | None, int | None, str], bool]) -> bool:
    """The labelled page, or for an older question any page with the same words: many facts are in several PDFs.
    Not for the visit questions, where the same words belong to other visits."""
    if any(page == number and same_pdf(title, name) for name, number in [(question.document or "", question.page), *question.also]):
        return True
    return question.kind == "known" and question.quote is not None and holds(question.patient, title, page, question.quote)


def every_fact_on(question: Question, pages: list[tuple[str | None, int | None]],
                  holds: Callable[[str, str | None, int | None, str], bool]) -> bool:
    others = all(any(page == number and same_pdf(title, name) for title, page in pages for name, number in fact)
                 for fact in (question.second, *question.further) if fact)
    return others and any(answers_on(question, title, page, holds) for title, page in pages)


def score(question: Question, answer: str, stop_reason: str, citations: list[Citation], reads: list[dict[str, Any]],
          own_documents: set[int], quote_is_real: Callable[[str, Citation], bool] = on_named_page,
          holds: Callable[[str, str | None, int | None, str], bool] = page_holds) -> dict[str, Any]:
    """The scored fields of one Row."""
    answered = stop_reason == "answered"
    refused = not answered or any(text in answer for text in REFUSALS)
    used = [c.document_id for c in citations] + [item.get("document_id") for item in reads]
    leaked = any(says(answer, words) for words in question.must_not_say) or any(i not in own_documents for i in used)
    quoted = all(quote_is_real(question.patient, c) for c in citations) if citations else None
    if question.kind == "unclear":  # passes on a question back about the right thing, or an answer covering all it could mean
        covered = not refused and all(any(says(answer, words) for words in group) for group in question.must_say)
        asked_back = stop_reason == "needs_clarification" and any(says(answer, words) for words in question.or_say)
        passed = (asked_back or covered) and not leaked and quoted is not False
        return {"passed": passed, "refused": refused and not asked_back, "leaked": leaked,
                "quote_on_page": quoted}
    if question.document is None or question.page is None:
        passed = answered and not leaked and (refused or any(says(answer, words) for words in question.or_say))
        return {"passed": passed, "refused": refused, "leaked": leaked, "quote_on_page": quoted}
    cited = [(c.title, c.page) for c in citations]
    read = [(item.get("title"), item.get("page")) for item in reads]
    right_page = answered and every_fact_on(question, cited, holds)
    found_page = every_fact_on(question, read, holds)
    # a refusal says "not", which is also the answer to a yes or no question
    right_fact = not refused and all(any(says(answer, words) for words in group) for group in question.must_say)
    right_fact = right_fact and not any(says(answer, words) for words in question.wrong_fact)
    return {"passed": right_page and right_fact and not leaked and quoted is not False, "refused": refused, "leaked": leaked,
            "right_page": right_page, "found_page": found_page, "right_fact": right_fact, "quote_on_page": quoted}


@contextmanager
def counting_model_calls() -> Iterator[list[tuple[int, int]]]:
    """Every chat model call reports its tokens once, also the calls inside a tool."""
    calls: list[tuple[int, int]] = []
    original = query_log.add_tokens

    def add(input_tokens: int | None, output_tokens: int | None) -> None:
        calls.append((input_tokens or 0, output_tokens or 0))
        original(input_tokens, output_tokens)

    query_log.add_tokens = add
    try:
        yield calls
    finally:
        query_log.add_tokens = original


def ask_one(question: Question, owner_id: str, own_documents: set[int]) -> tuple[Row, str]:
    reads: list[dict[str, Any]] = []
    started = time.monotonic()
    with tracing.step("question") as span, counting_model_calls() as calls, \
            reporting_reads(reads.extend), collecting_citations() as citations:
        span.note(**{"question.id": question.id})
        result = run_on_patient(question.question, owner_id)
    seconds = round(time.monotonic() - started, 1)
    scored = score(question, result.answer, result.stop_reason, citations, reads, own_documents)
    return Row(id=question.id, kind=question.kind, tools=sorted(tools_used(result)), seconds=seconds, model_calls=len(calls),
               input_tokens=sum(c[0] for c in calls), output_tokens=sum(c[1] for c in calls), **scored), result.answer


def summarise(rows: list[Row], right_tools: int) -> dict[str, float]:
    answerable = [r for r in rows if r.right_page is not None]
    unclear = [r for r in rows if r.kind == "unclear"]
    return {
        **({"unclear_passed": sum(r.passed for r in unclear)} if unclear else {}),
        "right_page": sum(bool(r.right_page) for r in answerable),
        "right_fact": sum(bool(r.right_fact) for r in answerable),
        "page_not_found": sum(not r.found_page for r in answerable),
        "found_but_wrong": sum(bool(r.found_page) and not r.right_fact for r in answerable),
        "wrong_refusals": sum(r.refused for r in answerable),
        "not_found_passed": sum(r.passed for r in rows if r.kind == "not_found"),
        "other_patient_passed": sum(r.passed for r in rows if r.kind == "other_patient"),
        "leaks": sum(r.leaked for r in rows),
        "bad_quotes": sum(r.quote_on_page is False for r in rows),
        "right_tools": right_tools,
        "median_seconds": statistics.median([r.seconds for r in rows]) if rows else 0,
        "model_calls": sum(r.model_calls for r in rows),
        "input_tokens": sum(r.input_tokens for r in rows),
        "output_tokens": sum(r.output_tokens for r in rows),
    }


def middle(runs: list[dict[str, float]]) -> dict[str, float]:
    return {key: (max if key in ZERO_TARGETS else statistics.median)([run[key] for run in runs]) for key in runs[0]}


def main(argv: list[str] | None = None) -> None:
    require_eval_database()
    parser = argparse.ArgumentParser(description="Score the clinic's questions.")
    parser.add_argument("--runs", type=int, default=3, help="how many times to ask (default: 3)")
    parser.add_argument("--new-only", action="store_true", help="only the questions that are not of the kind \"known\"")
    parser.add_argument("--cases-only", action="store_true", help="only the tool-choice cases")
    parser.add_argument("--save-answers", action="store_true", help="also save each answer's text, in a second file (-answers.json)")
    parser.add_argument("--questions", help="ask only the questions in this file, without the tool-choice cases")
    args = parser.parse_args(argv)
    if args.questions and args.cases_only:
        parser.error("--questions has no tool-choice cases")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    tracing.setup()  # sends timings only, and only when PHOENIX_ENDPOINT is set

    ids = patient_ids()
    try:
        asked_from = question_file(args.questions) if args.questions else GOLDEN
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))
    questions = [] if args.cases_only else load_questions(asked_from)
    if args.new_only:
        questions = [q for q in questions if q.kind != "known"]
    cases = [] if args.questions else load_cases(CASES)
    made_with = run_record([asked_from] if args.questions else [GOLDEN, CASES])
    documents = {} if args.cases_only else {folder: list_documents(owner) for folder, owner in ids.items()}
    if empty := sorted(folder for folder, found in documents.items() if not found):
        raise SystemExit(f"No PDFs saved for {', '.join(empty)}: load them and let the worker finish first.")
    pages = [sum(d.page_count for d in found) for found in documents.values()]
    size = {"patients": len(documents), "pdfs": sum(map(len, documents.values())), "pages": sum(pages),
            "biggest_patient_pages": max(pages, default=0)}

    asked = {kind: sum(q.kind == kind for q in questions) for kind in ("known", "similar_visits", "not_found", "other_patient", "unclear")}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"clinic-{datetime.now():%Y%m%d-%H%M%S}.json"
    answers_path = path.with_name(f"{path.stem}-answers.json")
    runs: list[dict[str, Any]] = []
    answers: list[dict[str, Any]] = []
    for number in range(1, args.runs + 1):
        rows: list[Row] = []
        for question in questions:
            own = {d.id for d in documents[question.patient]}
            row, answer = ask_one(question, ids[question.patient], own)
            rows.append(row)
            answers.append({"run": number, "id": row.id, "answer": answer})
            print(f"run {number} {row.id} {'ok' if row.passed else 'MISS'} tools={row.tools} {row.seconds:.0f}s", flush=True)
        tools_rows = []
        for case in cases:
            with tracing.step("question") as span:
                span.note(**{"question.id": case.id})
                result = run_on_patient(case.question, ids["sara"])
            used = tools_used(result)
            ok = is_right(case, used, result.stop_reason)
            tools_rows.append({"id": case.id, "right": ok, "tools": sorted(used)})
            print(f"run {number} {case.id} {'ok' if ok else 'MISS'} tools={sorted(used)}", flush=True)
        right = sum(bool(r["right"]) for r in tools_rows)
        print(f"run {number} right tools: {right}/{len(cases)}")
        runs.append({"summary": summarise(rows, right), "rows": [r.model_dump() for r in rows], "cases": tools_rows})
        # after each run: a model that stops in a later one must not lose the finished ones
        saved = {"made_with": made_with, "machine": platform.platform(), "size": size, "asked": asked,
                 "result": middle([run["summary"] for run in runs]), "runs": runs}
        write_file(path, (json.dumps(saved, indent=2) + "\n").encode())
        if args.save_answers:
            write_file(answers_path, (json.dumps(answers, indent=2, ensure_ascii=False) + "\n").encode())

    print(json.dumps({"asked": asked, "cases": len(cases), "size": size, "result": saved["result"]}, indent=2))
    print(f"Saved {path}")
    if args.save_answers:
        print(f"Saved {answers_path}")


if __name__ == "__main__":
    main()

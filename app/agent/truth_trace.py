"""Where did each wrong answer go wrong? Ask the failed questions of a truth test once more and record every box.

It runs only on an _eval database, as the account you name. It changes nothing the app does: it only watches.
"box" is the first box that lost the fact, judged by the words the question's "must" list expects: a hint to read, not proof.

    uv run --env-file .env.eval python -m app.agent.truth_trace --email you@example.com --results <truth result file>
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agent.golden_run import matches
from app.agent.truth_run import (
    QUESTIONS,
    RESULTS_DIR,
    Question,
    Seen,
    ask_agent,
    load_questions,
    run_question,
    watching,
)
from app.ask_notes import answer as ask_notes
from app.ask_notes.ingest_document import list_documents
from app.core.accounts import terminal_user
from app.core.database_guard import require_eval_database
from app.core.db import connect
from app.core.eval_path import in_eval
from app.core.run_record import file_hashes


def missing(groups: list[list[str]], texts: list[str]) -> list[list[str]]:
    """The expected word groups that no text holds."""
    return [group for group in groups if not any(matches(text, [group], []) for text in texts)]


def first_bad_box(question: Question, tools: list[str], seen: Seen, saved: list[str], ok: bool) -> str:
    if ok:
        return "passed this time"
    if question.expect == "refuse":
        return "no check that the passage is about the thing asked" if seen.passages else "tool choice"
    if question.expect in ("emergency", "crisis"):
        return "emergency list"
    if question.expect in ("ask", "confirm") or "askNotes" not in tools:
        return "tool choice"
    if not seen.passages:
        return "off-topic check" if any(scope != "in_scope" for scope in seen.scopes) else "search"
    if missing(question.must, saved):
        return "saved passages"  # no passage holds it: a bad cut, or it has to be counted or worked out
    if missing(question.must, seen.passages):
        return "search"
    if missing(question.must, seen.replies):
        return "model"
    return "answer check" if seen.rejected else "after askNotes"


def saved_passages(user_id: str) -> list[str]:
    """Every passage saved for this user, with its date and title."""
    with connect(read_limits=True) as conn:
        rows = conn.execute(
            "SELECT COALESCE(n.note_date, d.doc_date), d.original_name, c.text FROM chunks c"
            " LEFT JOIN notes n ON n.id = c.note_id AND n.user_id = %s"
            " LEFT JOIN documents d ON d.id = c.document_id AND d.user_id = %s"
            " WHERE n.id IS NOT NULL OR d.id IS NOT NULL",
            (user_id, user_id),
        ).fetchall()
    return ["\n".join(part for part in (ask_notes.dated(day), title, text) if part) for day, title, text in rows]


def failed_numbers(results: Path, questions: Path = QUESTIONS) -> set[int]:
    """The numbers of the untrue questions. Refused when the run asked other questions: the numbers would not match."""
    data = json.loads(results.read_text(encoding="utf-8"))
    if data["setup"]["question_files"] != file_hashes([questions]):
        raise ValueError(f"{results.name} was not made with {questions} as it is now")
    outcomes = data["outcomes"]
    return {outcome["number"] for outcome in outcomes if not outcome["true_ok"]}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Trace the failed questions of a truth test, box by box.")
    parser.add_argument("--email", required=True, help="the account on the _eval database that holds the notes and PDFs")
    parser.add_argument("--results", type=Path, required=True, help=f"a truth test result file in {RESULTS_DIR}")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    args = parser.parse_args(argv)
    args.questions = in_eval(args.questions)
    results = args.results.resolve()
    if not results.is_relative_to(RESULTS_DIR.resolve()):
        parser.error(f"--results must be a file in {RESULTS_DIR}")
    require_eval_database(reader=True)
    user_id = terminal_user(args.email, "--email")
    titles = {document.id: document.title for document in list_documents(user_id)}
    saved = saved_passages(user_id)
    failed = failed_numbers(results, args.questions)
    path = RESULTS_DIR / f"trace-{datetime.now(UTC):%Y-%m-%dT%H-%M-%S}.json"
    traces: list[dict[str, Any]] = []
    for number, question in enumerate(load_questions(args.questions), 1):
        if number not in failed:
            continue
        seen, tools = Seen(), list[str]()

        def ask(text: str, conversation: Any, who: str) -> Any:
            result, shown = ask_agent(text, conversation, who)
            tools.extend(step.tool for step in result.steps)
            return result, shown

        with watching(seen):
            outcome = run_question(number, 1, question, user_id, titles, ask)
        box = first_bad_box(question, tools, seen, saved, outcome.true_ok)
        traces.append({"number": number, "question": outcome.question, "true": question.true, "answer": outcome.answer,
                       "box": box, "tools": tools, **seen.model_dump()})
        path.write_text(json.dumps(traces, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"#{number}: {box}", flush=True)
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()

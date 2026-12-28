"""Do the right passages of the story questions reach the model? Search only: no answer is written.

A question counts when each fact it needs is in a passage, of one of the fact's documents, that the search would give the model.
With --results, each question is searched with the words the agent searched with in that truth test. A question the
agent did not search, or the file does not hold, is listed apart and counts as neither reached nor missed.

    uv run --env-file .env.eval python -m app.agent.story_search --email you@example.com --results <file>
"""

import argparse
import json
import statistics
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.agent.database import known_body_parts
from app.agent.search_run import Marked, Passage, load_marked
from app.agent.tools import parts_named
from app.agent.truth_run import Question, load_questions
from app.ask_notes import answer as ask_notes
from app.ask_notes.retrieve import RetrievedChunk
from app.core.accounts import terminal_user
from app.core.database_guard import require_eval_database
from app.core.env import require_env
from app.core.eval_path import in_eval
from app.core.search_filters import SearchFilters

SET = Path("eval/truth/story")
Search = Callable[[str, int], list[RetrievedChunk]]


class Recorded(BaseModel):
    searched: list[str]
    opening_searches: int | None = None


class Replayed(BaseModel):
    number: int
    run: int
    seen: Recorded


class Setup(BaseModel):
    question_files: dict[str, str]


class Results(BaseModel):
    setup: Setup
    outcomes: list[Replayed]


def load_results(path: Path) -> dict[int, Recorded]:
    """The first run of each question, from a truth test over the story questions only."""
    results = Results.model_validate_json(path.read_text(encoding="utf-8"))
    asked = (SET / "golden-v2.json").as_posix()
    if list(results.setup.question_files) != [asked]:
        raise SystemExit(f"{path} is not a truth test of {asked}: its numbers name other questions")
    return {o.number: o.seen for o in results.outcomes if o.run == 1}


def plain(text: str) -> str:
    return " ".join(text.split()).lower()


def reaches(groups: list[list[Passage]], found: list[RetrievedChunk]) -> bool:
    """Every group needs one of its sources' words in a passage of that document."""
    given = [((c.title or "").removesuffix(".pdf"), plain(f"{c.section_title or ''} {c.text}")) for c in found]
    return all(
        any(title == fact.source.removesuffix(".pdf") and plain(fact.text) in text
            for fact in group for title, text in given)
        for group in groups
    )


def searched_words(question: Question, recorded: Recorded | None) -> list[str]:
    """Every search of both turns. Empty: the agent did not search the question, or its follow-up."""
    if recorded is None:
        return [question.q, question.then] if question.then else [question.q]
    if question.then:
        # A file without the count: fewer than two searches means one turn made none
        opening = recorded.opening_searches
        if len(recorded.searched) < 2 if opening is None else len(recorded.searched) <= opening:
            return []
    return recorded.searched


def measure(needed: list[Marked], questions: list[Question], results: dict[int, Recorded] | None,
            keep: int, search: Search) -> dict[str, Any]:
    missed: list[int] = []
    not_searched: list[int] = []
    not_in_results: list[int] = []
    sizes: list[int] = []
    for item in needed:
        number = item.number
        if results is not None and number not in results:
            not_in_results.append(number)
            continue
        words = searched_words(questions[number - 1], None if results is None else results[number])
        if not words:
            not_searched.append(number)
            continue
        found = [c for text in words for c in search(text, keep)]
        sizes.append(sum(len(c.text) for c in found))
        if not reaches(item.facts, found):
            missed.append(number)
    return {"keep": keep, "reached": len(sizes) - len(missed), "of": len(needed), "missed": missed,
            "not_searched": not_searched, "not_in_results": not_in_results,
            "median_chars": int(statistics.median(sizes)) if sizes else 0}


def as_the_agent(model: str, user_id: str) -> Search:
    """The search askNotes runs: a question naming a body part keeps the passages about it."""
    known = known_body_parts(user_id)

    def search(words: str, keep: int) -> list[RetrievedChunk]:
        found = ask_notes.search_chunks(words, model, None, keep, user_id)
        parts = parts_named(words, known)
        if not parts:
            return found
        return ask_notes.only_about(
            parts, found,
            lambda part: ask_notes.search_chunks(words, model, SearchFilters(body_part=part), keep, user_id), keep,
        )

    return search


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Count the story questions whose right passages reach the model.")
    parser.add_argument("--email", required=True, help="the account on the _eval database that holds the PDFs")
    parser.add_argument("--keep", default="5,8,12", help="how many passages the search keeps, comma separated")
    parser.add_argument("--results", type=Path, help="a truth test result file, for the words the agent searched with")
    args = parser.parse_args(argv)
    require_eval_database(reader=True)
    user_id, model = terminal_user(args.email, "--email"), require_env("EMBED_MODEL")
    questions = load_questions(SET / "golden-v2.json")
    needed = load_marked(SET / "passages.json", questions)
    results = load_results(in_eval(args.results)) if args.results else None
    search = as_the_agent(model, user_id)
    for keep in (int(n) for n in args.keep.split(",")):
        print(json.dumps(measure(needed, questions, results, keep, search)), flush=True)


if __name__ == "__main__":
    main()

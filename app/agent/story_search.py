"""Do the right passages of the story questions reach the model? Search only: no answer is written.

A question counts when each fact it needs is in a passage, of one of the fact's documents, that the search would give the model.
With --results, each question is searched with the words the agent searched with in that truth test.

    uv run --env-file .env.eval python -m app.agent.story_search --email you@example.com --results <file>
"""

import argparse
import json
import statistics
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.agent.database import known_body_parts
from app.agent.tools import parts_named
from app.ask_notes import answer as ask_notes
from app.ask_notes.retrieve import RetrievedChunk
from app.core.accounts import terminal_user
from app.core.database_guard import require_eval_database
from app.core.env import require_env
from app.core.eval_path import in_eval
from app.core.search_filters import SearchFilters

SET = Path("eval/truth/story")
Search = Callable[[str, int], list[RetrievedChunk]]


def plain(text: str) -> str:
    return " ".join(text.split()).lower()


def reaches(groups: list[list[dict[str, str]]], found: list[RetrievedChunk]) -> bool:
    """Every group needs one of its sources' words in a passage of that document."""
    given = [((c.title or "").removesuffix(".pdf"), plain(f"{c.section_title or ''} {c.text}")) for c in found]
    return all(
        any(title == fact["source"].removesuffix(".pdf") and plain(fact["text"]) in text
            for fact in group for title, text in given)
        for group in groups
    )


def searched_words(question: dict[str, Any], results: list[dict[str, Any]], number: int) -> list[str]:
    """A follow-up's facts belong to its last search; a split question's to all of them."""
    searched: list[str] = next((o["seen"]["searched"] for o in results if o["number"] == number and o["run"] == 1), [])
    if question.get("then"):
        return searched[-1:] or [question["then"]]
    return searched or [question["q"]]


def measure(needed: list[dict[str, Any]], questions: list[dict[str, Any]], results: list[dict[str, Any]],
            keep: int, search: Search) -> dict[str, Any]:
    missed, sizes = [], []
    for item in needed:
        number = item["number"]
        found = [c for words in searched_words(questions[number - 1], results, number) for c in search(words, keep)]
        sizes.append(sum(len(c.text) for c in found))
        if not reaches(item["facts"], found):
            missed.append(number)
    return {"keep": keep, "reached": len(needed) - len(missed), "of": len(needed), "missed": missed,
            "median_chars": int(statistics.median(sizes))}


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
    questions = json.loads((SET / "golden-v2.json").read_text(encoding="utf-8"))
    needed = json.loads((SET / "passages.json").read_text(encoding="utf-8"))
    results = json.loads(in_eval(args.results).read_text(encoding="utf-8"))["outcomes"] if args.results else []
    search = as_the_agent(model, user_id)
    for keep in (int(n) for n in args.keep.split(",")):
        print(json.dumps(measure(needed, questions, results, keep, search)), flush=True)


if __name__ == "__main__":
    main()

"""Measure what joining short chunks does to text that loses its meaning when cut (eval/context/VERSION.md).

Unless --answers is given, no answer is written, so a score only moves with the cutting and the search:
- together: the pieces a question needs are in one chunk (cutting alone).
- reaches: every needed piece is in what the search would give the model.
- right (--answers): the model, given those passages, answers with the words the question must have. Read the misses by hand.
"joined" is what the upload does; "baseline" leaves the joining out. The PDFs go through the real upload as a throwaway user
on the _eval database.

    uv run --env-file .env.eval python -m app.ask_notes.evaluation.context_search --half dev --answers
"""

import argparse
import json
import os
import re
import statistics
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from app.ask_notes import answer as ask_notes
from app.ask_notes import ingest_document as ingest
from app.ask_notes.evaluation.pdf_search import delete_leftovers
from app.ask_notes.pdf_chunker import PdfChunk, join_small_chunks
from app.ask_notes.pdf_fields import DocumentFields, FieldsFailed, fields_of
from app.ask_notes.retrieve import RetrievedChunk
from app.core.database_guard import require_eval_database
from app.core.db import connect
from app.core.env import require_env
from app.core.model_call import ModelUnavailableError

SET = Path("eval/context")
RESULTS = SET / "results"
PREFIX = "eval-context"
VARIANTS = ("baseline", "joined")
TOP_K = 5
LETTERHEAD_CHARS = 200
SENTENCE_END = re.compile(r"[.!?](\s|$)")
def is_filler(section: str | None, text: str) -> bool:
    """A patient block, a sign-off, or a short letterhead: nothing a question could be answered from."""
    if text.startswith(("Patient:", "Yours sincerely", "Signed:")):
        return True
    return section is None and len(text) < LETTERHEAD_CHARS and not SENTENCE_END.search(text)


def pieces_of(document_id: int, user_id: str, embed_model: str) -> dict[int, str]:
    with connect(read_limits=True) as conn:
        rows = conn.execute(
            "SELECT c.position, c.section_title, c.text FROM chunks c JOIN documents d ON d.id = c.document_id"
            " WHERE d.user_id = %s AND d.id = %s AND c.embed_model = %s", (user_id, document_id, embed_model),
        ).fetchall()
    return {int(position): f"{title}\n{text}" if title else str(text) for position, title, text in rows}


@contextmanager
def patched(owner: Any, name: str, value: Any) -> Iterator[None]:
    original = getattr(owner, name)
    setattr(owner, name, value)
    try:
        yield
    finally:
        setattr(owner, name, original)


def plain(text: str) -> str:
    return " ".join(text.split()).lower()


def holds_all(passages: list[str], facts: list[str]) -> bool:
    given = plain(" ".join(passages))
    return all(plain(fact) in given for fact in facts)


def in_one_piece(pieces: list[str], facts: list[str]) -> bool:
    return any(holds_all([piece], facts) for piece in pieces)


def is_right(answer: str, must: list[list[str]]) -> bool:
    """Every group has one of its words in the answer."""
    return all(any(plain(word) in plain(answer) for word in group) for group in must)


def read_fields(chunks: list[PdfChunk], name: str) -> DocumentFields:
    """A PDF the model cannot read the fields of is refused by the app. Here it is kept with none, so its text is still scored."""
    try:
        return fields_of(chunks)
    except FieldsFailed:
        print(f"NO FIELDS {name}: the app would refuse this PDF", flush=True)
        return DocumentFields.model_validate(dict.fromkeys(DocumentFields.model_fields))


def answered(question: str, found: list[RetrievedChunk], must: list[list[str]]) -> dict[str, Any]:
    """The answer and its score. A timeout is a wrong answer, as in the app, and doesn't stop the run."""
    if not found:  # as in the app: nothing found is refused without asking the model
        return {"right": False, "refused": True, "answer": ask_notes.NOT_FOUND, "timed_out": False}
    try:
        result = ask_notes.answer_from_chunks(question, found)
    except ModelUnavailableError:
        print(f"TIMEOUT {question}", flush=True)
        return {"right": False, "refused": False, "answer": "", "timed_out": True}
    right = not result.refused and is_right(result.answer, must)
    return {"right": right, "refused": result.refused, "answer": result.answer, "timed_out": False}


def remove(user_id: str) -> None:
    for document in ingest.list_documents(user_id):
        ingest.delete_document(document.id, user_id)


def run_variant(half: str, name: str, fields: dict[str, DocumentFields], answers: bool = False) -> list[dict[str, Any]]:
    embed_model = require_env("EMBED_MODEL")
    user = f"{PREFIX}-{os.getpid()}"
    questions = json.loads((SET / f"{half}.json").read_text(encoding="utf-8"))
    needed = json.loads((SET / f"{half}-passages.json").read_text(encoding="utf-8"))
    current = ""

    def same_fields(chunks: list[PdfChunk]) -> DocumentFields:
        if current not in fields:
            fields[current] = read_fields(chunks, current)
        return fields[current]

    remove(user)
    rows: list[dict[str, Any]] = []
    try:
        join = join_small_chunks if name == "joined" else lambda chunks, body_part: chunks
        with patched(ingest, "fields_of", same_fields), patched(ingest, "join_small_chunks", join):
            for path in sorted((SET / half).glob("*.pdf")):
                current = path.name
                ingest.ingest_document(path.read_bytes(), path.name, embed_model, user)
        stored = {d.title.removesuffix(".pdf"): list(pieces_of(d.id, user, embed_model).values()) for d in ingest.list_documents(user)}
        filler = {plain(text) for texts in stored.values() for text in texts if is_filler(None, text.split("\n", 1)[-1])}
        for question, need in zip(questions, needed, strict=True):
            facts = [piece["text"] for [piece] in need["facts"]]
            found = ask_notes.search_chunks(question["q"], embed_model, None, TOP_K, user)
            passages = [f"{c.section_title or ''} {c.text}" for c in found]
            rows.append({
                "kind": question["type"], "question": question["q"], "reaches": holds_all(passages, facts),
                "together": in_one_piece(stored[need["facts"][0][0]["source"]], facts),
                "chars": sum(len(c.text) for c in found), "passages": len(found),
                "filler": sum(plain(p) in filler for p in passages),
            })
            if answers:
                rows[-1].update(answered(question["q"], found, question["must"]))
    finally:
        remove(user)
    return rows


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    kinds = {
        kind: {"together": sum(r["together"] for r in rows if r["kind"] == kind),
               "reaches": sum(r["reaches"] for r in rows if r["kind"] == kind),
               "of": sum(r["kind"] == kind for r in rows)}
        for kind in dict.fromkeys(r["kind"] for r in rows)
    }
    total = {
        "together": sum(r["together"] for r in rows), "reaches": sum(r["reaches"] for r in rows), "of": len(rows),
        "median_chars": int(statistics.median(r["chars"] for r in rows)),
        "filler_share": round(sum(r["filler"] for r in rows) / max(1, sum(r["passages"] for r in rows)), 2), "kinds": kinds,
    }
    if "right" in rows[0]:
        total["timed_out"] = sum(r["timed_out"] for r in rows)
        total["right_when_reached"] = sum(r["right"] for r in rows if r["reaches"])
        total["right_when_not_reached"] = sum(r["right"] for r in rows if not r["reaches"])
    return total


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score lost context and filler with and without the joining.")
    parser.add_argument("--variants", default=",".join(VARIANTS), help="comma separated: baseline, joined")
    parser.add_argument("--half", choices=("dev", "locked"), default="dev")
    parser.add_argument("--answers", action="store_true", help="also have the model answer from the passages (slow)")
    args = parser.parse_args(argv)
    names = args.variants.split(",")
    if unknown := set(names) - set(VARIANTS):
        parser.error(f"unknown variant: {', '.join(sorted(unknown))}")
    require_eval_database(reader=True)
    # Never data/docs: deleting there could remove a file the journal also has.
    with tempfile.TemporaryDirectory() as folder, patched(ingest, "DOCS_DIR", Path(folder)):
        delete_leftovers(PREFIX)
        RESULTS.mkdir(parents=True, exist_ok=True)
        fields: dict[str, DocumentFields] = {}
        for name in names:
            rows = run_variant(args.half, name, fields, args.answers)
            total = summary(rows)
            path = RESULTS / f"{args.half}-{name}-{datetime.now():%Y%m%d-%H%M%S}.json"
            path.write_text(json.dumps({"variant": name, "summary": total, "rows": rows}, indent=1, ensure_ascii=False) + "\n",
                            encoding="utf-8")
            print(f"RESULT {name} {json.dumps(total)}", flush=True)


if __name__ == "__main__":
    main()

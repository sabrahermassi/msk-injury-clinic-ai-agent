"""The example questions about the made-up patients: was the right page cited, and which tools ran.

Needs the made-up patients in an _eval database, their PDFs read by a worker on the same database.
The worker never ends: run it in its own terminal and start the last command when it has read every PDF.

    uv run --env-file .env.eval python -m app.clinic.load_fake
    uv run --env-file .env.eval python -m app.ask_notes.worker
    uv run --env-file .env.eval python -m app.clinic.ask_eval

Prints numbers, tool names and question numbers only, never an answer or a document's text.
"""

import argparse
import json
import statistics
import time
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from app.agent.tool_choice import is_right, load_cases, tools_used
from app.agent.tools import collecting_citations
from app.ask_notes.answer import Citation
from app.clinic import load_fake
from app.clinic.agent import run_on_patient
from app.core.database_guard import require_eval_database

KNOWN = Path(__file__).resolve().parents[2] / "eval" / "clinic" / "known_answers.json"
CASES = Path(__file__).with_name("tool_choice_cases.json")


class Known(BaseModel):
    patient: str  # the folder of the made-up patient
    question: str
    answer: str
    document: str
    page: int
    quote: str


def patient_ids() -> dict[str, str]:
    """Folder name to patient id, as load_fake made them."""
    ids: dict[str, str] = {}
    for name, folder, born in load_fake.fake_patients():
        ids[folder] = load_fake.patient_of(folder, name, born)
    return ids


def cited(citations: list[Citation], document: str, page: int) -> bool:
    return any(found.page == page and (found.title or "").removesuffix(".pdf") == document for found in citations)


def main(argv: list[str] | None = None) -> None:
    require_eval_database()
    parser = argparse.ArgumentParser(description="Check the clinic's example questions.")
    parser.add_argument("--cases-only", action="store_true", help="only the tool-choice cases")
    args = parser.parse_args(argv)
    ids = patient_ids()
    if not args.cases_only:
        known = TypeAdapter(list[Known]).validate_python(json.loads(KNOWN.read_text(encoding="utf-8")))
        right, searched, seconds = 0, 0, []
        for number, item in enumerate(known, start=1):
            started = time.monotonic()
            with collecting_citations() as found:
                result = run_on_patient(item.question, ids[item.patient])
            seconds.append(time.monotonic() - started)
            hit = result.stop_reason == "answered" and cited(found, item.document, item.page)
            right += hit
            searched += "askDocuments" in tools_used(result)
            print(f"q{number} {'right page' if hit else 'MISS'} tools={sorted(tools_used(result))} {seconds[-1]:.0f}s")
        print(f"right page cited: {right}/{len(known)}, askDocuments used: {searched}/{len(known)}, "
              f"median {statistics.median(seconds):.0f}s")
    cases = load_cases(CASES)
    good = 0
    for case in cases:
        result = run_on_patient(case.question, ids["sara"])
        used = tools_used(result)
        ok = is_right(case, used, result.stop_reason)
        good += ok
        print(f"{case.id} {'ok' if ok else 'MISS'} tools={sorted(used)}")
    print(f"right tools: {good}/{len(cases)}")


if __name__ == "__main__":
    main()

"""Records the agent's real answers to the demo's ready-made questions, with its steps and PDFs, for the static demo.

Needs the made-up patients in an _eval database, their PDFs read (see app/clinic/ask_eval.py):

Maya is not one of load_fake's patients (the evals count those), so queue her PDFs first and let the worker read them:

    uv run --env-file .env.eval python -m app.clinic.record_demo --load-maya
    uv run --env-file .env.eval python -m app.ask_notes.worker
    uv run --env-file .env.eval python -m app.clinic.record_demo

Everything written goes online with the demo, so it reads made-up patients only.
"""

import argparse
import json
import re
import shutil
import tempfile
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from app.agent.router import as_text, done_event, for_trace
from app.ask_notes.ingest_document import list_documents, write_file
from app.clinic import ask, load_fake
from app.core.database_guard import require_eval_database
from app.core.env import require_env

ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = ROOT / "web" / "src" / "clinic" / "demoQuestions.ts"
OUT = ROOT / "web" / "demo-public" / "demo"
MAYA = ("Maya Thornfield", "maya", date(1994, 4, 9))  # eval/clinic/maya.py's patient: name, folder, date of birth


def recorded_patients() -> dict[str, tuple[str, str, date]]:
    """ "Name|born", as the page names a patient, to the name, folder and date of birth."""
    return {f"{name}|{born.isoformat()}": (folder, name, born) for name, folder, born in [*load_fake.fake_patients(), MAYA]}


def demo_questions(source: str) -> dict[str, list[str]]:
    """The page's own list, so the demo never offers a question with no recording: "Name|born" to its questions."""
    found = re.findall(r'"([^"\n]+\|\d{4}-\d\d-\d\d)": \[(.*?)\]', source, re.DOTALL)
    return {key: json.loads(f"[{body.strip().rstrip(',')}]") for key, body in found}


def record(question: str, owner_id: str) -> list[dict[str, Any]]:
    """The events the page would have received, each with the seconds since the question was asked."""
    events: list[dict[str, Any]] = []
    started = time.monotonic()

    def keep(event: Any) -> None:
        data = json.loads(as_text(event).removeprefix("data: "))
        events.append({"at": round(time.monotonic() - started, 2), "event": data})

    result = ask.runner(question, str(uuid.uuid4()), owner_id, "demo-recording")(lambda e: keep(for_trace(e)), threading.Event())
    keep(done_event(result, time.monotonic() - started))
    return events


def main(argv: list[str] | None = None) -> None:
    require_eval_database()
    parser = argparse.ArgumentParser(description="Record the demo's answers.")
    parser.add_argument("--load-maya", action="store_true", help="only queue Maya's PDFs for the worker")
    if parser.parse_args(argv).load_maya:
        queued, there = load_fake.load([MAYA], load_fake.FAKES / "patients", require_env("EMBED_MODEL"))
        print(f"Queued {queued} PDFs, {there} were there already.")
        return
    wanted = demo_questions(QUESTIONS.read_text(encoding="utf-8"))
    made_up = recorded_patients()
    (OUT / "files").mkdir(parents=True, exist_ok=True)
    # set aside until every answer is recorded: a failed run must not pair new PDFs with the old answers
    with tempfile.TemporaryDirectory() as staged:
        patients = record_patients(wanted, made_up, Path(staged))
        published = {file.name for file in Path(staged).iterdir()}
        for file in Path(staged).iterdir():
            shutil.move(file, OUT / "files" / file.name)
    write_file(OUT / "recording.json", json.dumps({"patients": patients}, ensure_ascii=False).encode())
    for old in (OUT / "files").glob("*.pdf"):
        if old.name not in published:
            old.unlink()  # from an earlier run: it would go online with the demo
    print(f"Saved {OUT / 'recording.json'}")


def record_patients(wanted: dict[str, list[str]], made_up: dict[str, tuple[str, str, date]], files: Path) -> list[dict[str, Any]]:
    """Each patient with their answers, and their PDFs copied into `files`."""
    patients = []
    for key, questions in wanted.items():
        folder, name, born = made_up[key]
        owner_id = load_fake.patient_of(folder, name, born)
        documents = list_documents(owner_id)
        if not documents:
            raise SystemExit(f"No PDFs saved for {folder}: load them and let the worker finish first.")
        for document in documents:
            shutil.copyfile(load_fake.FAKES / "patients" / folder / document.title, files / f"{document.id}.pdf")
        answers = {}
        for question in questions:
            answers[question] = record(question, owner_id)
            last = answers[question][-1]["event"]
            print(f"{folder}: {question}\n  {last['stop_reason']}, {last['seconds']:.0f}s\n  {last['answer']}", flush=True)
        patients.append({"id": folder, "name": name, "born": born.isoformat(),
                         "documents": [d.model_dump(mode="json") for d in documents], "answers": answers})
    return patients


if __name__ == "__main__":
    main()

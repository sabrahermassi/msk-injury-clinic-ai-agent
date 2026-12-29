"""The owner's command that loads the made-up patients and their PDFs: it queues them, and the worker reads them.

    python3 eval/clinic/make_pdfs.py
    uv run --env-file .env python -m app.clinic.load_fake

A patient's id comes from their folder, because two made-up patients share a name, and a PDF is found by its file name:
running it twice adds nothing. A rebuilt PDF keeps its name, so it is skipped too: remove the patient to load it.
"""

import hashlib
import importlib
import itertools
import sys
from datetime import date, datetime
from pathlib import Path

from app.ask_notes.ingest_document import list_documents
from app.ask_notes.jobs import list_jobs, submit
from app.ask_notes.pdf_check import PdfRefused
from app.clinic import manage
from app.core.audit import PATIENT_PREFIX
from app.core.db import connect
from app.core.env import require_env

FAKES = Path(__file__).parents[2] / "eval" / "clinic"
UNFINISHED = ("uploading", "waiting", "running")


def fake_patients() -> list[tuple[str, str, date]]:
    """Each made-up patient's name, the folder of their PDFs and their date of birth, as eval/clinic/make_pdfs.py writes them."""
    sys.path.insert(0, str(FAKES))  # its files import each other by name
    try:
        sara, roster = importlib.import_module("sara"), importlib.import_module("roster")
    finally:
        sys.path.remove(str(FAKES))
    found = [(sara.SARA["name"], "sara", sara.SARA["born"])]
    found += [(patient.name, patient.folder, patient.born) for patient in roster.PATIENTS]
    return [(name, folder, datetime.strptime(born, "%d %B %Y").date()) for name, folder, born in found]


def patient_of(folder: str, name: str, born: date) -> str:
    """The made-up patient of this folder, added if missing. A removed one's id is never used again, so the next is."""
    for turn in itertools.count():
        patient_id = PATIENT_PREFIX + hashlib.sha256(f"made-up:{folder}:{turn}".encode()).hexdigest()[:24]
        with connect(with_vectors=False, read_limits=True) as conn:
            if conn.execute("SELECT 1 FROM patients WHERE id = %s", (patient_id,)).fetchone() is not None:
                manage.set_born(patient_id, born)  # loaded before the date was stored
                return patient_id
            if conn.execute("SELECT 1 FROM deleted_users WHERE id = %s", (patient_id,)).fetchone() is None:
                return manage.add_patient(name, patient_id, born)
    raise AssertionError("unreachable")


def load(patients: list[tuple[str, str, date]], folder: Path, embed_model: str) -> tuple[int, int]:
    """Add the missing patients and queue the PDFs they lack. How many were queued, and how many were there already."""
    files = [(sub, name, born, sorted((folder / sub).glob("*.pdf"))) for name, sub, born in patients]
    if not all(paths for *_, paths in files):
        raise manage.NotDone("Some patients have no PDFs. Build them first: python3 eval/clinic/make_pdfs.py")
    queued = there = 0
    for sub, name, born, paths in files:
        patient_id = patient_of(sub, name, born)
        titles = {document.title for document in list_documents(patient_id)}
        titles |= {job.title for job in list_jobs(patient_id) if job.state in UNFINISHED}
        for path in paths:
            if path.name in titles:
                there += 1
            elif isinstance(submit(path.read_bytes(), path.name, embed_model, patient_id), int):
                queued += 1
            else:
                there += 1
    return queued, there


def main() -> None:
    try:
        queued, there = load(fake_patients(), FAKES / "patients", require_env("EMBED_MODEL"))
    except (manage.NotDone, PdfRefused) as error:
        raise SystemExit(str(error)) from error
    print(f"Queued {queued} PDFs, {there} were there already. The worker reads them: uv run --env-file .env python -m app.ask_notes.worker")


if __name__ == "__main__":
    main()

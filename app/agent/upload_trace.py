"""Upload made-up PDFs, save made-up notes and record every step of each. They go under a user of its own and are deleted after.

It runs only on an _eval database. The models must be running.

    uv run --env-file .env.eval python -m app.agent.upload_trace [--pdfs eval/truth/story] [--notes 5]
"""

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.agent.truth_run import result_path
from app.ask_notes import ingest as notes
from app.ask_notes import ingest_document as ingest
from app.ask_notes.evaluation.pdf_search import delete_leftovers, running
from app.core.database_guard import require_eval_database
from app.core.db import connect
from app.core.env import require_env
from app.core.eval_path import in_eval
from app.core.run_record import run_record
from app.semantic_search.evaluation.extraction_benchmark import positive_int
from app.core.step_trace import NOTE_STEPS, UPLOAD_STEPS, as_text, recording

STORY = Path("eval/truth/story")
NOTES = Path("eval/redesign/notes/batch_01.json")  # made-up journal notes


def upload(path: Path, embed_model: str, user_id: str) -> tuple[dict[str, Any], int | None]:
    """One PDF's record, and the id of the saved document. A refused PDF is a record with its error, not a stop."""
    record: dict[str, Any] = {"file": path.name, "trace": []}
    with recording(UPLOAD_STEPS, record["trace"]):
        try:
            saved = ingest.ingest_document(path.read_bytes(), path.name, embed_model, user_id)
        except Exception as error:  # noqa: BLE001 - the trace of a failed upload is the point
            record["error"] = f"{type(error).__name__}: {error}"
            return record, None
    record.update(chunks=saved.chunks, blank_pages=saved.blank_pages)
    return record, saved.document.id


def save_note(note: dict[str, Any], embed_model: str, user_id: str) -> tuple[dict[str, Any], int | None]:
    """One note's record, and the id of the saved note. A failed save is a record with its error, not a stop."""
    record: dict[str, Any] = {"note": note["id"], "trace": []}
    with recording(NOTE_STEPS, record["trace"]):
        try:
            saved = notes.ingest_note(note["text"], embed_model, user_id)
        except Exception as error:  # noqa: BLE001 - the trace of a failed save is the point
            record["error"] = f"{type(error).__name__}: {error}"
            return record, None
    record["chunks"] = saved.chunks
    return record, saved.note_id


def delete_leftover_notes(prefix: str) -> None:
    """Delete the notes of earlier runs that died before their own clean-up. A run that is still going is kept."""
    with connect() as conn:
        for (user_id,) in conn.execute("SELECT DISTINCT user_id FROM notes WHERE user_id LIKE %s", (f"{prefix}-%",)).fetchall():
            pid = user_id.removeprefix(f"{prefix}-")
            if pid.isdigit() and (int(pid) == os.getpid() or not running(int(pid))):
                conn.execute("DELETE FROM notes WHERE user_id = %s", (user_id,))  # its chunks go with them


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Record every step of uploading each PDF and saving each note.")
    parser.add_argument("--pdfs", type=Path, default=STORY, help="a folder of made-up PDFs in eval/")
    parser.add_argument("--notes", type=positive_int, default=5, help="how many made-up notes to save")
    args = parser.parse_args(argv)
    if not args.pdfs.resolve().is_relative_to(Path("eval").resolve()):
        parser.error("--pdfs must be a folder in eval/: the trace keeps the text")
    require_eval_database(reader=True)
    embed_model = require_env("EMBED_MODEL")
    user_id = f"trace-upload-{os.getpid()}"  # synthetic, one per run: a run deletes only its own documents
    delete_leftovers("trace-upload")
    delete_leftover_notes("trace-upload")
    paths = sorted(args.pdfs.glob("*.pdf"))
    for path in paths:
        in_eval(path)  # a linked file can point outside eval/
    made_up = json.loads(NOTES.read_text(encoding="utf-8"))[: args.notes]
    setup = run_record([*paths, NOTES])
    out = result_path("upload-trace")
    uploads: list[dict[str, Any]] = []
    saved: list[int] = []
    note_records: list[dict[str, Any]] = []
    saved_notes: list[int] = []

    def write() -> None:
        data = {"setup": setup, "uploads": uploads, "notes": note_records}
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    original_dir = ingest.DOCS_DIR
    with tempfile.TemporaryDirectory() as folder:
        ingest.DOCS_DIR = Path(folder)  # never data/docs: deleting here could remove a file the journal also has
        try:
            try:
                for path in paths:
                    record, document_id = upload(path, embed_model, user_id)
                    if document_id is not None:
                        saved.append(document_id)
                    uploads.append(record)
                    write()
                    print(f"{path.name}: {record.get('error') or f'{record['chunks']} chunks'}", flush=True)
                for note in made_up:
                    record, note_id = save_note(note, embed_model, user_id)
                    if note_id is not None:
                        saved_notes.append(note_id)
                    note_records.append(record)
                    write()
                    print(f"{note['id']}: {record.get('error') or f'{record['chunks']} chunks'}", flush=True)
            finally:
                for note_id in saved_notes:
                    notes.delete_note(note_id, user_id)
                for document_id in saved:
                    ingest.delete_document(document_id, user_id)
        finally:
            ingest.DOCS_DIR = original_dir
    failed = [record for record in uploads + note_records if "error" in record]
    for record in failed:
        print(f"\n=== {record.get('file') or record['note']}\n{as_text(record['trace'])}")
    print(f"\n{len(uploads)} uploads, {len(note_records)} notes, {len(failed)} failed. Saved to {out}")


if __name__ == "__main__":
    main()

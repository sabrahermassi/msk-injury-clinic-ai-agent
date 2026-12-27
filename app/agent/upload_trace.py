"""Upload made-up PDFs and record every step of each upload. It saves them under a user of its own, in a temporary folder, and deletes them after.

It runs only on an _eval database. The models must be running.

    uv run --env-file .env.eval python -m app.agent.upload_trace [--pdfs eval/truth/story]
"""

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.agent.truth_run import result_path
from app.ask_notes import ingest_document as ingest
from app.ask_notes.evaluation.pdf_search import delete_leftovers
from app.core.database_guard import require_eval_database
from app.core.env import require_env
from app.core.eval_path import in_eval
from app.core.run_record import run_record
from app.core.step_trace import UPLOAD_STEPS, as_text, recording

STORY = Path("eval/truth/story")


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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Record every step of uploading each PDF.")
    parser.add_argument("--pdfs", type=Path, default=STORY, help="a folder of made-up PDFs in eval/")
    args = parser.parse_args(argv)
    if not args.pdfs.resolve().is_relative_to(Path("eval").resolve()):
        parser.error("--pdfs must be a folder in eval/: the trace keeps the text")
    require_eval_database(reader=True)
    embed_model = require_env("EMBED_MODEL")
    user_id = f"trace-upload-{os.getpid()}"  # synthetic, one per run: a run deletes only its own documents
    delete_leftovers("trace-upload")
    paths = sorted(args.pdfs.glob("*.pdf"))
    for path in paths:
        in_eval(path)  # a linked file can point outside eval/
    setup = run_record(paths)
    out = result_path("upload-trace")
    uploads: list[dict[str, Any]] = []
    saved: list[int] = []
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
                    out.write_text(json.dumps({"setup": setup, "uploads": uploads}, indent=2, ensure_ascii=False) + "\n",
                                   encoding="utf-8")
                    print(f"{path.name}: {record.get('error') or f'{record['chunks']} chunks'}", flush=True)
            finally:
                for document_id in saved:
                    ingest.delete_document(document_id, user_id)
        finally:
            ingest.DOCS_DIR = original_dir
    failed = [u for u in uploads if "error" in u]
    for u in failed:
        print(f"\n=== {u['file']}\n{as_text(u['trace'])}")
    print(f"\n{len(uploads)} uploads, {len(failed)} failed. Saved to {out}")


if __name__ == "__main__":
    main()

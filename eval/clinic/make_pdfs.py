"""Build the made-up clinic's PDFs: the blank templates, and each patient's filled documents.

The clinics, the people and every value are invented. Run from the repo root, on macOS with Google Chrome:

    python3 eval/clinic/make_pdfs.py

Blank templates go to docs/clinic/templates/, patients to eval/clinic/patients/.
"""

import importlib
import sys
from pathlib import Path

FOLDER = Path(__file__).parent
BLANKS = FOLDER.parents[1] / "docs" / "clinic" / "templates"
PATIENTS = FOLDER / "patients"
NOTICE = "Made-up record. Not a real person."

sys.path.insert(0, str(FOLDER))
templates = importlib.import_module("templates")
sara = importlib.import_module("sara")
story = importlib.import_module("story")
roster = importlib.import_module("roster")


def build(folder: Path, documents: dict[str, str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.pdf"):  # a renamed document would otherwise leave its old PDF
        old.unlink()
    templates.shared.OUT = folder
    for name, body in documents.items():
        templates.shared.pdf(name, body)


def main() -> None:
    templates.shared.NOTICE = NOTICE
    templates.shared.STYLE += "h2, .caps { break-after: avoid; }"  # no heading alone at the foot of a page
    build(BLANKS, templates.blanks())
    build(PATIENTS / "sara", sara.documents())
    for patient in roster.PATIENTS:
        build(PATIENTS / patient.folder, story.documents(patient))


if __name__ == "__main__":
    main()

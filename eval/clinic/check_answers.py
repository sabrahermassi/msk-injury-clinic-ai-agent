"""Check that every known answer's quote is on the PDF page it names. Build the PDFs first (make_pdfs.py).

    uv run python eval/clinic/check_answers.py
"""

import json
import sys
from pathlib import Path

import pdfplumber

FOLDER = Path(__file__).parent


def pages(path: Path) -> list[str]:
    with pdfplumber.open(path) as pdf:
        return [" ".join((page.extract_text() or "").split()) for page in pdf.pages]


def main() -> None:
    known = [q for name in ("golden.json", "sub_golden.json") for q in json.loads((FOLDER / name).read_text(encoding="utf-8"))]
    known = [question for question in known if "quote" in question]  # the others have no answer in the PDFs
    read: dict[Path, list[str]] = {}
    wrong = 0
    for answer in known:
        path = FOLDER / "patients" / answer["patient"] / f"{answer['document']}.pdf"
        if path not in read:
            read[path] = pages(path)
        text = read[path]
        found = [number for number, page in enumerate(text, start=1) if answer["quote"] in page]
        if answer["page"] not in found:
            wrong += 1
            print(f"{answer['question']} -> page {answer['page']} of {answer['document']}, quote is on {found or 'no page'}")
    print(f"{len(known) - wrong} of {len(known)} known answers are on their page")
    sys.exit(1 if wrong or not known else 0)


if __name__ == "__main__":
    main()

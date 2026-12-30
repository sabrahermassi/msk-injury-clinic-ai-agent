"""Turn Sara into a medium-sized patient: 46 more made-up PDFs, two very long and the rest 1 to 50 pages.

    python3 eval/clinic/make_pdfs.py
    uv run python eval/clinic/make_medium_patient.py

They are older right wrist care, before anything in Sara's own story, so they answer none of the golden questions.
Run it after make_pdfs.py, which removes them; load_fake then loads them.
"""

import datetime as dt
import importlib
import random
import sys
from pathlib import Path

FOLDER = Path(__file__).parent
SEED = 11
LONG = (2900, 2380)  # sessions: about 485 and 400 pages
SHORT = 44
PER_PAGE = 6  # sessions
LAST_DAY = dt.date(2018, 3, 1)  # Sara's own story starts on 14 March 2018

sys.path.insert(0, str(FOLDER))
long_pdf = importlib.import_module("make_long_pdf")

# Sara's allergies and illnesses are golden questions, so these records don't repeat them
HEADER = {"allergies": "Not reviewed for wrist care.", "illnesses": "Not reviewed for wrist care.",
          "insurance": "Wrist care is paid by the patient."}
WORDS = (
    ("Right wrist ache after typing.", "Stiff right wrist in the morning.", "Sore right thumb after using the phone.",
     "Right forearm tired after carrying bags.", "Tight right hand after writing.", "Right wrist ache when pushing doors.",
     "Mild right wrist soreness after cooking."),
    ("Wrist bend slightly reduced.", "Tender along the thumb side of the wrist.", "Full and painless wrist movement.",
     "Forearm muscles tight.", "Fingers move freely."),
    ("Gentle wrist mobilisation.", "Soft tissue work to the forearm.", "Tendon gliding drills.", "Putty squeezes.",
     "Wrist curls with a light weight.", "Taping the thumb for typing."),
    ("Felt easier afterwards.", "No change on the day.", "Less stiff by the end.", "Ache settled during the session."),
    ("Carry on at home.", "Rest the hand for ten minutes each hour.", "Check again next visit.", "Add one more round."),
)


def sizes() -> list[int]:
    """Each new PDF's number of sessions."""
    chance = random.Random(SEED)
    return [*LONG, *(max(3, chance.randint(1, 50) * PER_PAGE - 3) for _ in range(SHORT))]


def documents() -> list[tuple[str, dt.date, int]]:
    """Name, date written and number of sessions. Each PDF is written on its own day."""
    found = []
    for number, count in enumerate(sizes()):
        written = LAST_DAY - dt.timedelta(days=number * 47)
        found.append((f"{written}-wrist-care-record-{number + 1:02d}", written, count))
    return found


def sessions(count: int, written: dt.date) -> list[str]:
    """A session a day up to the day the record was written."""
    return [long_pdf.templates.session(
        long_pdf.story.long_date(written - dt.timedelta(days=count - 1 - number)),
        *(words[number % len(words)] for words in WORDS)) for number in range(count)]


def record(written: dt.date, count: int) -> str:
    sara = long_pdf.sara
    return long_pdf.templates.physio_report(
        sara.SARA, long_pdf.story.long_date(written), sara.PHYSIO, health=sara.health(**HEADER),
        assessment="Care for a sore right wrist from desk work.", goals="Type and carry without wrist ache.",
        sessions=sessions(count, written), exercises=[["Tendon glides", "3 x 10", "Daily"]], movements=["Wrist bend"],
        measures=[[long_pdf.story.long_date(written), "2", "70 degrees"]])


def main() -> None:
    folder = long_pdf.make_pdfs.PATIENTS / "sara"
    if not folder.is_dir():
        raise SystemExit("No patient PDFs yet. Build them first: python3 eval/clinic/make_pdfs.py")
    long_pdf.prepare()
    long_pdf.templates.shared.OUT = folder
    for name, written, count in documents():
        long_pdf.templates.shared.pdf(name, record(written, count))


if __name__ == "__main__":
    main()

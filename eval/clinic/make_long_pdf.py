"""Build one very long made-up physiotherapy record for one patient, to ask whether search still finds a fact in it.

    python3 eval/clinic/make_pdfs.py
    python3 eval/clinic/make_long_pdf.py

Run it after make_pdfs.py, which removes it. load_fake then loads it with the patient's other PDFs.
"""

import datetime as dt
import importlib
import sys
from pathlib import Path

FOLDER = Path(__file__).parent
PATIENT = "nb-0021"
NAME = "2021-12-20-long-physiotherapy-record"
SESSIONS = 2900  # about 485 pages: the clinic takes 500
FIRST_DAY = dt.date(2012, 1, 9)

sys.path.insert(0, str(FOLDER))
templates = importlib.import_module("templates")
sara = importlib.import_module("sara")
story = importlib.import_module("story")
roster = importlib.import_module("roster")
make_pdfs = importlib.import_module("make_pdfs")

# One fact each near the start, the middle and the end, in words no other session uses.
FACTS = {
    40: "A lumbar support cushion was fitted to the office chair, size medium.",
    SESSIONS // 2: "Blue kinesiology tape was applied between the shoulder blades.",
    SESSIONS - 40: "Grip was tested with the dynamometer at handle position three.",
}
# An older right elbow problem, to be mistaken for the left one in the other PDFs: other side, year and values.
EPISODE = {
    1600: ("Pain on the outer right elbow.", "Grip strength (right): 23 kg.", "Manual therapy: elbow mobilisation."),
    1620: ("Right elbow ache.", "Ultrasound of the right elbow: Right common flexor tendinopathy.", "Home: wrist holds."),
    1640: ("Right elbow ache.", "Tender over the right elbow.", "Right elbow prolotherapy, session 1: dextrose 25%."),
    1780: ("Right elbow settled.", "Grip strength (right): 31 kg.",
           "Discharged from right elbow care after 12 visits of manual therapy and exercise."),
}
SYMPTOMS = ("Stiff neck after a long day at the desk.", "Aching upper back in the afternoon.", "Tight shoulders in the morning.",
            "Mild neck ache after driving.", "Upper back tired after screen work.", "Stiffness on turning the head.",
            "Ache between the shoulders when sitting.")
EXAMINATIONS = ("Neck rotation slightly reduced.", "Upper back extension stiff.", "Tender over the upper trapezius.",
                "Shoulder range full and painless.", "Posture drifts forward after a few minutes.")
TREATMENTS = ("Joint mobilisation of the upper back.", "Soft tissue work to the neck.", "Deep neck flexor exercises.",
              "Rowing with a light band.", "Breathing and rib mobility drills.", "Wall slides and chin tucks.")
RESPONSES = ("Felt looser afterwards.", "Ache eased during the session.", "No change on the day.", "Turning the head was easier.")
PLANS = ("Carry on with the home programme.", "Take a short break from the desk every hour.", "Review next visit.",
         "Add one set to each exercise.")


def sessions() -> list[str]:
    """Each session's HTML, a few days apart. The word lists have different lengths, so their mix repeats seldom."""
    found = []
    for number in range(SESSIONS):
        treatment = TREATMENTS[number % len(TREATMENTS)]
        if number in FACTS:
            treatment = f"{treatment} {FACTS[number]}"
        symptoms, examination = SYMPTOMS[number % len(SYMPTOMS)], EXAMINATIONS[number % len(EXAMINATIONS)]
        symptoms, examination, treatment = EPISODE.get(number, (symptoms, examination, treatment))
        found.append(templates.session(
            story.long_date(FIRST_DAY + dt.timedelta(days=number * 6 // 5)), symptoms, examination, treatment,
            RESPONSES[number % len(RESPONSES)], PLANS[number % len(PLANS)]))
    return found


def record() -> str:
    p = next(p for p in roster.PATIENTS if p.folder == PATIENT)
    who = {"clinic": sara.SARA["clinic"], "address": sara.SARA["address"], "name": p.name, "born": p.born, "number": p.number}
    written = dt.date.fromisoformat(NAME[:10])
    return templates.physio_report(
        who, story.long_date(written), sara.PHYSIO, health=story.health(p, written),
        assessment="Long-term care for a stiff neck and upper back from desk work.", goals="Work a full day without stiffness.",
        sessions=sessions(), exercises=[["Chin tucks", "3 x 10", "Daily"]], movements=["Neck rotation"],
        measures=[[story.long_date(written), "2", "70 degrees"]])


def main() -> None:
    folder = make_pdfs.PATIENTS / PATIENT
    if not folder.is_dir():
        raise SystemExit("No patient PDFs yet. Build them first: python3 eval/clinic/make_pdfs.py")
    templates.shared.NOTICE = make_pdfs.NOTICE
    templates.shared.STYLE += "h2, .caps { break-after: avoid; }"
    templates.shared.OUT = folder
    templates.shared.pdf(NAME, record())


if __name__ == "__main__":
    main()

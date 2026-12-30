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


def day_of(number: int, first_day: dt.date = FIRST_DAY) -> dt.date:
    return first_day + dt.timedelta(days=number * 6 // 5)


def sessions(count: int = SESSIONS, first_day: dt.date = FIRST_DAY, facts: dict[int, str] | None = None,
             episode: dict[int, tuple[str, str, str]] | None = None,
             words: tuple[tuple[str, ...], ...] = (SYMPTOMS, EXAMINATIONS, TREATMENTS, RESPONSES, PLANS)) -> list[str]:
    """Each session's HTML, one or two days apart. The word lists have different lengths, so their mix repeats seldom."""
    facts = FACTS if facts is None else facts
    episode = EPISODE if episode is None else episode
    symptom_words, examination_words, treatment_words, response_words, plan_words = words
    found = []
    for number in range(count):
        treatment = treatment_words[number % len(treatment_words)]
        if number in facts:
            treatment = f"{treatment} {facts[number]}"
        symptoms = symptom_words[number % len(symptom_words)]
        examination = examination_words[number % len(examination_words)]
        symptoms, examination, treatment = episode.get(number, (symptoms, examination, treatment))
        found.append(templates.session(
            story.long_date(day_of(number, first_day)), symptoms, examination, treatment,
            response_words[number % len(response_words)], plan_words[number % len(plan_words)]))
    return found


def record(folder: str = PATIENT, written: dt.date = dt.date.fromisoformat(NAME[:10]), found: list[str] | None = None,
           assessment: str = "Long-term care for a stiff neck and upper back from desk work.",
           goals: str = "Work a full day without stiffness.", exercise: str = "Chin tucks", movement: str = "Neck rotation",
           pain: str = "2", header: dict[str, str] | None = None) -> str:
    p = next(p for p in roster.PATIENTS if p.folder == folder)
    who = {"clinic": sara.SARA["clinic"], "address": sara.SARA["address"], "name": p.name, "born": p.born, "number": p.number}
    health = {**story.health(p, written), **(header or {})}
    return templates.physio_report(
        who, story.long_date(written), sara.PHYSIO, health=health, assessment=assessment, goals=goals,
        sessions=sessions() if found is None else found, exercises=[[exercise, "3 x 10", "Daily"]], movements=[movement],
        measures=[[story.long_date(written), pain, "70 degrees"]])


def prepare() -> None:
    """The made-up notice on every page, and no session heading alone at the foot of one."""
    templates.shared.NOTICE = make_pdfs.NOTICE
    templates.shared.STYLE += "h2, .caps { break-after: avoid; }"


def main() -> None:
    folder = make_pdfs.PATIENTS / PATIENT
    if not folder.is_dir():
        raise SystemExit("No patient PDFs yet. Build them first: python3 eval/clinic/make_pdfs.py")
    prepare()
    templates.shared.OUT = folder
    templates.shared.pdf(NAME, record())


if __name__ == "__main__":
    main()

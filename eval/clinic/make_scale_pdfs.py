"""Build long made-up records of 100 to 500 pages for randomly chosen patients, and the questions about them.

    python3 eval/clinic/make_pdfs.py
    uv run python eval/clinic/make_scale_pdfs.py

The choice is the same on every run. Run it after make_pdfs.py, which removes the PDFs; load_fake then loads them.
An "easy" record says each fact once, and is asked about in its own words. A "hard" one says each thing twice, with
another value at a second date, and is asked in other words about one date. Every record is a pain-free exercise
programme, so it cannot contradict the patient's own injury records, and it ends before them.
"""

import datetime as dt
import importlib
import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).parent
QUESTIONS = FOLDER / "scale_questions.json"
SEED = 7
# pages: how many records, and how many sessions give about that many pages
SIZES = {100: (10, 590), 250: (5, 1492), 300: (5, 1792), 500: (3, 2980)}
SKIP = "nb-0021"  # make_long_pdf.py's patient
FIRST_DAY, SECOND_DAY = dt.date(2011, 1, 3), dt.date(2018, 1, 1)
END = dt.date(2021, 8, 1)  # the patients' own records start after this
# already treated for a shoulder in 2019, so only a record that ends before then
EARLY_ONLY = ("nb-0018",)
# nothing here that a question about the patient could be answered from
HEADER = {"allergies": "Not reviewed for this programme.", "illnesses": "Not reviewed for this programme.",
          "insurance": "The exercise programme is paid by the patient."}
WORDS = (
    ("Came for the supervised exercise session.", "Felt well on arrival.", "Slept well and felt ready to train.",
     "A little tired today, no pain.", "Kept up the home programme.", "Busy week, fewer home exercises.",
     "No new complaints."),
    ("Moves freely.", "Balance steady.", "Posture relaxed.", "Good control during the warm up.",
     "Breathing calm during effort."),
    ("Stationary bike warm up.", "Balance work on one leg.", "Wall slides.", "Rowing with a band.",
     "Breathing and mobility drills.", "Step ups and squats to a box."),
    ("Managed all sets.", "Finished without discomfort.", "Needed one extra rest.", "Technique improved."),
    ("Carry on with the home programme.", "Walk for half an hour on most days.", "Review next visit.",
     "Add one set to each exercise."),
)
SAME_NAME = ("nb-0004", "nb-0005")  # both Jonas Berg

sys.path.insert(0, str(FOLDER))
long_pdf = importlib.import_module("make_long_pdf")


CM = ("{} cm", "{}cm", "{}-cm", "{} centimetres", "{} centimeters", "{} centimetre", "{} centimeter", "{}-centimetre",
      "{}-centimeter")
MINUTES = ("{} minutes", "{} minute", "{}-minute", "{} min", "{} mins")
SETTING = ("position {}", "position of {}", "position: {}", "setting {}", "setting of {}", "level {}")
WORD = {"two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "eight": "8", "ten": "10", "fifteen": "15",
        "twenty": "20", "thirty": "30", "forty-five": "45", "ninety": "90"}


@dataclass(frozen=True)
class Kind:
    sentence: str  # what the record says
    asked: str  # in the record's words
    reworded: str  # in other words, about one session's date
    values: tuple[str, ...]
    units: tuple[str, ...] = ("{}",)  # a bare number would also match a date

    def phrases(self, value: str) -> list[str]:
        """The ways an answer can give this value, in digits and in words."""
        word = next((word for word, digits in WORD.items() if digits == value), value)
        forms = dict.fromkeys((value, word, WORD.get(value, value)))
        return [unit.format(form).lower() for unit in self.units for form in forms]


KINDS = (
    Kind("A lumbar support cushion was fitted to the chair used at home, size {}.", "What size was the lumbar support cushion?",
         "What size was the thing added to the seat on {}?", ("small", "medium", "large")),
    Kind("{} kinesiology tape was applied between the shoulder blades.", "What colour was the kinesiology tape?",
         "Which colour was stuck on the upper back on {}?", ("Blue", "Black", "Pink", "Green")),
    Kind("Grip was tested with the dynamometer at handle position {}.", "At which handle position was grip strength tested?",
         "At which setting was the hand's squeeze measured on {}?", ("two", "three", "four", "five"), SETTING),
    Kind("A foam roller was issued for home use, length {} centimetres.", "How long was the foam roller?",
         "How long was the cylinder given to take home on {}?", ("30", "45", "90"), CM),
    Kind("A heat pack was advised for {} minutes before exercise.", "For how many minutes was the heat pack advised?",
         "How long should warmth be used before training, as said on {}?", ("10", "15", "20"), MINUTES),
    Kind("The computer screen at home was raised by {} centimetres.", "By how much was the computer screen raised?",
         "How far was the display lifted on {}?", ("4", "6", "8"), CM),
    Kind("A {} resistance band was handed out for rowing.", "What colour was the resistance band?",
         "Which colour of elastic was given out on {}?", ("yellow", "red", "green", "blue")),
)


@dataclass(frozen=True)
class Record:
    folder: str
    pages: int
    count: int
    first_day: dt.date
    hard: bool
    facts: dict[int, str]
    asks: tuple[tuple[int, str, str, int, str, str], ...]  # session, question, quote, kind, value, the other value

    @property
    def written(self) -> dt.date:
        return long_pdf.day_of(self.count - 1, self.first_day) + dt.timedelta(days=14)

    @property
    def name(self) -> str:
        return f"{self.written}-long-record-{self.pages}-pages"


def born(folder: str) -> dt.date:
    p = next(p for p in long_pdf.roster.PATIENTS if p.folder == folder)
    return dt.datetime.strptime(p.born, "%d %B %Y").date()


def starts(folder: str, base: dt.date) -> dt.date:
    """Not before the patient is 18."""
    birth = born(folder)
    return max(base, birth.replace(year=birth.year + 18))


def fits(folder: str, pages: int, base: dt.date) -> bool:
    return long_pdf.day_of(SIZES[pages][1] - 1, starts(folder, base)) + dt.timedelta(days=14) < END


def plan() -> list[Record]:
    """Which patient gets which record. The biggest go to different patients; some get two of the smallest."""
    chance = random.Random(SEED)
    others = [p.folder for p in long_pdf.roster.PATIENTS if p.folder not in (SKIP, *SAME_NAME)]
    chance.shuffle(others)
    taken: list[tuple[str, int, dt.date]] = []
    for pages in (500, 300, 250):
        able = [f for f in others if f not in EARLY_ONLY and fits(f, pages, FIRST_DAY) and f not in {t[0] for t in taken}]
        taken += [(f, pages, FIRST_DAY) for f in able[:SIZES[pages][0]]]
    used_up = {t[0] for t in taken}
    small = [*SAME_NAME, *(f for f in others if f not in used_up and fits(f, 100, FIRST_DAY))]
    taken += [(f, 100, FIRST_DAY) for f in small]
    second = [f for f, pages, base in taken if f not in (*SAME_NAME, *EARLY_ONLY) and fits(f, 100, SECOND_DAY)
              and long_pdf.day_of(SIZES[pages][1] - 1, starts(f, base)) + dt.timedelta(days=14) < SECOND_DAY]
    taken += [(f, 100, SECOND_DAY) for f in chance.sample(second, SIZES[100][0] - len(small))]
    used: dict[str, list[int]] = {}
    twins = chance.sample(range(len(KINDS)), 3)
    found = []
    for index, (folder, pages, base) in enumerate(taken):
        twin = folder in SAME_NAME
        free = [k for k in range(len(KINDS)) if k not in used.get(folder, [])]
        picked = twins if twin else chance.sample(free, 3)
        used.setdefault(folder, []).extend(picked)
        count, first_day = SIZES[pages][1], starts(folder, base)
        hard = not twin and index % 2 == 1
        facts, asks = {}, []
        for turn, k in enumerate(picked):
            kind = KINDS[k]
            value, other = chance.sample(kind.values, 2)
            if twin:  # the two Jonas Bergs get different answers to the same questions
                value, other = kind.values[folder == SAME_NAME[1]], kind.values[2]
            number = count * (2 * turn + 1) // 6 + turn
            sentence = kind.sentence.format(value)
            facts[number] = sentence
            if hard:  # before or after, so taking the latest value is not enough
                facts[number + chance.choice((-1, 1)) * (count // 8)] = kind.sentence.format(other)
                question = kind.reworded.format(long_pdf.story.long_date(long_pdf.day_of(number, first_day)))
            else:
                question = kind.asked
            asks.append((number, question, sentence, k, value, other))
        found.append(Record(folder, pages, count, first_day, hard, facts, tuple(asks)))
    return found


def html(one: Record) -> str:
    found = long_pdf.sessions(one.count, one.first_day, one.facts, {}, WORDS)
    return long_pdf.record(
        one.folder, one.written, found, assessment="Supervised exercise programme for general fitness and posture.",
        goals="Stay active and keep the programme going.", exercise="Wall slides", movement="Trunk rotation", pain="0",
        header=HEADER)


def question(one: Record, turn: int, page: int) -> dict[str, object]:
    _, asked, quote, k, value, other = one.asks[turn]
    found: dict[str, object] = {"id": f"scale-{one.folder}-{one.pages}-{one.written.year}-{turn + 1}",
            "kind": "similar_visits" if one.hard else "known", "patient": one.folder, "question": asked,
            "document": one.name, "page": page, "quote": quote,
            "must_say": [KINDS[k].phrases(value)]}
    if one.hard:
        found["wrong_fact"] = KINDS[k].phrases(other)
    return found


def main() -> None:
    import pdfplumber

    long_pdf.prepare()
    questions = []
    for one in plan():
        folder = long_pdf.make_pdfs.PATIENTS / one.folder
        if not folder.is_dir():
            raise SystemExit("No patient PDFs yet. Build them first: python3 eval/clinic/make_pdfs.py")
        long_pdf.templates.shared.OUT = folder
        long_pdf.templates.shared.pdf(one.name, html(one))
        with pdfplumber.open(folder / f"{one.name}.pdf") as pdf:
            texts = [" ".join((page.extract_text() or "").split()) for page in pdf.pages]
        for turn, (number, _, quote, *_) in enumerate(one.asks):
            header = f"Session {long_pdf.story.long_date(long_pdf.day_of(number, one.first_day))}"
            page = next(n for n, text in enumerate(texts, 1) if header in text)
            if quote not in texts[page - 1]:
                page += 1
            assert quote in texts[page - 1], (one.name, quote)
            questions.append(question(one, turn, page))
        print(f"  {one.folder} {'hard' if one.hard else 'easy'} {len(texts)} pages", flush=True)
    QUESTIONS.write_text("[\n" + ",\n".join("  " + json.dumps(q) for q in questions) + "\n]\n", encoding="utf-8")
    print(f"{len(questions)} questions in {QUESTIONS.name}")


if __name__ == "__main__":
    main()

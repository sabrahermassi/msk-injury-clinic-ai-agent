"""A question about a named person who isn't the open patient, found by code before any model.

The name is compared with the open patient and their doctors only, never with other patients, so the reply is the same
whether or not the person is registered here. It can't catch someone who isn't named ("her husband's knee").
"""

import re

from app.ask_notes.exact_path import DOCTORS_SQL
from app.core.db import connect

OTHER_PERSON = "This question isn't about the open patient. Open that person's record to ask about them."

_WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")  # digits stay in: "HbA1c" is one word, not a name "HbA"
_DOCTOR_TITLES = {"dr", "doctor", "prof", "professor", "nurse", "physio", "physiotherapist"}
_PATIENT_TITLES = {"mr", "mrs", "ms", "miss"}
# Capitalised words that are no person: question words, months and days, places, tests, and conditions named after someone
_NOT_NAMES = frozenset("""
    a an and any are at can could did do does for from give has have how i in is it list of on or please show tell the their
    there they this was were what when where which who whose why will with would patient she he her his
    january february march april may june july august september october november december
    monday tuesday wednesday thursday friday saturday sunday today yesterday
    clinic hospital centre center health medical care physiotherapy orthopaedic radiology practice
    index score scale test sign raise disability questionnaire report letter notes history mri ct x-ray
    achilles alzheimer baker bankart bell colles crohn cushing dupuytren hashimoto hill-sachs hoffmann lachman lasegue
    lisfranc morton mcmurray osgood paget parkinson phalen quervain raynaud schmorl sjogren spurling tinel thomas trendelenburg
    ankle elbow foot hand hip knee leg neck shoulder spine wrist carpal cervical lumbar thoracic cuff rotator tunnel
    physical therapy
""".split()) | _DOCTOR_TITLES | _PATIENT_TITLES
_BEFORE_A_FULL_NAME = {"did", "does", "has", "is", "was", "had", "about", "for", "of"}
# "Thompson's test" and "Sever's disease" are named after people who aren't the subject
_AFTER_NO_PERSON = {"test", "sign", "deformity", "disease", "syndrome", "manoeuvre", "maneuver", "raise",
                    "clinic", "hospital", "centre", "center", "practice"}
_AFTER_A_FIRST_NAME = {"have", "get", "undergo", "hurt", "injure", "take", "need", "had", "got"}


def _plain(word: str) -> str:
    return re.sub(r"['’]s$", "", word).lower()


def _name_like(word: str) -> bool:
    return (word[0].isupper() and not word.isupper() and not any(c.isdigit() for c in word)
            and _plain(word) not in _NOT_NAMES)


def _possessive(word: str) -> bool:
    return _plain(word) != word.lower()


def people_named(question: str, patient: str = "") -> list[list[str]]:
    """Each person the question seems to be about, as their name's words in lower case. A doctor written with a title is left out."""
    words = list(_WORD.finditer(question))
    first_name = next((word.lower() for word in _WORD.findall(patient)), None)
    people: list[list[str]] = []
    start = 0
    while start < len(words):
        if not _name_like(words[start][0]):
            start += 1
            continue
        end = start + 1
        while (end < len(words) and _name_like(words[end][0]) and not _possessive(words[end - 1][0])  # what follows is owned
               and question[words[end - 1].end():words[end].start()] == " "):
            end += 1
        opens = not question[:words[start].start()].strip() or question[:words[start].start()].rstrip()[-1] in ".?!:"
        if opens and end - start > 1 and _plain(words[start + 1][0]) == first_name:
            start += 1  # "Summarise Maria's visits": the sentence's capital, not part of the name
            continue
        run = [match[0] for match in words[start:end]]
        before = _plain(words[start - 1][0]) if start else ""
        after = _plain(words[end][0]) if end < len(words) else ""
        possessive = _possessive(run[-1])
        if len(run) == 2:
            about_a_person = possessive or before in _BEFORE_A_FULL_NAME
        else:  # three or more capitalised words are a test or a place, not a person
            about_a_person = len(run) == 1 and (possessive or before in _PATIENT_TITLES
                                                or (before in {"did", "does", "has"} and after in _AFTER_A_FIRST_NAME))
        if about_a_person and before not in _DOCTOR_TITLES and after not in _AFTER_NO_PERSON:
            people.append([_plain(word) for word in run])
        start = end
    return people


def is_other(person: list[str], patient: str, doctors: list[str]) -> bool:
    """Every word of the name must be the patient's: two patients can share a surname."""
    own = {word.lower() for word in _WORD.findall(patient)}
    return not set(person) <= own and not any(is_doctor(person, doctor) for doctor in doctors)


def is_doctor(person: list[str], doctor: str) -> bool:
    """The surname, and any other word given must be that doctor's name or its initial: "Anna" is not "Nora"."""
    names = [word.lower() for word in _WORD.findall(doctor) if word.lower() not in _DOCTOR_TITLES | _PATIENT_TITLES]
    if not names or person[-1] != names[-1]:
        return False
    return len(names) == 1 or all(word in names or word[0] in names for word in person[:-1])


def about_someone_else(question: str, owner_id: str) -> bool:
    if not people_named(question):
        return False
    with connect(with_vectors=False, read_limits=True) as conn:
        row = conn.execute("SELECT name FROM patients WHERE id = %s", (owner_id,)).fetchone()
        doctors = [str(found[0]) for found in conn.execute(DOCTORS_SQL, (owner_id,)).fetchall()]
    return row is not None and any(is_other(p, str(row[0]), doctors) for p in people_named(question, str(row[0])))

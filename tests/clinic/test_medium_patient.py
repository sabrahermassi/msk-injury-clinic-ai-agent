"""Sara's extra records: how many, how long, and that they stay before and apart from Sara's own story. No Chrome."""

import datetime as dt
import importlib.util
import re
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "eval" / "clinic" / "make_medium_patient.py"
spec = importlib.util.spec_from_file_location("clinic_medium", SCRIPT)
assert spec is not None and spec.loader is not None
medium = importlib.util.module_from_spec(spec)
spec.loader.exec_module(medium)


def test_two_long_records_and_the_rest_of_up_to_fifty_pages_make_sixty_pdfs() -> None:
    found = medium.documents()
    assert len(found) == 46 and len({name for name, _, _ in found}) == 46
    assert [count for _, _, count in found[:2]] == list(medium.LONG)
    assert all(3 <= count <= 50 * medium.PER_PAGE for _, _, count in found[2:])
    assert all(written < dt.date(2018, 3, 14) for _, written, _ in found)  # the first visit of Sara's story


def test_they_say_nothing_about_the_back_hip_or_pelvis() -> None:
    words = " ".join(word for words in medium.WORDS for word in words)
    assert not re.search(r"\b(back|hip|pelvis)\b", words, re.IGNORECASE)


def test_they_do_not_repeat_the_allergies_or_illnesses_the_golden_set_asks_about() -> None:
    written = medium.documents()[-1][1]
    record = medium.record(written, 3)
    assert not re.search("penicillin|asthma", record, re.IGNORECASE)

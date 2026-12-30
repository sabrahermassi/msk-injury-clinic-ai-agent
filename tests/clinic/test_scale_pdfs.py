"""The long records of 100 to 500 pages: who gets which, and that each answer is planted where it is asked. No Chrome."""

import datetime as dt
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "eval" / "clinic" / "make_scale_pdfs.py"
spec = importlib.util.spec_from_file_location("clinic_scale_pdfs", SCRIPT)
assert spec is not None and spec.loader is not None
scale = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = scale  # dataclass looks its module up here
spec.loader.exec_module(scale)


def test_the_sizes_and_the_choice_are_as_asked() -> None:
    records = scale.plan()
    assert Counter(one.pages for one in records) == {100: 10, 250: 5, 300: 5, 500: 3}
    assert records == scale.plan()
    assert scale.SKIP not in {one.folder for one in records}
    assert len({(one.folder, one.name) for one in records}) == len(records)


def test_the_two_patients_with_one_name_record_the_same_things_with_different_values() -> None:
    first, second = (next(one for one in scale.plan() if one.folder == folder) for folder in scale.SAME_NAME)
    assert [a[2] for a in first.asks] == [a[2] for a in second.asks]
    assert all(a[3] != b[3] for a, b in zip(first.asks, second.asks, strict=True))


def test_each_answer_is_in_its_record_once_and_a_hard_one_has_another_value_too() -> None:
    records = scale.plan()
    assert {one.hard for one in records} == {True, False}
    for one in records:
        assert all(list(one.facts.values()).count(quote) == 1 for _, quote, *_ in one.asks)
        assert len(one.facts) == (6 if one.hard else 3) and max(one.facts) < one.count


def test_each_record_is_an_adult_s_and_ends_before_their_own_records_without_overlapping() -> None:
    spans: dict[str, list[tuple[dt.date, dt.date]]] = {}
    for one in scale.plan():
        assert one.first_day >= scale.born(one.folder).replace(year=scale.born(one.folder).year + 18)
        assert one.written < scale.END
        spans.setdefault(one.folder, []).append((one.first_day, one.written))
    for found in spans.values():
        found.sort()
        assert all(a[1] < b[0] for a, b in zip(found, found[1:], strict=False))


def test_the_other_value_of_a_hard_record_comes_before_in_some_and_after_in_others() -> None:
    sides: set[bool] = set()
    for one in (one for one in scale.plan() if one.hard):
        for number, _, k, _, other in one.asks:
            planted = scale.KINDS[k][0].format(other)
            sides.update(at > number for at, said in one.facts.items() if said == planted)
    assert sides == {True, False}


def test_a_long_record_does_not_say_the_patient_s_allergies() -> None:
    assert "penicillin" not in scale.html(next(one for one in scale.plan() if one.folder == "nb-0007")).lower()


def test_the_long_pdf_golden_set_quotes_planted_facts_and_keeps_its_levels() -> None:
    every = json.loads((SCRIPT.parent / "long_pdf_golden.json").read_text(encoding="utf-8"))
    planted = {(one.folder, one.name, sentence) for one in scale.plan() for sentence in one.facts.values()}
    asked = [q for q in every if q["id"].startswith("scale-")]
    assert all((q["patient"], q["document"], q["quote"]) in planted for q in asked)
    assert Counter(q["difficulty"] for q in every) == {"easy": 29, "medium": 28, "hard": 15, "very_hard": 13}

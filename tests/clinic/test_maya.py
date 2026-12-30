"""Maya's made-up story holds together across her documents. No Chrome."""

import datetime as dt
import html
import importlib.util
import json
import re
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "eval" / "clinic" / "maya.py"
spec = importlib.util.spec_from_file_location("clinic_maya", SCRIPT)
assert spec is not None and spec.loader is not None
maya = importlib.util.module_from_spec(spec)
spec.loader.exec_module(maya)

DOCUMENTS = maya.documents()
TEXT = {name: " ".join(re.sub(r"<[^>]+>", " ", html.unescape(body)).split()) for name, body in DOCUMENTS.items()}
DATE = r"(\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4})"


def day_of(written: str) -> dt.date:
    return dt.datetime.strptime(written, "%d %B %Y").date()


def current_medicines(name: str) -> str:
    found = re.search(r"Current medicines and supplements: (.*?) (?:Medical insurance|Known|To )", TEXT[name])
    assert found, name
    return found.group(1)


def test_there_are_a_hundred_documents_and_they_build_the_same_twice() -> None:
    assert len(DOCUMENTS) == 100
    assert maya.documents() == DOCUMENTS


def test_no_report_lists_a_scan_from_its_own_date_or_later() -> None:
    for name, text in TEXT.items():
        for listed in re.findall(r"Earlier (?:scans|images) (.*?) (?:Findings)", text):
            assert all(day_of(day) < dt.date.fromisoformat(name[:10]) for day in re.findall(DATE, listed)), name
        assert "[earlier" not in text, name


def test_a_medicine_is_listed_until_the_note_that_stops_it() -> None:
    assert "Tramadol" in current_medicines("2021-09-28-review-note-neuro")
    assert "Pregabalin" in current_medicines("2022-01-10-pain-specialist-duloxetine")
    assert "Duloxetine" not in current_medicines("2022-01-10-prescription-duloxetine")


def test_every_prescribed_medicine_is_in_the_medicine_list() -> None:
    listed = " ".join(name for _, _, name in maya.MEDICINES)
    for name, body in DOCUMENTS.items():
        if "-prescription-" in name:
            for medicine in re.findall(r"<tr><td>([^<]+)</td>", body):
                assert medicine in listed or medicine.lower() in listed, (name, medicine)


def test_a_diagnosis_is_not_already_known_on_the_day_it_is_made() -> None:
    assert "diagnosed June 2020" not in TEXT["2020-06-01-psychologist-first-assessment"]
    assert "thrombosis on 29 March" not in TEXT["2023-03-29-prescription-rivaroxaban"]


def test_every_surgery_report_is_a_listed_operation() -> None:
    operations = {day.isoformat() for day, _ in maya.OPERATIONS}
    assert {name[:10] for name in DOCUMENTS if "-surgery-" in name} <= operations


def test_physio_visits_are_on_working_days_and_more_than_a_day_apart() -> None:
    for name, text in TEXT.items():
        if "-physio-history-" in name:
            days = [day_of(day) for day in re.findall(r"(?:day) " + DATE + ":", text)]
            assert days and all(day.weekday() < 5 for day in days), name
            assert all((later - day).days > 1 for day, later in zip(days, days[1:])), name


def test_the_last_visit_after_the_back_operation_matches_the_discharge() -> None:
    last = TEXT["2021-11-30-physio-history-after-discectomy"].rsplit("30 November 2021: Follow-up", 1)[1]
    assert "calf strength 5 of 5" in last and "weaker" not in last


def test_a_visit_and_a_diary_give_one_pain_score_a_day() -> None:
    visits = 0
    for name, text in TEXT.items():
        if "-physio-history-" not in name:
            continue
        for written, level in re.findall(DATE + r": (?:First visit|Follow-up) .*?Pain (\d+) of 10", text):
            visits += 1
            assert int(level) == maya.score(day_of(written)), (name, written)
    assert visits


@pytest.mark.parametrize("detail", ["8 mm heel lift", "PEEK suture anchor", "zinc oxide", "after oxycodone"])
def test_a_planted_detail_is_written_once(detail: str) -> None:
    assert sum(text.count(detail) for text in TEXT.values()) == 1
    assert not any(word in name for name in DOCUMENTS for word in ("heel", "peek", "zinc", "oxycodone"))


def test_the_migraine_attacks_are_only_in_the_years_the_set_names() -> None:
    years = [year for text in TEXT.values()
             for year in re.findall(r"Session \d{1,2} \w+ (\d{4})(?:(?!Session ).)*?migraine attack", text)]
    assert sorted(years) == ["2020", "2022", "2024", "2026"]


def test_every_page_the_multi_document_set_names_is_one_of_her_documents() -> None:
    asked = json.loads((SCRIPT.parent / "multi_document_patient_golden_set.json").read_text(encoding="utf-8"))
    for item in asked:
        facts = [item.get("second", []), *item.get("further", []), item.get("also", [])]
        named = {name for fact in facts for name, _ in fact} | ({item["document"]} if "document" in item else set())
        assert named <= DOCUMENTS.keys(), item["id"]

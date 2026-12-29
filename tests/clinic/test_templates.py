"""The made-up clinic's documents: the blank templates keep their sections, and Sara's story holds together. No Chrome."""

import importlib.util
import json
import re
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "eval" / "clinic" / "make_pdfs.py"
spec = importlib.util.spec_from_file_location("clinic_pdfs", SCRIPT)
assert spec is not None and spec.loader is not None
clinic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clinic)

HISTORY = "2024-03-13-northbay-clinic-history"
SECTIONS = {
    "01-mri-report": ["Patient information", "Referred by", "Question asked", "Body part and side", "How it was scanned", "Earlier scans",
                      "Findings", "Conclusion"],
    "02-x-ray-report": ["Patient information", "Referred by", "Question asked", "Body part and side", "Views taken", "Earlier images",
                        "Findings", "Conclusion"],
    "03-ultrasound-report": ["Patient information", "Referred by", "Question asked", "Body part and side", "What was examined", "Findings",
                             "Conclusion"],
    "04-clinic-history": ["Health background", "Diagnosis", "Goals", "Discharge"],
    "05-physiotherapy-report": ["Patient information", "First assessment", "Goals", "Sessions", "Home exercises", "Pain and movement"],
    "06-surgery-report": ["Patient information", "Diagnosis before the operation", "Operation and side", "Surgeon", "Anaesthetic", "Findings",
                          "What was done", "Implants", "Problems", "Plan after"],
    "07-doctor-letter": ["Patient information", "To", "From", "Reason", "History", "Examination", "Scan results", "Assessment", "Red flags", "Diagnosis",
                         "What is asked or advised"],
    "08-prescription": ["Patient information", "Medicines", "Reason", "Prescriber", "Date collected", "Price"],
    "09-lab-results": ["Patient information", "Sample date", "Ordered by", "Results", "Comment"],
}


def test_each_blank_template_has_its_sections_and_names_no_one() -> None:
    blanks = clinic.templates.blanks()
    assert list(blanks) == list(SECTIONS)
    for name, body in blanks.items():
        for title in SECTIONS[name]:
            assert f"<h2>{title}</h2>" in body, (name, title)
        assert "Sara" not in body and "Northbay" not in body, name


def test_each_of_saras_documents_names_her_and_builds_the_same_twice() -> None:
    documents = clinic.sara.documents()
    for name, body in documents.items():
        assert "Sara Sample" in body, name
    assert documents == clinic.sara.documents()


def test_the_history_is_weekly_plain_text_and_keeps_the_dated_treatments() -> None:
    body = clinic.sara.documents()[HISTORY]
    visits = body.split("<h2>")
    dated = [v for v in visits if re.match(r"(Mon|Tues|Wednes)day \d", v)]
    assert "<table" not in body and len(dated) > 80
    for day, (done, area, _) in clinic.sara.EVENTS.items():
        (visit,) = [v for v in dated if v.startswith(f"{day:%A} {day.day} {day:%B %Y}:")]
        assert done in visit and area in visit, day


def test_a_visit_reports_on_the_treatment_of_the_visit_before() -> None:
    body = clinic.sara.documents()[HISTORY]
    assert "The cortisone injection on 5 October 2022 made no difference." in body


def test_each_document_carries_only_the_health_facts_it_needs() -> None:
    scan, prescribing = ("allergies", "implants", "pregnancy"), ("allergies", "illnesses", "medicines", "insurance")
    wanted = {
        "01-mri-report": scan, "02-x-ray-report": scan, "03-ultrasound-report": scan,
        "04-clinic-history": tuple(clinic.templates.HEALTH), "05-physiotherapy-report": ("allergies", "illnesses", "insurance"),
        "06-surgery-report": prescribing, "07-doctor-letter": prescribing, "08-prescription": prescribing,
        "09-lab-results": ("insurance",),
    }
    for name, body in clinic.templates.blanks().items():
        found = {key for key, label in clinic.templates.HEALTH.items() if f"<p>{label}: " in body}
        assert found == set(wanted[name]), name


def test_first_visit_and_injections_are_recorded_in_full() -> None:
    blank = clinic.templates.blanks()["04-clinic-history"]
    for title in ("How and when it started", "Red flags", "Function score", "Injection record", "Work and sport status"):
        assert f"<p class='caps'>{title}</p>" in blank, title
    body = clinic.sara.documents()[HISTORY]
    injections = [done for done, _, _ in clinic.sara.EVENTS.values() if done.startswith(("Cortisone", "Prolotherapy"))]
    for label in clinic.templates.INJECTION.values():
        assert body.count(f"<p>{label}: ") >= len(injections), label


def test_the_history_says_what_she_may_do_at_visits_and_at_discharge() -> None:
    body = clinic.sara.documents()[HISTORY]
    assert "No gym lifting, running or jumping." in body
    assert "<p>Work and sport status: May work as usual" in body.split("<h2>Discharge</h2>")[1]


def test_the_history_agrees_with_her_other_documents() -> None:
    documents = clinic.sara.documents()
    visits = documents[HISTORY].split("<h2>")

    def visit(date: str) -> str:
        (found,) = [v for v in visits if f" {date}: " in v[:60]]
        return str(found)

    for day, (pain, hip, leg) in clinic.sara.MEASURED.items():
        text = visit(clinic.sara.long_date(day))
        assert f"Today the pain is {pain} of 10" in text and f"Left hip bending {hip} degrees" in text
        assert f"Straight leg raise {leg} degrees" in text
        assert f"<td>{hip} degrees</td>" in documents["2024-03-13-physiotherapy-report"]
    assert "The MRI of 20 June 2022" in visit("29 June 2022")
    assert "Ultrasound requested." in visit("3 August 2022")
    assert "trochanteric bursitis" in visit("10 August 2022")
    assert "Red flags" in visit("12 July 2023")
    assert "Discharged today." in visit("13 March 2024")
    assert "No lifting while the pain is spreading." in visit("23 March 2022")
    assert "The the" not in documents[HISTORY]


def test_each_known_answer_is_quoted_from_its_document() -> None:
    documents = clinic.sara.documents()
    for known in json.loads((SCRIPT.parent / "known_answers.json").read_text(encoding="utf-8")):
        text = re.sub(r"<[^>]+>", " ", documents[known["document"]])
        assert " ".join(known["quote"].split()) in " ".join(text.split()), known["question"]


def test_saras_physiotherapy_reports_measure_the_hip_not_the_knee() -> None:
    for name, body in clinic.sara.documents().items():
        if name.endswith("physiotherapy-report"):
            assert "<th>Straight leg raise</th>" in body and "Knee" not in body, name

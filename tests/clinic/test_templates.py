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
                          "What was done", "Implants", "Problems", "Plan after", "Assistant and anaesthetist", "Start and end", "Antibiotics",
                          "Position and tourniquet", "Blood loss", "Specimens", "Closure and dressing", "Diagnosis after the operation",
                          "Blood clot prevention", "Signature"],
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


def everyone() -> dict[str, dict[str, str]]:
    """Each patient's folder and documents."""
    others = {p.folder: clinic.story.documents(p) for p in clinic.roster.PATIENTS}
    return {"sara": clinic.sara.documents(), **others}


def test_the_patients_their_injuries_and_their_visits() -> None:
    patients = clinic.roster.PATIENTS
    assert len(patients) == 20 and len({p.number for p in patients}) == 20
    assert len({p.kind.diagnosis for p in patients}) == 8  # seven shared injuries and one car accident
    for p in patients:
        documents = clinic.story.documents(p)
        assert documents == clinic.story.documents(p)
        for name, body in documents.items():
            assert p.name in body and p.number in body and "{side}" not in body, (p.number, name)
        for day in clinic.story.visit_days(p):
            assert day.weekday() < 5, (p.number, day)
        assert not {op.date for op in p.surgeries} & set(clinic.story.visit_days(p)), p.number


def test_the_planned_overlaps_hold() -> None:
    by = {p.number: p for p in clinic.roster.PATIENTS}
    day = clinic.sara.dt.date
    assert by["NB-0004"].name == by["NB-0005"].name and by["NB-0004"].born != by["NB-0005"].born
    assert by["NB-0006"].born == clinic.sara.SARA["born"]
    assert by["NB-0007"].born == by["NB-0014"].born and by["NB-0004"].born == by["NB-0021"].born
    assert day(2022, 7, 6) in clinic.sara.EVENTS
    assert all(day(2022, 7, 6) in by[n].injections for n in ("NB-0003", "NB-0004"))
    assert day(2023, 1, 18) in clinic.sara.EVENTS
    assert all(day(2023, 1, 18) in by[n].injections for n in ("NB-0011", "NB-0017", "NB-0021"))
    assert all(day(2023, 3, 8) in days for days in (clinic.sara.EVENTS, by["NB-0012"].injections))
    assert by["NB-0005"].surgeries[0].date == by["NB-0010"].surgeries[0].date == by["NB-0022"].surgeries[1].date
    assert by["NB-0009"].first == day(2021, 9, 15) == by["NB-0008"].first
    assert all(by[n].health["allergies"] == clinic.roster.PENICILLIN for n in ("NB-0007", "NB-0015", "NB-0022"))
    assert by["NB-0022"].born == by["NB-0012"].born


def test_the_car_accident_case_has_two_operations_that_the_history_reports() -> None:
    (complex_case,) = [p for p in clinic.roster.PATIENTS if len(p.surgeries) == 2]
    documents = clinic.story.documents(complex_case)
    assert len([name for name in documents if name.endswith("surgery-report")]) == 2
    history = documents[f"{complex_case.last}-clinic-history"]
    for op in complex_case.surgeries:
        assert f"{op.operation} was done on {clinic.sara.long_date(op.date)}." in history


def test_each_known_answer_is_quoted_from_its_document() -> None:
    patients = everyone()
    answers = json.loads((SCRIPT.parent / "primary_golden.json").read_text(encoding="utf-8"))
    assert answers
    for known in (question for question in answers if "quote" in question):
        text = re.sub(r"<[^>]+>", " ", patients[known["patient"]][known["document"]])
        assert " ".join(known["quote"].split()) in " ".join(text.split()), known["question"]


def test_saras_physiotherapy_reports_measure_the_hip_not_the_knee() -> None:
    for name, body in clinic.sara.documents().items():
        if name.endswith("physiotherapy-report"):
            assert "<th>Straight leg raise</th>" in body and "Knee" not in body, name


def test_after_an_operation_the_records_report_it() -> None:
    for p in clinic.roster.PATIENTS:
        if not p.surgeries:
            continue
        documents = clinic.story.documents(p)
        history = documents[f"{p.last}-clinic-history"]
        (letter,) = [body for name, body in documents.items() if name.endswith("doctor-letter")]
        assert "No operations" not in history, p.number
        if any(op.implants != "None." for op in p.surgeries):
            assert "Implants or pacemaker: None." not in history, p.number
        for op in p.surgeries:
            assert f"Operation: {clinic.story.operated(op)}" in letter, p.number


def test_no_scar_or_resistance_work_before_the_surgeons_plan_allows_it() -> None:
    for p in clinic.roster.PATIENTS:
        _, seen = clinic.story.history(p)
        for op in p.surgeries:
            for visit in seen:
                if 0 < (visit.day - op.date).days < 12 * 7:
                    assert "band" not in visit.stage and "jumping" not in visit.stage, (p.number, visit.day)
        if p.surgeries:
            for visit in seen:
                if visit.day < p.surgeries[0].date:
                    assert "scar" not in visit.text.lower(), (p.number, visit.day)


def test_the_failed_repair_shows_in_how_far_the_arm_lifts() -> None:
    (p,) = [p for p in clinic.roster.PATIENTS if p.failing]
    _, seen = clinic.story.history(p)
    assert p.failing
    start, end = p.failing[:2]
    before = [s.value for s in seen if s.day < start][-1]
    at_the_scan = [s.value for s in seen if s.day <= end][-1]
    assert at_the_scan < before - 20 and at_the_scan < seen[-1].value - 20
    assert max(s.value for s in seen) <= seen[-1].value + 5


def test_no_patients_goal_names_a_sport_or_job_they_do_not_have() -> None:
    for p in clinic.roster.PATIENTS:
        life = p.health.get("lifestyle", "").lower()
        goal = p.goals or p.kind.goals
        for words, needed in (("football", "football"), ("10 km", "runner"), ("work a full day", "software")):
            assert words not in goal.lower() or needed in life, (p.number, goal)
        history = clinic.story.documents(p)[f"{p.last}-clinic-history"]
        assert f"<h2>Goals</h2><p>{goal}</p>" in history, p.number


def test_a_result_outside_its_range_is_flagged() -> None:
    assert clinic.templates.flag(["Vitamin D", "41", "nmol/L", "50-125"]) == "Low"
    assert clinic.templates.flag(["HbA1c", "58", "mmol/mol", "below 48"]) == "High"
    assert clinic.templates.flag(["CRP", "1", "mg/L", "below 5"]) == ""


def test_a_setbacks_limit_holds_for_as_long_as_it_says() -> None:
    limited = 0
    for p in clinic.roster.PATIENTS:
        _, seen = clinic.story.history(p)
        for visit in seen:
            instead = clinic.story.restriction(p, visit.day)
            if instead:
                limited += 1
                assert visit.stage == instead, (p.number, visit.day)
    assert limited


def test_saras_last_harbour_visit_is_a_discharge() -> None:
    last = clinic.sara.harbour_history()[-1]
    assert "Discharged today." in last and "Next week." not in last

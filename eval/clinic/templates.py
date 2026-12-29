"""The clinic's nine document templates. Every argument is a filled-in value; the blank templates pass empty lines."""

from __future__ import annotations

import datetime as dt
import importlib.util
from pathlib import Path

SHARED = Path(__file__).parent.parent / "redesign" / "documents" / "make_pdfs.py"
BLANK = "________"

# Loaded by path: the clinic's builder is also called make_pdfs.
spec = importlib.util.spec_from_file_location("shared_pdfs", SHARED)
assert spec is not None and spec.loader is not None
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)
table = shared.table

Patient = dict[str, str]  # clinic, address, name, born, number


Health = dict[str, str]  # the keys of HEALTH

HEALTH = {
    "allergies": "Allergies and reactions", "insurance": "Medical insurance", "illnesses": "Known illnesses",
    "medicines": "Current medicines and supplements", "earlier": "Earlier operations, injuries and fractures",
    "family": "Family history", "pregnancy": "Pregnancy or breastfeeding", "implants": "Implants or pacemaker",
    "lifestyle": "Job, sport, sleep, smoking and alcohol", "contact": "Emergency contact", "doctor": "Family doctor",
    "consent": "Consent to treatment and to sharing records",
}
PRESCRIBING = ("allergies", "illnesses", "medicines", "insurance")
SCANNING = ("allergies", "implants", "pregnancy")


INJECTION = {
    "consent": "Consent", "risks": "Risks explained", "guidance": "Guidance", "batch": "Batch number",
    "aftercare": "Aftercare", "reaction": "Reaction on the day",
}


def facts(title: str, health: Health, *keys: str) -> str:
    return part(title, *(f"{HEALTH[key]}: {health[key]}" for key in keys))


def part(title: str, *lines: str) -> str:
    return f"<h2>{title}</h2>" + "".join(line if line.startswith("<") else f"<p>{line}</p>" for line in lines)


def document(title: str, patient: Patient, date: str, author: str, *parts: str) -> str:
    return (
        f"<h1>{patient['clinic']}</h1><p>{patient['address']}</p><h2>{title}</h2>"
        f"<p>Patient: {patient['name']}<br>Date of birth: {patient['born']}<br>Patient number: {patient['number']}<br>"
        f"Date: {date}<br>Author: {author}</p>"
    ) + "".join(parts) + signature(date, author)


def signature(date: str, author: str) -> str:
    """Made-up registration numbers, the same for one author every build."""
    number = BLANK if author == BLANK else f"REG-{sum(map(ord, author)) * 37 % 100000:05d}"
    return part("Signature", f"Electronically signed by {author}, registration {number}, {date}.")


def mri_report(patient: Patient, date: str, author: str, *, health: Health, referred_by: str, question: str, body_part: str,
               technique: str, earlier: str, findings: list[list[str]], conclusion: str) -> str:
    return document(
        "MRI report", patient, date, author, facts("Patient information", health, *SCANNING),
        part("Referred by", referred_by), part("Question asked", question), part("Body part and side", body_part),
        part("How it was scanned", technique), part("Earlier scans", earlier),
        part("Findings", table(["Structure", "Finding"], findings)), part("Conclusion", conclusion),
    )


def xray_report(patient: Patient, date: str, author: str, *, health: Health, referred_by: str, question: str, body_part: str,
                views: str, earlier: str, findings: str, conclusion: str) -> str:
    return document(
        "X-ray report", patient, date, author, facts("Patient information", health, *SCANNING),
        part("Referred by", referred_by), part("Question asked", question), part("Body part and side", body_part),
        part("Views taken", views), part("Earlier images", earlier), part("Findings", findings),
        part("Conclusion", conclusion),
    )


def ultrasound_report(patient: Patient, date: str, author: str, *, health: Health, referred_by: str, question: str, body_part: str,
                      examined: str, findings: str, conclusion: str) -> str:
    return document(
        "Ultrasound report", patient, date, author, facts("Patient information", health, *SCANNING),
        part("Referred by", referred_by), part("Question asked", question), part("Body part and side", body_part),
        part("What was examined", examined), part("Findings", findings), part("Conclusion", conclusion),
    )


def visit(day: dt.date | None, seen_by: str, kind: str, *, says: str, examination: str, notes: str,
          treatments: list[tuple[str, str]], follow_up: str, onset: str = "", red_flags: str = "", score: str = "",
          status: str = "", injection: dict[str, str] | None = None) -> str:
    """One visit of the journal: plain text, and the weekday is worked out from the date."""
    done = "".join(f"<p>{what}<br>Area: {area}</p>" for what, area in treatments)
    record = "".join(f"<p>{label}: {injection[key]}</p>" for key, label in INJECTION.items()) if injection else ""
    optional = [
        ("How and when it started", onset), ("Patient's report", says), ("Red flags", red_flags),
        ("Physical examination", examination), ("Function score", score), ("Clinician's notes", notes),
    ]
    parts = [(title, f"<p>{text}</p>") for title, text in optional if text]
    parts.append(("Treatment and prescriptions", done))
    if record:
        parts.append(("Injection record", record))
    if status:
        parts.append(("Work and sport status", f"<p>{status}</p>"))
    parts.append(("Next visit", f"<p>{follow_up}</p>"))
    when = f"{day:%A} {day.day} {day:%B %Y}" if day else f"Weekday and date: {BLANK}"
    return f"<h2>{when}: {kind}</h2><p>Seen by: {seen_by}</p>" + "".join(
        f"<p class='caps'>{title}</p>{text}" for title, text in parts
    )


def clinic_history(patient: Patient, date: str, author: str, *, health: Health, diagnoses: list[str], goals: str,
                   visits: list[str], discharge: str, status: str) -> str:
    return document(
        "Clinic history", patient, date, author,
        facts("Health background", health, *HEALTH), part("Diagnosis", *diagnoses), part("Goals", goals), *visits, part("Discharge", discharge, f"Work and sport status: {status}"),
    )


def session(date: str, symptoms: str, examination: str, treatment: str, response: str, plan: str) -> str:
    return (
        f"<p class='caps'>Session {date}</p><p>Symptoms: {symptoms}<br>Examination: {examination}<br>"
        f"Treatment: {treatment}<br>Response: {response}<br>Plan: {plan}</p>"
    )


def physio_report(patient: Patient, date: str, author: str, *, health: Health, assessment: str, goals: str, sessions: list[str],
                  exercises: list[list[str]], movements: list[str], measures: list[list[str]]) -> str:
    return document(
        "Physiotherapy report", patient, date, author,
        facts("Patient information", health, "allergies", "illnesses", "insurance"),
        part("First assessment", assessment), part("Goals", goals), part("Sessions", *sessions),
        part("Home exercises", table(["Exercise", "Sets and repetitions", "How often"], exercises)),
        part("Pain and movement", table(["Date", "Pain (0-10)", *movements], measures)),
    )


def surgery_report(patient: Patient, date: str, author: str, *, health: Health, diagnosis: str, operation: str, surgeon: str,
                   anaesthetic: str, findings: str, done: str, implants: str, problems: str, plan: str,
                   after: str, team: str, times: str, antibiotics: str, position: str, blood_loss: str, specimens: str,
                   closure: str, clots: str) -> str:
    return document(
        "Surgery report", patient, date, author, facts("Patient information", health, *PRESCRIBING),
        part("Diagnosis before the operation", diagnosis), part("Operation and side", operation),
        part("Surgeon", surgeon), part("Assistant and anaesthetist", team), part("Anaesthetic", anaesthetic),
        part("Start and end", times), part("Antibiotics", antibiotics), part("Position and tourniquet", position),
        part("Findings", findings), part("What was done", done), part("Implants", implants),
        part("Blood loss", blood_loss), part("Specimens", specimens), part("Closure and dressing", closure),
        part("Problems", problems), part("Diagnosis after the operation", after),
        part("Blood clot prevention", clots), part("Plan after", plan),
    )


def doctor_letter(patient: Patient, date: str, author: str, *, health: Health, to: str, reason: str, history: str,
                  red_flags: str, examination: str, scans: str, diagnosis: str, assessment: str, request: str) -> str:
    return document(
        "Doctor letter", patient, date, author, facts("Patient information", health, *PRESCRIBING),
        part("To", to), part("From", author), part("Reason", reason), part("History", history),
        part("Red flags", red_flags), part("Examination", examination), part("Scan results", scans),
        part("Diagnosis", diagnosis), part("Assessment", assessment),
        part("What is asked or advised", request),
    )


def prescription(patient: Patient, date: str, author: str, *, health: Health, medicines: list[list[str]], reason: str,
                 collected: str, price: str) -> str:
    return document(
        "Prescription", patient, date, author, facts("Patient information", health, *PRESCRIBING),
        part("Medicines", table(["Medicine", "Strength", "Dose", "How often", "How long"], medicines)),
        part("Reason", reason), part("Prescriber", author), part("Date collected", collected), part("Price", price),
    )


def lab_results(patient: Patient, date: str, author: str, *, health: Health, sampled: str, ordered_by: str,
                results: list[list[str]], comment: str) -> str:
    return document(
        "Lab results", patient, date, author, facts("Patient information", health, "insurance"),
        part("Sample date", sampled), part("Ordered by", ordered_by),
        part("Results", table(["Test", "Result", "Unit", "Normal range", "Flag"], [[*row, flag(row)] for row in results])),
        part("Comment", comment),
    )


def flag(row: list[str]) -> str:
    """High or Low when the result is outside a range written "below 5" or "50-125"."""
    try:
        value, limits = float(row[1]), row[3].removeprefix("below ").split("-")
        low, high = (float(limits[0]), float(limits[1])) if len(limits) == 2 else (float("-inf"), float(limits[0]))
    except ValueError:
        return ""
    return "Low" if value < low else "High" if value > high else ""


def blanks() -> dict[str, str]:
    """One empty template of each kind, to copy for a new patient."""
    who: Patient = {"clinic": "Clinic name: " + BLANK, "address": "Address: " + BLANK, "name": BLANK, "born": BLANK,
                    "number": BLANK}
    b = BLANK
    empty = dict.fromkeys(HEALTH, BLANK)

    def rows(columns: int) -> list[list[str]]:
        return [[b] * columns for _ in range(3)]

    return {
        "01-mri-report": mri_report(who, b, b, health=empty, referred_by=b, question=b, body_part=b, technique=b, earlier=b,
                                    findings=rows(2), conclusion=b),
        "02-x-ray-report": xray_report(who, b, b, health=empty, referred_by=b, question=b, body_part=b, views=b, earlier=b,
                                       findings=b, conclusion=b),
        "03-ultrasound-report": ultrasound_report(who, b, b, health=empty, referred_by=b, question=b, body_part=b, examined=b,
                                                  findings=b, conclusion=b),
        "04-clinic-history": clinic_history(
            who, b, b, health=empty, diagnoses=[b], goals=b,
            visits=[visit(None, b, "First visit or follow-up", says=b, examination=b, notes=b, treatments=[(b, b)],
                          follow_up=b, onset=b, red_flags=b, score=b, status=b, injection=dict.fromkeys(INJECTION, b))],
            discharge=b, status=b),
        "05-physiotherapy-report": physio_report(who, b, b, health=empty, assessment=b, goals=b,
                                                 sessions=[session(b, b, b, b, b, b)], exercises=rows(3),
                                                 movements=["Movement: " + b, "Movement: " + b],
                                                 measures=rows(4)),
        "06-surgery-report": surgery_report(who, b, b, health=empty, diagnosis=b, operation=b, surgeon=b, anaesthetic=b, findings=b,
                                            done=b, implants=b, problems=b, plan=b, after=b, team=b, times=b,
                                            antibiotics=b, position=b, blood_loss=b, specimens=b, closure=b, clots=b),
        "07-doctor-letter": doctor_letter(who, b, b, health=empty, to=b, reason=b, history=b, red_flags=b, examination=b,
                                          scans=b, diagnosis=b,
                                          assessment=b, request=b),
        "08-prescription": prescription(who, b, b, health=empty, medicines=rows(5), reason=b, collected=b, price=b),
        "09-lab-results": lab_results(who, b, b, health=empty, sampled=b, ordered_by=b, results=rows(4), comment=b),
    }

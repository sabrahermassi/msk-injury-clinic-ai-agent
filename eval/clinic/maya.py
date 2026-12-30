"""Maya Thornfield's made-up story: a left hip, groin and back injury, 2016 to 2026, as 100 PDFs.

    python3 eval/clinic/maya.py

The PDFs go to eval/clinic/patients/maya/. Every document takes its health background, pain and daily limits from
`health`, `pain` and `phase` by its own date, so a document added later agrees with the ones already there.
"""

from __future__ import annotations

import datetime as dt
import importlib
import random
import sys
from pathlib import Path

FOLDER = Path(__file__).parent
sys.path.insert(0, str(FOLDER))
t = importlib.import_module("templates")

d = dt.date
NOTICE = "Made-up record. Not a real person."
NAME, BORN = "Maya Thornfield", "9 April 1994"
PLACES = {
    "gp": ("Riverside Family Practice", "3 Specimen Road, Northbay", "RF-2041"),
    "sports": ("Northbay Sports Clinic", "1 Example Quay, Northbay", "NB-0500"),
    "physio": ("Harbour Physio", "7 Sample Street, Northbay", "HP-0877"),
    "imaging": ("Westfield Imaging Centre", "22 Mock Lane, Westfield", "WI-33018"),
    "brigid": ("St Brigid University Hospital", "100 Placeholder Avenue, Easton", "SB-771204"),
    "meridian": ("Meridian Orthopaedic Institute", "8 Fiction Park, Easton", "MO-5519"),
    "neuro": ("Eastgate Neurosurgery Centre", "45 Invented Street, Easton", "EN-0932"),
    "pain": ("Lakeside Pain Clinic", "12 Pretend Shore, Westfield", "LP-1460"),
}

GP = "Dr Jo Berg, family doctor"
SPORTS = "Dr Ellis Grey, sports doctor"
PHYSIO = "Sam Holt, physiotherapist"
HARBOUR = "Jo Marsh, physiotherapist"
RADIOLOGIST = "Dr Kim Vale, radiologist"
MSK_RADIOLOGIST = "Dr Noa Frost, musculoskeletal radiologist"
HERNIA = "Dr Ravi Stern, general surgeon"
HIP = "Dr Ines Calder, orthopaedic hip surgeon"
PRESERVE = "Professor Theo Brandt, hip preservation surgeon"
NEURO = "Dr Mara Quill, neurosurgeon"
PAIN_DOCTOR = "Dr Sol Avery, pain specialist"
LAB = "Dr Ari Stone, laboratory doctor"
PSYCH = "Dr Lee Harper, clinical psychologist"
EMERGENCY = "Dr Kai Moss, emergency doctor"


# ---------------------------------------------------------------- the facts that hold on each date

# (from this day, pain 0-10 about then); between two days the value moves in a straight line
PAIN = [
    (d(2016, 10, 15), 7), (d(2016, 12, 1), 4), (d(2017, 3, 1), 5), (d(2017, 5, 20), 2), (d(2017, 8, 1), 6), (d(2018, 1, 30), 6),
    (d(2018, 4, 15), 3), (d(2018, 6, 1), 6), (d(2018, 11, 19), 7), (d(2019, 1, 15), 4), (d(2019, 4, 30), 2), (d(2019, 9, 1), 5),
    (d(2020, 3, 1), 7), (d(2020, 10, 12), 7), (d(2020, 12, 15), 4), (d(2021, 5, 1), 4), (d(2021, 6, 6), 4), (d(2021, 6, 7), 8), (d(2021, 8, 16), 7),
    (d(2021, 11, 1), 3), (d(2022, 3, 1), 6), (d(2022, 6, 13), 6), (d(2022, 10, 1), 4), (d(2023, 3, 6), 6), (d(2023, 3, 9), 8),
    (d(2023, 7, 1), 4), (d(2023, 12, 1), 3), (d(2024, 4, 15), 3), (d(2024, 7, 1), 2), (d(2024, 12, 1), 5), (d(2025, 2, 1), 6), (d(2025, 3, 17), 5), (d(2025, 3, 19), 2),
    (d(2025, 3, 25), 2), (d(2025, 3, 27), 5), (d(2025, 6, 15), 3), (d(2025, 10, 20), 3), (d(2025, 11, 10), 6), (d(2026, 1, 15), 3), (d(2026, 6, 1), 4), (d(2026, 12, 18), 3),
]

# (from this day, main complaint, what is allowed, home programme)
PHASES = [
    (d(2016, 10, 15), "left groin pain on kicking", "No football. Office and college as usual.", "adductor squeezes and gentle cycling"),
    (d(2017, 1, 9), "left groin ache after training", "Light training, no matches.", "Copenhagen holds and trunk control"),
    (d(2017, 5, 15), "a mild left groin ache after matches", "Full training and matches.", "Copenhagen holds and trunk control"),
    (d(2017, 8, 1), "left groin and lower stomach pain on sprinting", "No sprinting or kicking.", "trunk and adductor loading"),
    (d(2018, 1, 30), "soreness after the hernia repair", "Walking only, building up.", "breathing, walking and gentle bridges"),
    (d(2018, 4, 1), "deep left hip pain and groin burning", "May cycle and swim. No pivoting.", "hip control and cycling"),
    (d(2018, 11, 20), "stiffness after the hip arthroscopy", "Crutches, then walking. No twisting.", "range of movement and static bike"),
    (d(2019, 3, 1), "left hip fatigue after running", "May run in straight lines.", "single leg strength and running drills"),
    (d(2019, 5, 28), "left hip fatigue after ball work", "Ball work and running. No matches yet.", "single leg strength and ball drills"),
    (d(2019, 7, 1), "a left hip that aches after matches", "Training and matches with managed load.", "strength and match preparation"),
    (d(2019, 8, 1), "a left hip that feels loose and catches", "No football. May cycle.", "deep hip rotator strength"),
    (d(2020, 2, 1), "burning left groin pain down to the inner thigh", "No running. Office work with breaks.", "desensitising and gentle strength"),
    (d(2020, 10, 13), "a numb patch and soreness after the nerve operation", "No lifting for six weeks.", "walking and scar massage"),
    (d(2020, 11, 24), "a numb patch and aching after activity", "Light lifting and daily walking.", "walking, bike and trunk control"),
    (d(2021, 1, 1), "left hip ache with sitting", "May cycle, swim and lift light weights.", "hip and trunk strength"),
    (d(2021, 6, 7), "lower back pain shooting down the left leg to the little toe", "Off work. Short walks only.", "positions of ease and short walks"),
    (d(2021, 8, 17), "back soreness after the discectomy", "No bending or lifting for six weeks.", "walking and nerve gliding"),
    (d(2021, 9, 28), "a stiff lower back after sitting", "May walk, cycle and lift light loads.", "trunk strength and walking"),
    (d(2021, 12, 1), "deep left hip pain with a sense of giving way", "May cycle and swim.", "hip stability work"),
    (d(2022, 6, 14), "stiffness after the revision hip arthroscopy", "Crutches for six weeks, brace.", "range within limits and static bike"),
    (d(2022, 7, 26), "left hip stiffness and weakness on stairs", "Full weight, no brace or crutches. No running.", "bike and balance"),
    (d(2022, 11, 1), "left hip aching and giving way on stairs", "No running. May cycle.", "gluteal and deep rotator strength"),
    (d(2023, 3, 7), "pain after the pelvic osteotomy", "Crutches, 20 kg on the left leg only.", "ankle pumps, breathing and bed exercises"),
    (d(2023, 5, 16), "soreness walking as weight goes back on", "Full weight with one crutch, then none.", "walking, pool and bridges"),
    (d(2023, 9, 1), "aching over the pelvis screws", "May cycle, swim and use the gym. No running.", "progressive leg strength"),
    (d(2024, 4, 16), "soreness after the screw removal", "Walking for two weeks, then gym.", "strength and balance"),
    (d(2024, 4, 30), "tenderness along the screw removal scar", "May use the gym. No running.", "strength and balance"),
    (d(2024, 9, 1), "pain at the left sacroiliac joint", "May cycle, swim and lift.", "sacroiliac and gluteal loading"),
    (d(2025, 1, 1), "burning left groin pain again", "No running. Office work.", "pacing and gentle strength"),
    (d(2025, 5, 20), "soreness at the stimulator wounds", "No bending, twisting or reaching for six weeks.", "walking only"),
    (d(2025, 7, 1), "a mild left hip ache at the end of the day", "May cycle, swim and lift light. No contact sport.", "cycling, pool and strength"),
    (d(2025, 11, 3), "burning groin pain back", "No bending or lifting until review.", "walking only"),
    (d(2025, 12, 2), "soreness after the lead revision", "No bending or lifting for six weeks.", "walking only"),
    (d(2026, 1, 15), "a mild left hip and groin ache", "May cycle, swim, lift and coach. No football or running.", "cycling, pool and strength"),
    (d(2026, 4, 1), "left sacroiliac pain and a snapping front of the hip", "May cycle, swim and coach. No running.", "sacroiliac loading"),
    (d(2026, 7, 1), "a mild left hip and groin ache", "May cycle, swim, lift and coach. No football or running.", "cycling, pool and strength"),
]


def pain(day: dt.date) -> int:
    assert day <= PAIN[-1][0], f"extend PAIN and PHASES before writing about {day}"
    for (a, low), (b, high) in zip(PAIN, PAIN[1:]):
        if a <= day < b:
            return round(low + (high - low) * (day - a).days / (b - a).days)
    return PAIN[-1][1] if day == PAIN[-1][0] else 0


def phase(day: dt.date) -> tuple[dt.date, str, str, str]:
    return [p for p in PHASES if p[0] <= day][-1]


def score(day: dt.date) -> int:
    """The one score of a day, so a visit and a diary entry of that day agree."""
    return max(0, min(10, pain(day) + random.Random(f"{day}").choice((-1, 0, 0, 0, 1))))


def bending(day: dt.date) -> int:
    return 120 - 5 * pain(day)


def long_date(day: dt.date) -> str:
    return f"{day.day} {day:%B %Y}"


OPERATIONS = [
    (d(2018, 1, 30), "laparoscopic left inguinal hernia repair with mesh (30 January 2018)"),
    (d(2018, 11, 20), "left hip arthroscopy with labral repair and cam resection (20 November 2018)"),
    (d(2020, 10, 13), "left ilioinguinal and iliohypogastric neurectomy (13 October 2020)"),
    (d(2021, 8, 17), "left L5-S1 microdiscectomy (17 August 2021)"),
    (d(2022, 6, 14), "revision left hip arthroscopy with labral and capsular reconstruction (14 June 2022)"),
    (d(2023, 3, 7), "left periacetabular osteotomy (7 March 2023)"),
    (d(2024, 4, 16), "removal of the pelvic screws (16 April 2024)"),
    (d(2025, 3, 18), "trial of dorsal root ganglion stimulator leads (18 March 2025)"),
    (d(2025, 5, 20), "implant of a dorsal root ganglion stimulator (20 May 2025)"),
    (d(2025, 12, 2), "revision of the stimulator lead (2 December 2025)"),
]

# (day prescribed, last day taken or None, medicine)
MEDICINES = [
    (d(2016, 10, 17), d(2016, 11, 14), "Ibuprofen 400 mg three times a day"),
    (d(2017, 8, 14), d(2018, 1, 29), "Naproxen 500 mg twice a day with omeprazole 20 mg"),
    (d(2018, 11, 20), d(2018, 12, 18), "Naproxen 500 mg twice a day"),
    (d(2018, 11, 20), d(2018, 12, 4), "Paracetamol 1 g four times a day"),
    (d(2019, 9, 10), d(2020, 3, 2), "Etoricoxib 60 mg once a day"),
    (d(2020, 3, 2), d(2020, 7, 6), "Gabapentin 300 mg three times a day"),
    (d(2020, 7, 6), d(2022, 1, 10), "Pregabalin 75 mg twice a day"),
    (d(2021, 6, 14), d(2021, 9, 28), "Tramadol 50 mg when needed, at most three a day"),
    (d(2022, 1, 10), None, "Duloxetine 60 mg once a day"),
    (d(2023, 3, 8), d(2023, 4, 20), "Oxycodone 5 mg when needed"),
    (d(2023, 3, 8), d(2023, 3, 22), "Enoxaparin 40 mg once a day"),
    (d(2023, 3, 8), d(2023, 4, 19), "Paracetamol 1 g four times a day"),
    (d(2023, 3, 9), d(2023, 6, 9), "Ferrous sulfate 200 mg once a day"),
    (d(2023, 3, 29), d(2023, 4, 19), "Rivaroxaban 15 mg twice a day"),
    (d(2023, 4, 19), d(2023, 6, 29), "Rivaroxaban 20 mg once a day"),
    (d(2024, 10, 1), None, "Vitamin D 1000 IU once a day"),
    (d(2025, 2, 10), None, "Amitriptyline 10 mg at night"),
]


def cap(text: str) -> str:
    return text[0].upper() + text[1:]


def health(day: dt.date) -> dict[str, str]:
    """The background on arrival that day: what is done or prescribed that day is not yet part of it."""
    taking = [name for start, stop, name in MEDICINES if start < day and (stop is None or day <= stop)]
    done = [name for when, name in OPERATIONS if when < day]
    illnesses = ["Migraine since age 16."]
    if day > d(2020, 6, 1):
        illnesses.append("Anxiety linked to long-term pain, diagnosed June 2020.")
    if day > d(2023, 3, 29):
        course = "treated for three months" if day >= d(2023, 6, 29) else "on treatment"
        illnesses.append(f"Left calf deep vein thrombosis on 29 March 2023 after the osteotomy, {course}.")
    implants = []
    if day > d(2018, 1, 30):
        implants.append("Polypropylene mesh with titanium tacks, left groin.")
    if day > d(2018, 11, 20):
        implants.append("Suture anchors, left hip socket.")
    if day > d(2022, 6, 14):
        implants.append("Donor tendon graft, left hip.")
    if d(2023, 3, 7) < day <= d(2024, 4, 16):
        implants.append("Four pelvic screws, left.")
    if day > d(2025, 5, 20):
        implants.append("Dorsal root ganglion stimulator, leads at left T12 and L1, battery in the right buttock. MRI only under the maker's conditions.")
    job = ("Sports science student and semi-professional footballer." if day < d(2018, 9, 1) else
           "Works as a data analyst, mostly sitting." if day < d(2025, 9, 1) else
           "Data analyst three days a week and youth football coach.")
    return {
        "allergies": "Sulfonamide antibiotics, which gave a rash. Codeine causes vomiting." +
                     (" Adhesive dressings blister the skin." if day >= d(2018, 12, 4) else ""),
        "insurance": "Northbay Mutual, policy NM-500219.",
        "illnesses": " ".join(illnesses),
        "medicines": "; ".join(taking) + "." if taking else "None regularly.",
        "earlier": ("Right wrist fracture in 2009." + (" " + cap("; ".join(done)) + "." if done else " No operations.")),
        "family": "Her mother had a hip replacement at 52. No rheumatic disease in the family.",
        "pregnancy": "Not pregnant and not breastfeeding.",
        "implants": " ".join(implants) or "None.",
        "lifestyle": f"{job} Does not smoke. Drinks alcohol rarely.",
        "contact": "Dana Thornfield, mother.",
        "doctor": "Dr Jo Berg.",
        "consent": "Given for treatment and for sharing records with her family doctor.",
    }


def who(place: str) -> dict[str, str]:
    clinic, address, number = PLACES[place]
    return {"clinic": clinic, "address": address, "name": NAME, "born": BORN, "number": number}


# ---------------------------------------------------------------- the documents

DOCUMENTS: dict[str, str] = {}
NO_FLAGS = "No fever, no night pain that does not ease, no saddle numbness, no bladder or bowel change."


def add(day: dt.date, slug: str, body: str) -> None:
    name = f"{day.isoformat()}-{slug}"
    assert name not in DOCUMENTS, name
    DOCUMENTS[name] = body


SCANS: dict[str, tuple[str, str]] = {}  # document name -> (body region, how a later report names it)


def scanned(day: dt.date, slug: str, region: str, kind: str) -> str:
    SCANS[f"{day.isoformat()}-{slug}"] = (region, f"{kind} of {long_date(day)}")
    return f"[earlier {region}]"


def with_earlier(name: str, body: str) -> str:
    """Filled once every document exists, so a scan added later shows up in the reports after it."""
    for region in {region for region, _ in SCANS.values()}:
        before = [label for other, (where, label) in sorted(SCANS.items()) if where == region and other[:10] < name[:10]]
        body = body.replace(f"[earlier {region}]", "; ".join(before[-3:]) + "." if before else "None.")
    return body


def mri(day: dt.date, slug: str, by: str, ref: str, question: str, part: str, region: str, findings: list[list[str]],
        conclusion: str, technique: str = "3 tesla. Coronal, sagittal and axial sequences. No contrast.") -> None:
    add(day, slug, t.mri_report(who("imaging" if by == RADIOLOGIST else "brigid"), long_date(day), by, health=health(day),
                                referred_by=ref, question=question, body_part=part, technique=technique, earlier=scanned(day, slug, region, "MRI"),
                                findings=findings, conclusion=conclusion))


def film(day: dt.date, slug: str, place: str, ref: str, question: str, part: str, views: str, region: str, findings: str,
         conclusion: str) -> None:
    add(day, slug, t.xray_report(who(place), long_date(day), RADIOLOGIST if place == "imaging" else MSK_RADIOLOGIST, health=health(day),
                                 referred_by=ref, question=question, body_part=part, views=views, earlier=scanned(day, slug, region, "X-ray"),
                                 findings=findings, conclusion=conclusion))


def scan(day: dt.date, slug: str, ref: str, question: str, part: str, examined: str, findings: str, conclusion: str,
         region: str = "hip") -> None:
    scanned(day, slug, region, "Ultrasound")
    add(day, slug, t.ultrasound_report(who("imaging"), long_date(day), RADIOLOGIST, health=health(day), referred_by=ref,
                                       question=question, body_part=part, examined=examined, findings=findings, conclusion=conclusion))


def letter(day: dt.date, slug: str, place: str, author: str, to: str, reason: str, history: str, examination: str, scans: str,
           diagnosis: str, assessment: str, request: str, red_flags: str = NO_FLAGS) -> None:
    add(day, slug, t.doctor_letter(who(place), long_date(day), author, health=health(day), to=to, reason=reason,
                                   history=f"{history} Pain at this time: {score(day)} of 10.", red_flags=red_flags,
                                   examination=examination, scans=scans, diagnosis=diagnosis, assessment=assessment, request=request))


def script(day: dt.date, slug: str, place: str, author: str, rows: list[list[str]], reason: str, price: str) -> None:
    add(day, slug, t.prescription(who(place), long_date(day), author, health=health(day), medicines=rows, reason=reason,
                                  collected=long_date(day), price=price))


def lab(day: dt.date, slug: str, ordered: str, rows: list[list[str]], comment: str) -> None:
    add(day, slug, t.lab_results(who("brigid"), long_date(day), LAB, health=health(day), sampled=long_date(day), ordered_by=ordered,
                                 results=rows, comment=comment))


TEAMS = {"brigid": "Assistant: Dr Ash Lee. Anaesthetist: Dr Rin Ward.",
         "meridian": "Assistant: Dr Bo Tan. Anaesthetist: Dr Eli Marsh.",
         "neuro": "Assistant: Dr Uma Reed. Anaesthetist: Dr Jan Okafor."}


def surgery(day: dt.date, slug: str, place: str, surgeon: str, diagnosis: str, operation: str, findings: str, done: str,
            implants: str, plan: str, after: str, problems: str = "None.", anaesthetic: str = "General anaesthetic.",
            position: str = "Supine. No tourniquet.", times: str = "08:40 to 10:55.", blood: str = "About 50 ml.",
            clots: str = "Compression stockings and early walking.") -> None:
    dressing = "non-adhesive" if day > d(2018, 12, 4) else "sterile"
    add(day, slug, t.surgery_report(
        who(place), long_date(day), surgeon, health=health(day), diagnosis=diagnosis, operation=operation, surgeon=surgeon,
        anaesthetic=anaesthetic, findings=findings, done=done, implants=implants, problems=problems, plan=plan, after=after,
        team=TEAMS[place], times=times, antibiotics="Cefazolin 2 g before the start.",
        position=position, blood_loss=blood, specimens="None.", closure=f"Absorbable stitches and a {dressing} dressing.", clots=clots))


def injection(day: dt.date, slug: str, place: str, author: str, what: str, area: str, diagnosis: str, result: str,
              examination: str = "Skin at the site is healthy.") -> None:
    burning = "radiofrequency" in what.lower()
    record = {"consent": "Written consent given.", "risks": "Infection, bleeding, nerve irritation, pain flare and no effect.",
              "guidance": "X-ray guided." if burning or "epidural" in what.lower() else "Ultrasound guided.",
              "batch": "Not applicable." if burning else f"INJ-{day:%y%m%d}",
              "aftercare": "No heavy loading for one week. Call if fever, redness or swelling.",
              "reaction": "Mild soreness at the site, settled within 15 minutes."}
    visit = t.visit(day, author, "Injection visit", says=f"Main complaint: {phase(day)[1]}. Pain {score(day)} of 10.",
                    red_flags=NO_FLAGS, examination=examination, notes=result, treatments=[(what + ".", area)], injection=record,
                    follow_up="Review in six weeks.", status=phase(day)[2])
    add(day, slug, t.clinic_history(who(place), long_date(day), author, health=health(day), diagnoses=[diagnosis],
                                    goals="Less pain, to allow rehabilitation.", visits=[visit], discharge="Not discharged.",
                                    status=phase(day)[2]))


# ---------------------------------------------------------------- the long records, one entry per day or session

THRICE = (", morning", ", afternoon", ", evening")
FOUR = (", morning", ", midday", ", evening", ", night")
SLEEP = ("Slept through.", "Woke once with the pain.", "Slept badly.", "Took long to fall asleep.", "Slept well.")
NOTICED = ("Worse after sitting over an hour.", "Stairs were the hardest part.", "Easier after moving about.", "Stiff first thing.",
           "Tired by the evening.", "A good day on the whole.", "Standing on the bus was uncomfortable.", "Walking felt freer.")
TOLERATED = ("All sets done.", "Stopped one set early.", "Done at an easy effort.", "Done, with a mild ache after.", "Skipped one exercise.")
RESTING = ("Stiff first thing.", "Tired by the evening.", "Easier with a change of position.", "A quiet day.")
DAYTIME = ("Sat for long spells.", "A busy day.", "A quiet day.", "Rested when needed.")
# some search questions depend on a phrase being on one page only, so don't reuse these wordings
EVENTS = {
    d(2018, 9, 5): "Kinesiology tape applied to the left hip, with no skin reaction.",
    d(2019, 10, 9): "Advised to use an 8 mm heel lift in the left shoe for the measured leg length difference.",
    d(2020, 3, 18): "A migraine attack, rested in a dark room.",
    d(2020, 8, 14): "A heat patch blistered the skin of the lower stomach.",
    d(2021, 6, 24): "Skin irritation from zinc oxide adhesive tape, so the tape was stopped.",
    d(2022, 1, 19): "A migraine attack with nausea.",
    d(2023, 3, 29): "Left calf swollen and sore, clot found on the scan.",
    d(2023, 4, 8): "Dizzy and sick after oxycodone, so the next dose was skipped.",
    d(2024, 6, 5): "A migraine attack that lasted into the night.",
    d(2024, 10, 22): "A 4 mm gel heel cushion was tried in the right shoe for a sore heel.",
    d(2026, 3, 11): "A migraine attack with light sensitivity.",
}
NEXT = ("Same programme tomorrow.", "Add a set if tomorrow is calm.", "Keep the effort easy.", "Raise it at the next review.")


def entries(first: dt.date, last: dt.date, per_week: int, extra: str, times: tuple[str, ...]) -> list[str]:
    """Seeded by the day and time, so two records of one day agree. Procedure days have no entry."""
    procedures = {when for when, _ in OPERATIONS}
    found = []
    day = first
    while day <= last:
        _, complaint, allowed, programme = phase(day)
        limited = "Crutches" in allowed or "six weeks" in allowed
        for time in times if (day - first).days % 7 < per_week and day not in procedures else ():
            chance = random.Random(f"{day}{time}")
            later = chance.choice((-1, 0, 0, 1)) if time != times[0] else 0
            level = max(0, min(10, score(day) + later))
            noted = (EVENTS.get(day) if time == times[0] else None) or chance.choice(RESTING if limited else NOTICED)
            found.append(t.session(
                f"{long_date(day)}{time}",
                f"Pain {level} of 10. Main complaint: {complaint}. {chance.choice(SLEEP if time in ('', ', morning') else DAYTIME)} {noted}",
                f"{extra} Allowed now: {allowed}",
                f"{cap(programme)}.", chance.choice(TOLERATED), chance.choice(NEXT)))
        day += dt.timedelta(days=1)
    return found


def physio(first: dt.date, last: dt.date, slug: str, place: str, author: str, assessment: str, goals: str, per_week: int,
           extra: str = "Self-recorded and checked at review.", times: tuple[str, ...] = ("",)) -> None:
    marks = [first + (last - first) * n / 4 for n in range(5)]
    add(last, slug, t.physio_report(
        who(place), long_date(last), author, health=health(last), assessment=assessment, goals=goals,
        sessions=entries(first, last, per_week, extra, times),
        exercises=[[cap(phase(last)[3]), "20 minutes", "Daily"], ["Gluteal squeezes", "3 x 10", "Daily"],
                   ["Breathing with trunk control", "2 x 8", "Twice a day"]],
        movements=["Hip bending (degrees)", "Hip inward rotation (degrees)"],
        measures=[[long_date(day), str(score(day)), str(bending(day)), str(35 - 3 * pain(day))] for day in marks]))


HOLIDAYS = {(1, 1), (12, 25), (12, 26)}


def workday(day: dt.date) -> dt.date:
    while day.weekday() > 4 or (day.month, day.day) in HOLIDAYS:
        day += dt.timedelta(days=1)
    return day


def findings(day: dt.date, chance: random.Random) -> tuple[str, str]:
    """What the physiotherapist sees and the area treated, to fit the stage."""
    if d(2021, 6, 7) <= day < d(2021, 9, 28):
        seen = ("Left calf raise weaker than the right.", "Left ankle reflex reduced.", "Straight leg raise limited on the left.")
        return chance.choice(seen), "Lower back and left leg"
    if "Crutches" in phase(day)[2]:
        seen = ("Walks with crutches.", "Wounds dry.", "Left gluteal weakness.", "Left hip range limited.")
    else:
        seen = ("Left hip inward rotation limited.", "Walks evenly.", "Left gluteal weakness.", "Left adductors tender.", "Trunk control fair.")
    return chance.choice(seen), "Left hip and trunk"


def history(first: dt.date, last: dt.date, slug: str, place: str, author: str, diagnoses: list[str], goals: str, every: int,
            discharge: str, onset: str,
            final: tuple[str, str] | None = None) -> None:
    chance = random.Random(last.toordinal())
    days = sorted({workday(first + dt.timedelta(days=n)) for n in range(0, (last - first).days, every)})
    kept: list[dt.date] = []
    for day in days:
        if (last - day).days > 2 and (not kept or (day - kept[-1]).days > 1):
            kept.append(day)
    days = kept + [last]
    visits = []
    for number, day in enumerate(days):
        _, complaint, allowed, programme = phase(day)
        seen, area = findings(day, chance)
        said = f"{cap(complaint)}."
        if final and day == last:
            said, seen = final
        visits.append(t.visit(
            day, author, "First visit" if number == 0 else "Follow-up",
            onset=onset if number == 0 else "",
            says=f"{said} Pain {score(day)} of 10. {chance.choice(RESTING if 'Crutches' in allowed else NOTICED)}",
            red_flags=NO_FLAGS if number == 0 else "",
            examination=f"{seen} Left hip bending {bending(day)} degrees.",
            score=f"Lower Extremity Functional Scale {80 - 6 * pain(day)} of 80." if number % 4 == 0 or day == last else "",
            notes=f"Programme: {programme}. {allowed}",
            treatments=[("Supervised exercise.", area), (f"Home: {programme}.", area)],
            follow_up="Discharged." if day == last else f"In {(days[number + 1] - day).days} days.", status=allowed))
    add(last, slug, t.clinic_history(who(place), long_date(last), author, health=health(last), diagnoses=diagnoses, goals=goals,
                                     visits=visits, discharge=discharge, status=phase(last)[2]))


# ---------------------------------------------------------------- the story


def onset() -> None:
    """2016 to 2017: the injury, the first doctors, the missed hip shape."""
    letter(d(2016, 10, 17), "gp-first-visit", "gp", GP, SPORTS, "Left groin pain after a blocked kick.",
           "On 15 October 2016, in a league match, her kick with the left foot was blocked and she felt a sharp pain deep in the left groin.",
           "Tender over the left adductor origin. Pain on resisted squeeze. Hip bending full.", "None yet.",
           "Left adductor strain.", "A muscle strain is most likely.", "Please assess. Ibuprofen 400 mg three times a day for four weeks.")
    script(d(2016, 10, 17), "prescription-ibuprofen", "gp", GP, [["Ibuprofen", "400 mg", "1 tablet", "Three times a day", "4 weeks"]],
           "Left groin strain.", "6.40 euros")
    film(d(2016, 11, 2), "xray-pelvis", "imaging", SPORTS, "Any avulsion fracture?", "Pelvis and left hip", "Front view of the pelvis.",
         "hip", "No fracture and no avulsion. Joint spaces are normal. The socket cover was not measured.", "Normal pelvis X-ray.")
    history(d(2016, 10, 24), d(2017, 1, 2), "physio-history-first-rehab", "physio", HARBOUR, ["24 October 2016: left adductor strain."],
            "Return to football without pain.", 7, "2 January 2017. Back in light training.",
            "A blocked kick in a match on 15 October 2016.")
    scan(d(2017, 3, 8), "ultrasound-groin", SPORTS, "Why does the groin still hurt?", "Left groin", "Adductor origin, lower abdominal wall.",
         "Thickened left adductor longus tendon with small calcification. No hernia seen.", "Left adductor longus tendinopathy.")
    injection(d(2017, 3, 22), "injection-adductor-cortisone", "sports", SPORTS, "Cortisone injection: triamcinolone 20 mg",
              "Left adductor origin", "Left adductor longus tendinopathy.",
              "First injection. Aim to settle the tendon for loading.")
    physio(d(2017, 1, 9), d(2017, 7, 31), "training-and-symptom-diary-2017", "physio", HARBOUR,
           "Return to training after a left adductor strain.", "Play a full match.", 7)
    letter(d(2017, 8, 14), "sports-review-relapse", "sports", SPORTS, GP, "Groin pain back and higher up.",
           "The adductor injection of 22 March 2017 helped for about eight weeks. Pain returned with pre-season sprinting, now also above the pubic bone.",
           "Pain on sit-up and on resisted adduction. Tender at the left pubic tubercle. Front hip impingement test uncomfortable.",
           "Ultrasound of 8 March 2017: adductor tendinopathy.", "Suspected athletic pubalgia.",
           "The hip is not clearly involved.", "MRI of the pelvis. Naproxen 500 mg twice a day with omeprazole.")
    script(d(2017, 8, 14), "prescription-naproxen", "sports", SPORTS,
           [["Naproxen", "500 mg", "1 tablet", "Twice a day", "24 weeks"], ["Omeprazole", "20 mg", "1 capsule", "Once a day", "24 weeks"]],
           "Suspected athletic pubalgia.", "11.20 euros")
    mri(d(2017, 9, 5), "mri-pelvis", RADIOLOGIST, SPORTS, "Is there an athletic pubalgia?", "Pelvis", "hip",
        [["Pubic bone", "Bone marrow swelling on the left"], ["Rectus and adductor plate", "Partial tear on the left"],
         ["Hip joints", "No effusion. The labrum cannot be judged without contrast"], ["Lumbar spine", "Not included"]],
        "Left athletic pubalgia with osteitis pubis.", "1.5 tesla. Coronal and axial sequences. No contrast.")
    letter(d(2017, 11, 6), "hernia-surgeon-opinion", "brigid", HERNIA, SPORTS, "Athletic pubalgia not settling.",
           "Three months of rest, naproxen and loading have not allowed sprinting.",
           "Weak left inguinal wall on straining. Tender at the pubic tubercle.", "MRI of 5 September 2017.",
           "Left sports hernia.", "Surgery is a reasonable next step. The hip was not examined in detail.",
           "Listed for laparoscopic mesh repair.")
    history(d(2017, 9, 11), d(2018, 1, 22), "physio-history-before-hernia-repair", "physio", HARBOUR,
            ["11 September 2017: left athletic pubalgia."], "Sprint and kick without pain.", 7, "22 January 2018. Surgery booked.",
            "Groin pain returned with pre-season sprinting in summer 2017.")


def hernia_and_first_hip() -> None:
    """2018 to 2019: hernia repair, labral tear found, first arthroscopy, relapse."""
    surgery(d(2018, 1, 30), "surgery-hernia-repair", "brigid", HERNIA, "Left athletic pubalgia with a weak inguinal wall.",
            "Laparoscopic total extraperitoneal hernia repair, left.", "Weak back wall of the left inguinal canal. No true hernia sac.",
            "Wall reinforced with a 15 by 10 cm mesh, fixed with four tacks.", "Polypropylene mesh and four titanium tacks.",
            "Walking from day one. No sprinting for eight weeks.", "Left sports hernia, repaired.")
    letter(d(2018, 6, 4), "gp-burning-pain", "gp", GP, HIP, "Deep hip pain and new burning in the groin.",
           "The mesh repair of 30 January 2018 eased the pubic pain. Deep left hip pain with clicking remains, and since April a burning strip runs into the groin.",
           "Front impingement test strongly positive on the left. Light touch feels sharp in the left groin crease.", "No new scans.",
           "Left hip pain, cause to be found. Possible nerve irritation after the repair.",
           "The hip needs a specialist.", "Please see her.")
    mri(d(2018, 7, 2), "mr-arthrogram-left-hip", MSK_RADIOLOGIST, HIP, "Is there a labral tear?", "Left hip",
        "hip",
        [["Labrum", "Tear at the front and top, from 12 to 3 o'clock"], ["Femoral head and neck", "Cam shape, alpha angle 63 degrees"],
         ["Cartilage", "Early wear at the front rim, grade 2"], ["Capsule", "Intact"], ["Pubic bone", "Swelling has settled"]],
        "Left labral tear with cam-type impingement.", "3 tesla with contrast injected into the joint.")
    injection(d(2018, 7, 16), "injection-hip-diagnostic", "meridian", HIP, "Diagnostic and cortisone injection into the joint: lidocaine and triamcinolone 40 mg",
              "Left hip joint", "Left labral tear with cam-type impingement.",
              "Pain fell from 6 to 1 before she left, so the hip joint is a main source.")
    letter(d(2018, 10, 8), "hip-surgeon-plan", "meridian", HIP, GP, "Plan for the labral tear.",
           "The joint injection of 16 July 2018 gave relief that faded after five weeks. Physiotherapy has not been enough.",
           f"Impingement test positive. Hip bending {bending(d(2018, 10, 8))} degrees.",
           "MR arthrogram of 2 July 2018: labral tear and cam shape.", "Left femoroacetabular impingement with labral tear.",
           "Arthroscopy is indicated. The groin burning may be separate and will be watched.", "Listed for left hip arthroscopy.")
    physio(d(2018, 4, 1), d(2018, 11, 12), "daily-symptom-diary-2018", "physio", HARBOUR,
           "Deep left hip pain and groin burning after the hernia repair.", "Sit, walk and cycle comfortably.", 7)
    surgery(d(2018, 11, 20), "surgery-hip-arthroscopy", "meridian", HIP, "Left femoroacetabular impingement with labral tear.",
            "Left hip arthroscopy with labral repair and cam resection.",
            "Labral tear from 12 to 3 o'clock. Grade 2 cartilage wear at the front rim. Cam bump on the neck.",
            "Labrum repaired with three suture anchors. Cam bump removed. The capsule was opened and left unclosed.",
            "Three biocomposite suture anchors.", "Crutches for four weeks. Running not before four months.",
            "Left labral tear and cam impingement, treated.", position="Supine on a traction table.", times="09:10 to 11:35.")
    script(d(2018, 11, 20), "prescription-after-arthroscopy", "meridian", HIP,
           [["Paracetamol", "1 g", "1 tablet", "Four times a day", "2 weeks"], ["Naproxen", "500 mg", "1 tablet", "Twice a day", "4 weeks"]],
           "Pain relief and to limit new bone after hip arthroscopy.", "9.80 euros")
    history(d(2018, 11, 27), d(2019, 5, 28), "physio-history-after-arthroscopy", "physio", PHYSIO,
            ["27 November 2018: rehabilitation after left hip arthroscopy."], "Return to running, then football.", 4,
            "28 May 2019. Running in straight lines. Cleared to start ball work.",
            "Left hip arthroscopy on 20 November 2018.")
    letter(d(2019, 4, 29), "hip-surgeon-five-month-review", "meridian", HIP, GP, "Review after arthroscopy.",
           "Much better. Running with little pain.", f"Impingement test negative. Hip bending {bending(d(2019, 4, 29))} degrees.", "No new scans.",
           "Good early result.", "May build back to football.", "Discharged, to return if symptoms come back.")
    letter(d(2019, 9, 10), "sports-review-loose-hip", "sports", SPORTS, HIP, "The hip catches and feels loose.",
           "Returned to matches in July 2019. Since August the hip aches after play and feels as if it slides.",
           "Pain in extension with outward rotation. Both hips rotate far. Beighton score 5 of 9.", "No new scans.",
           "Possible hip microinstability.", "The unclosed capsule may matter.", "Etoricoxib 60 mg daily and a new MRI.")
    script(d(2019, 9, 10), "prescription-etoricoxib", "sports", SPORTS, [["Etoricoxib", "60 mg", "1 tablet", "Once a day", "6 months"]],
           "Left hip pain.", "24.50 euros")
    mri(d(2019, 9, 24), "mri-left-hip-2019", RADIOLOGIST, SPORTS, "Has the labrum torn again?", "Left hip", "hip",
        [["Labrum", "Repair looks intact, some signal change"], ["Capsule", "Thin at the front"], ["Cartilage", "Grade 2 wear, unchanged"],
         ["Iliopsoas", "Mild fluid in the bursa"]], "No clear new tear.")
    injection(d(2019, 11, 5), "injection-prp", "sports", SPORTS, "Platelet-rich plasma injection, 4 ml", "Left hip joint",
              "Possible hip microinstability.", "Tried for the joint pain.")
    injection(d(2020, 1, 14), "injection-hyaluronic", "sports", SPORTS, "Hyaluronic acid injection, 4 ml", "Left hip joint",
              "Early cartilage wear of the left hip.", "Tried for the cartilage wear.")
    physio(d(2018, 12, 1), d(2020, 1, 31), "daily-symptom-diary-2019", "physio", PHYSIO,
           "Daily record through arthroscopy rehabilitation and the return to football.", "Play a full season.", 7)


def nerve_and_back() -> None:
    """2020 to 2021: the nerve pain, the neurectomy, the disc."""
    letter(d(2020, 3, 2), "neurosurgeon-nerve-pain-review", "neuro", NEURO, GP, "Burning groin and inner thigh pain.",
           "Burning since April 2018, much worse over the winter. Sitting and tight clothing set it off. "
           "Platelet-rich plasma on 5 November 2019 made no difference, and hyaluronic acid on 14 January 2020 gave no lasting benefit.",
           "Increased sensitivity in the left ilioinguinal area. Tinel sign positive medial to the front hip bone. Leg strength normal.",
           "Hip MRI of 24 September 2019.", "Left ilioinguinal neuralgia after mesh repair, with hip pain as a second source.",
           "Two pain sources are present.", "Gabapentin 300 mg three times a day, then a diagnostic nerve block.")
    script(d(2020, 3, 2), "prescription-gabapentin", "neuro", NEURO, [["Gabapentin", "300 mg", "1 capsule", "Three times a day", "3 months"]],
           "Left ilioinguinal nerve pain.", "18.00 euros")
    injection(d(2020, 4, 20), "injection-ilioinguinal-block-1", "pain", PAIN_DOCTOR, "Nerve block: bupivacaine 0.25% and dexamethasone 4 mg",
              "Left ilioinguinal and iliohypogastric nerves", "Left ilioinguinal neuralgia.", "Burning almost gone before she left.")
    letter(d(2020, 6, 1), "psychologist-first-assessment", "pain", PSYCH, GP, "Mood and sleep with long pain.",
           "Stopped football, sleeps badly and worries about moving.", "Anxious, no thoughts of self-harm.", "Not relevant.",
           "Anxiety linked to long-term pain.", "Would benefit from pain-focused therapy.", "Twelve sessions of therapy.", "No thoughts of self-harm.")
    script(d(2020, 7, 6), "prescription-pregabalin", "pain", PAIN_DOCTOR, [["Pregabalin", "75 mg", "1 capsule", "Twice a day", "Until reviewed"]],
           "Gabapentin made her drowsy and helped little.", "31.60 euros")
    injection(d(2020, 7, 20), "injection-ilioinguinal-block-2", "pain", PAIN_DOCTOR, "Nerve block: bupivacaine 0.25% and triamcinolone 40 mg",
              "Left ilioinguinal nerve", "Left ilioinguinal neuralgia.", "Second block. Burning eased before she left.")
    letter(d(2020, 9, 7), "neurosurgeon-neurectomy-plan", "neuro", NEURO, GP, "Nerve pain despite medicines and two blocks.",
           "The block of 20 April 2020 helped for nine days and that of 20 July 2020 for three weeks. Pain began after the repair of 30 January 2018.",
           "Sensitivity unchanged.", "No new scans. The mesh cannot be judged on the hip MRI of 24 September 2019.", "Left ilioinguinal neuralgia.",
           "Open neurectomy is reasonable. She understands the skin will stay numb.", "Listed for surgery.")
    surgery(d(2020, 10, 13), "surgery-neurectomy", "neuro", NEURO, "Left ilioinguinal neuralgia after mesh repair.",
            "Open left ilioinguinal and iliohypogastric neurectomy.",
            "Ilioinguinal nerve caught in scar next to a tack. The genitofemoral nerve was not explored.",
            "Both nerves cut back to healthy tissue and the ends buried in muscle. Mesh left in place.", "None added.",
            "No heavy lifting for six weeks.", "Left nerve entrapment, divided.", times="13:05 to 14:20.")
    letter(d(2020, 12, 15), "neurosurgeon-review-after-neurectomy", "neuro", NEURO, GP, "Review after neurectomy.",
           "Burning much less, about 70% better. A numb patch on the upper inner thigh.",
           "Numbness in the expected area. Wound healed.", "No new scans.", "Good result.",
           "The remaining ache is mostly the hip.", "Reduce pregabalin later if stable.")
    physio(d(2020, 2, 1), d(2021, 5, 31), "daily-pain-diary-2020-2021", "physio", PHYSIO,
           "Daily pain and activity record for nerve and hip pain.", "Sleep through the night and work a full day.", 7, times=THRICE)
    letter(d(2021, 6, 14), "emergency-department-back-pain", "brigid", EMERGENCY, NEURO, "Sudden back and left leg pain.",
           "On 7 June 2021, lifting a suitcase, she felt a sharp pain in the lower back. It now runs down the back of the left leg to the little toe.",
           "Straight leg raise 30 degrees on the left. Ankle reflex reduced. Calf raise weaker on the left.", "None yet.",
           "Left S1 radiculopathy.", "No bladder or bowel signs.", "Urgent MRI. Tramadol when needed.")
    script(d(2021, 6, 14), "prescription-tramadol", "brigid", EMERGENCY, [["Tramadol", "50 mg", "1 capsule", "When needed, at most 3 a day", "Until reviewed"]],
           "Severe leg pain. Codeine is not tolerated.", "7.90 euros")
    mri(d(2021, 6, 17), "mri-lumbar-2021", RADIOLOGIST, EMERGENCY, "Which root is compressed?", "Lumbar spine", "spine",
        [["L1-L4", "Normal discs"], ["L4-L5", "Slight bulge, no compression"], ["L5-S1", "Large left disc extrusion pressing the left S1 root"],
         ["Facet joints", "Normal"]], "Left L5-S1 disc extrusion with S1 root compression.")
    injection(d(2021, 6, 28), "injection-epidural-s1", "pain", PAIN_DOCTOR, "Transforaminal epidural steroid injection: dexamethasone 10 mg",
              "Left S1 root", "Left S1 radiculopathy from an L5-S1 disc extrusion.", "Given for the leg pain.",
              "Skin at the site is healthy. Left calf strength 4 of 5. Ankle reflex reduced.")
    letter(d(2021, 8, 2), "neurosurgeon-disc-decision", "neuro", NEURO, GP, "Ongoing S1 pain and weakness.",
           "Eight weeks of leg pain. The epidural of 28 June 2021 helped for three weeks.", "Calf strength 4 of 5. Ankle reflex absent.",
           "MRI of 17 June 2021: L5-S1 extrusion.", "Left S1 radiculopathy from a disc extrusion.",
           "Weakness that persists favours surgery.", "Listed for microdiscectomy.")
    surgery(d(2021, 8, 17), "surgery-microdiscectomy", "neuro", NEURO, "Left L5-S1 disc extrusion.", "Left L5-S1 microdiscectomy.",
            "A large free fragment under the left S1 root. The root was red and swollen.",
            "Fragment removed and the root freed. The rest of the disc was left.", "None.",
            "Walk from day one. No bending or lifting for six weeks.", "Disc extrusion, removed.",
            position="Prone on a spinal frame.", times="10:15 to 11:30.")
    history(d(2021, 8, 31), d(2021, 11, 30), "physio-history-after-discectomy", "physio", PHYSIO,
            ["31 August 2021: rehabilitation after left L5-S1 microdiscectomy."], "Full strength in the left calf.", 4,
            "30 November 2021. Leg pain gone, calf strength 5 of 5. The hip now limits her.",
            "Left L5-S1 microdiscectomy on 17 August 2021.",
            ("Leg pain gone. The left hip now limits activity.", "Left calf strength 5 of 5."))
    letter(d(2022, 1, 10), "pain-specialist-duloxetine", "pain", PAIN_DOCTOR, GP, "Medicine review.",
           "The leg pain has gone since the discectomy. Hip ache and low mood remain. Pregabalin causes weight gain.",
           "Alert. Numb groin patch unchanged.", "No new scans.", "Long-term mixed pain.",
           "Change to duloxetine.", "Stop pregabalin and start duloxetine 60 mg daily.")
    script(d(2022, 1, 10), "prescription-duloxetine", "pain", PAIN_DOCTOR,
           [["Duloxetine", "60 mg", "1 capsule", "Once a day", "Until reviewed"]], "Long-term nerve pain and low mood.", "14.30 euros")


def revision_hip() -> None:
    """2022: the hip shape is finally measured, and the second arthroscopy."""
    physio(d(2021, 6, 1), d(2022, 5, 31), "daily-recovery-diary-2021-2022", "physio", PHYSIO,
           "Daily record through the disc operation and the return of hip pain.", "Work and cycle without flares.", 7)
    letter(d(2022, 2, 7), "second-opinion-referral", "sports", SPORTS, PRESERVE, "Second opinion on the left hip.",
           "Arthroscopy on 20 November 2018 helped for eight months. Platelet-rich plasma and hyaluronic acid injections did not help. The hip now gives way.",
           "Pain with extension and outward rotation. Apprehension on the front.", "MRI of 24 September 2019: thin front capsule.",
           "Persistent hip pain after arthroscopy.", "Bone shape has never been fully measured.", "Please reassess from the start.")
    film(d(2022, 3, 9), "xray-pelvis-standing", "brigid", PRESERVE, "How well does the socket cover the head?", "Pelvis",
         "Standing front view and false profile views.", "hip",
         "Left lateral centre-edge angle 21 degrees. Tonnis angle 12 degrees. Right side 26 degrees. On the 2016 film the left angle also measures 21 degrees.",
         "Borderline dysplasia of the left socket, present since at least 2016 and not reported then.")
    mri(d(2022, 3, 21), "mr-arthrogram-left-hip-2022", MSK_RADIOLOGIST, PRESERVE, "State of the labrum and capsule?", "Left hip",
        "hip",
        [["Labrum", "New tear beside the earlier repair"], ["Capsule", "Gap in the front capsule, 14 mm"], ["Cartilage", "Grade 2 wear, slightly wider"],
         ["Ligamentum teres", "Partial tear"], ["Bone rotation", "Femoral version 22 degrees, socket version 19 degrees"]], "Capsular defect and recurrent labral tear.", "3 tesla with contrast injected into the joint.")
    letter(d(2022, 4, 4), "hip-preservation-plan", "brigid", PRESERVE, GP, "Why the first operation did not last.",
           "The socket was shallow before the first operation, and the capsule was left open.",
           "Signs of instability.", "X-ray of 9 March 2022, MR arthrogram of 21 March 2022.",
           "Left hip instability with borderline dysplasia, capsular defect and labral tear.",
           "A soft tissue repair comes first. An osteotomy remains the option if it fails.", "Listed for revision arthroscopy.")
    lab(d(2022, 5, 30), "blood-tests-before-revision", PRESERVE,
        [["Haemoglobin", "12.8", "g/dL", "12.0-15.5"], ["C-reactive protein", "2", "mg/L", "below 5"],
         ["Vitamin D", "41", "nmol/L", "50-125"], ["Creatinine", "68", "umol/L", "45-90"]], "Vitamin D is slightly low.")
    surgery(d(2022, 6, 14), "surgery-revision-arthroscopy", "brigid", PRESERVE, "Left hip instability with capsular defect and labral tear.",
            "Revision left hip arthroscopy with labral and capsular reconstruction.",
            "Front capsule missing over 14 mm. Labrum thin and torn. Adhesions between labrum and capsule. Grade 2 to 3 cartilage wear.",
            "Adhesions released. Labrum rebuilt with a donor graft. Capsule rebuilt and closed.",
            "Donor tendon graft, four biocomposite suture anchors and one 2.9 mm PEEK suture anchor at the front of the capsule.", "Brace and crutches for six weeks.",
            "Capsule and labrum reconstructed.", position="Supine on a traction table.", times="08:20 to 11:50.", blood="About 80 ml.")
    history(d(2022, 6, 21), d(2022, 10, 25), "physio-history-after-revision", "physio", PHYSIO,
            ["21 June 2022: rehabilitation after revision left hip arthroscopy."], "Walk and climb stairs without giving way.", 4,
            "25 October 2022. Better walking, still unsure on stairs.",
            "Revision left hip arthroscopy on 14 June 2022.")
    letter(d(2022, 12, 6), "hip-preservation-osteotomy-advice", "brigid", PRESERVE, GP, "Six months after revision.",
           "The catching has gone but the hip still gives way on stairs and aches after walking.",
           "Apprehension less but present.", "No new films since 9 March 2022.", "Symptomatic borderline dysplasia.",
           "The bone cover must be corrected.", "Listed for left periacetabular osteotomy.")


def osteotomy_years() -> None:
    """2023 to 2024: osteotomy, clot, screw removal, sacroiliac joint."""
    lab(d(2023, 2, 20), "blood-tests-before-osteotomy", PRESERVE,
        [["Haemoglobin", "13.1", "g/dL", "12.0-15.5"], ["Ferritin", "28", "ug/L", "15-150"], ["Vitamin D", "57", "nmol/L", "50-125"],
         ["INR", "1.0", "", "0.8-1.2"]], "Fit for surgery.")
    surgery(d(2023, 3, 7), "surgery-periacetabular-osteotomy", "brigid", PRESERVE, "Left borderline acetabular dysplasia with instability.",
            "Left periacetabular osteotomy.", "Socket bone cut and turned to cover the head.",
            "Socket rotated and fixed. Lateral centre-edge angle corrected from 21 to 31 degrees.",
            "Four 4.5 mm screws.", "Partial weight of 20 kg for eight weeks.", "Dysplasia corrected.",
            anaesthetic="General anaesthetic with an epidural.", times="07:50 to 11:45.", blood="About 600 ml, cell saver used.",
            clots="Enoxaparin 40 mg daily for two weeks and stockings.")
    script(d(2023, 3, 8), "prescription-after-osteotomy", "brigid", PRESERVE,
           [["Oxycodone", "5 mg", "1 tablet", "When needed", "6 weeks"], ["Paracetamol", "1 g", "1 tablet", "Four times a day", "6 weeks"],
            ["Enoxaparin", "40 mg", "1 injection", "Once a day", "2 weeks"]], "Pain and clot prevention after osteotomy.", "62.00 euros")
    lab(d(2023, 3, 9), "blood-tests-after-osteotomy", PRESERVE,
        [["Haemoglobin", "9.6", "g/dL", "12.0-15.5"], ["Sodium", "137", "mmol/L", "135-145"], ["C-reactive protein", "88", "mg/L", "below 5"]],
        "Expected fall in haemoglobin after surgery. Iron tablets advised.")
    scan(d(2023, 3, 29), "ultrasound-calf-clot", GP, "Is there a clot?", "Left calf", "Deep veins of the left leg.",
         "A non-compressible segment in one peroneal vein. Thigh veins clear.", "Left calf deep vein thrombosis.", region="calf")
    script(d(2023, 3, 29), "prescription-rivaroxaban", "gp", GP, [["Rivaroxaban", "15 mg", "1 tablet", "Twice a day", "3 weeks"], ["Rivaroxaban", "20 mg", "1 tablet", "Once a day, after that", "10 weeks"]],
           "Calf deep vein thrombosis.", "95.40 euros")
    film(d(2023, 5, 16), "xray-pelvis-ten-weeks", "brigid", PRESERVE, "Is the bone healing?", "Pelvis", "Front and false profile views.",
         "hip", "Screws in place. Iliac cut healing. Upper pubic ramus gap still visible. Centre-edge angle 31 degrees.",
         "Healing, with a slow pubic ramus.")
    history(d(2023, 3, 14), d(2023, 8, 29), "physio-history-after-osteotomy", "physio", PHYSIO,
            ["14 March 2023: rehabilitation after left periacetabular osteotomy."], "Walk without crutches.", 3,
            "29 August 2023. Walking without crutches.",
            "Left periacetabular osteotomy on 7 March 2023.")
    physio(d(2022, 6, 15), d(2023, 3, 6), "daily-diary-revision-to-osteotomy", "physio", PHYSIO,
           "Daily record between the revision arthroscopy and the osteotomy.", "Manage stairs and a working day.", 7)
    film(d(2023, 11, 21), "xray-pelvis-eight-months", "brigid", PRESERVE, "Has everything united?", "Pelvis", "Front and false profile views.",
         "hip", "All cuts united, including the pubic ramus. Screw heads prominent at the iliac crest.",
         "United osteotomy with prominent screws.")
    letter(d(2024, 2, 13), "hip-preservation-one-year", "brigid", PRESERVE, GP, "One year after osteotomy.",
           "The hip no longer gives way. Screw heads hurt when lying on the side. Outer thigh feels numb.",
           "Stable hip. Numbness in the lateral femoral cutaneous nerve area.", "X-ray of 21 November 2023.",
           "Good result. Prominent screws.", "Screws can come out.", "Listed for screw removal.")
    surgery(d(2024, 4, 16), "surgery-screw-removal", "brigid", PRESERVE, "Painful prominent pelvic screws.", "Removal of four left pelvic screws.",
            "All four screws prominent but not broken. Bone solid.", "All four screws removed through the old scar.", "All removed.",
            "Full weight at once. Gym after two weeks.", "Screws removed.", times="14:10 to 14:55.")
    physio(d(2023, 3, 12), d(2024, 8, 31), "home-programme-diary-2023-2024", "physio", PHYSIO,
           "Daily record from the osteotomy to after the screw removal.", "Return to the gym and long walks.", 7, times=FOUR)
    mri(d(2024, 9, 17), "mri-lumbar-sacroiliac-2024", MSK_RADIOLOGIST, PAIN_DOCTOR, "Is the back pain from the disc or the sacroiliac joint?",
        "Lumbar spine and sacroiliac joints", "spine",
        [["L5-S1", "Small scar and disc height loss. No new protrusion"], ["S1 root", "Free"],
         ["Left sacroiliac joint", "Mild bone marrow swelling"], ["Right sacroiliac joint", "Normal"]],
        "No recurrent disc. Stress change at the left sacroiliac joint.")
    lab(d(2024, 10, 1), "blood-tests-inflammation", PAIN_DOCTOR,
        [["C-reactive protein", "1", "mg/L", "below 5"], ["HLA-B27", "negative", "", "negative"], ["Vitamin D", "44", "nmol/L", "50-125"]],
        "No sign of inflammatory arthritis. Vitamin D low again.")
    injection(d(2024, 10, 15), "injection-sacroiliac", "pain", PAIN_DOCTOR, "Cortisone injection: triamcinolone 40 mg", "Left sacroiliac joint",
              "Left sacroiliac joint pain.", "Pain on joint loading tests eased before she left.")
    injection(d(2024, 12, 10), "radiofrequency-sacroiliac-2024", "pain", PAIN_DOCTOR, "Radiofrequency treatment of the joint nerves",
              "Left sacroiliac joint", "Left sacroiliac joint pain.", "The groin burning is separate and was not treated.")


def stimulator_years() -> None:
    """2025 to 2026: the stimulator, its revision, and where things stand."""
    letter(d(2025, 2, 10), "pain-specialist-burning-returns", "pain", PAIN_DOCTOR, NEURO, "Burning groin pain is back.",
           "Since December 2024 the burning has returned, toward the genital area. The sacroiliac injection of 15 October 2024 helped for "
           "six weeks, and the radiofrequency of 10 December 2024 eased that pain.",
           "Allodynia in the left genitofemoral area. Old numb patch unchanged.", "Lumbar and sacroiliac MRI of 17 September 2024.",
           "Left genitofemoral and residual groin neuralgia.", "Blocks and medicines have a limited effect.",
           "Start amitriptyline 10 mg at night. Consider dorsal root ganglion stimulation.")
    script(d(2025, 2, 10), "prescription-amitriptyline", "pain", PAIN_DOCTOR, [["Amitriptyline", "10 mg", "1 tablet", "At night", "Until reviewed"]],
           "Nerve pain and sleep.", "5.20 euros")
    letter(d(2025, 2, 24), "psychologist-before-stimulator", "pain", PSYCH, PAIN_DOCTOR, "Readiness for an implant.",
           "Twelve sessions in 2020 and 2021 helped. Mood is steady.", "No severe depression.", "Not relevant.",
           "Fit for an implant.", "Expectations are realistic.", "Proceed to a trial.", "No thoughts of self-harm.")
    surgery(d(2025, 3, 18), "stimulator-trial", "neuro", NEURO, "Left groin neuralgia after nerve surgery.",
            "Trial of dorsal root ganglion stimulation, temporary leads at left T12 and L1.", "Leads placed with good cover of the painful area.",
            "Two temporary leads placed through needles.", "Temporary leads, removed after seven days.",
            "Keep the wound dry. Diary for seven days.", "Trial leads placed.", anaesthetic="Local anaesthetic with light sedation.",
            position="Prone.", times="09:00 to 10:05.", blood="Minimal.")
    letter(d(2025, 3, 25), "stimulator-trial-result", "neuro", NEURO, GP, "Result of the seven day trial.",
           "Pain fell by about 60% and she walked further and slept better.", "Wounds clean.", "Lead position was checked on screening during the trial.",
           "Successful trial.", "A permanent implant is justified.", "Listed for implant.")
    surgery(d(2025, 5, 20), "surgery-stimulator-implant", "neuro", NEURO, "Left groin neuralgia, successful trial.",
            "Implant of a dorsal root ganglion stimulator.", "Good paraesthesia cover on testing.",
            "Leads placed at left T12 and L1 and joined to a battery under the skin of the right buttock.",
            "Two leads and a rechargeable battery.", "No bending or twisting for six weeks.", "Stimulator implanted.",
            anaesthetic="Local anaesthetic with sedation.", position="Prone.", times="09:30 to 11:40.")
    film(d(2025, 5, 21), "xray-stimulator-position", "brigid", NEURO, "Where are the leads?", "Lower thoracic and lumbar spine",
         "Front and side views.", "leads", "Two leads at the left T12 and L1 openings. Battery over the right buttock.",
         "Leads well placed.")
    physio(d(2024, 9, 1), d(2025, 5, 19), "daily-pain-diary-before-stimulator", "physio", PHYSIO,
           "Daily record of sacroiliac and groin pain.", "Sit through a working day.", 7)
    history(d(2025, 7, 1), d(2025, 10, 28), "physio-history-after-implant", "physio", PHYSIO,
            ["1 July 2025: reconditioning after the stimulator implant."], "Cycle 30 km and coach on the pitch.", 7,
            "28 October 2025. Cycling 25 km and coaching twice a week.",
            "Stimulator implanted on 20 May 2025.")
    film(d(2025, 11, 10), "xray-lead-migration", "brigid", NEURO, "Has a lead moved?", "Lower thoracic and lumbar spine",
         "Front and side views.", "leads", "The L1 lead has pulled back by about one vertebral height. The T12 lead is unchanged.",
         "Migration of the L1 lead.")
    surgery(d(2025, 12, 2), "surgery-lead-revision", "neuro", NEURO, "Migrated L1 stimulator lead.", "Revision of the left L1 lead.",
            "L1 lead loose outside the opening. Battery and T12 lead sound.", "L1 lead replaced and anchored.", "One new lead and anchor.",
            "No bending or lifting for six weeks.", "Lead replaced.", position="Prone.", times="11:00 to 12:10.")
    letter(d(2026, 2, 3), "neurosurgeon-after-revision", "neuro", NEURO, GP, "Two months after the lead revision.",
           "Cover is back. Burning is much less.", "Wounds healed.", "No new scans.", "Working stimulator.",
           "Good result again.", "Review in one year.")
    film(d(2026, 4, 14), "xray-pelvis-2026", "brigid", PRESERVE, "Is arthritis developing?", "Pelvis", "Standing front view.",
         "hip", "Correction held, centre-edge angle 31 degrees. Slight joint space narrowing at the top, Tonnis grade 1.",
         "Early osteoarthritis of the left hip.")
    scan(d(2026, 5, 5), "ultrasound-iliopsoas-2026", SPORTS, "Why does the front of the hip snap?", "Left front hip",
         "Iliopsoas tendon at rest and moving.", "Thickened iliopsoas tendon with a snap over the pelvis. Small bursa.",
         "Iliopsoas tendinopathy with internal snapping.")
    injection(d(2026, 5, 19), "injection-iliopsoas", "sports", SPORTS, "Cortisone injection: triamcinolone 20 mg", "Left iliopsoas bursa",
              "Iliopsoas tendinopathy with internal snapping.", "Given for the snapping and front pain.")
    injection(d(2026, 6, 16), "radiofrequency-sacroiliac-2026", "pain", PAIN_DOCTOR, "Radiofrequency treatment of the joint nerves, repeated",
              "Left sacroiliac joint", "Left sacroiliac joint pain.",
              "Repeated as the pain came back in spring 2026. Stimulator switched off first and the maker's advice followed.")
    lab(d(2026, 9, 8), "blood-tests-yearly-2026", GP,
        [["Haemoglobin", "13.4", "g/dL", "12.0-15.5"], ["Vitamin D", "68", "nmol/L", "50-125"], ["ALT", "19", "U/L", "below 35"],
         ["Creatinine", "70", "umol/L", "45-90"]], "All normal.")
    physio(d(2025, 5, 27), d(2026, 12, 11), "daily-diary-with-stimulator", "physio", PHYSIO,
           "Daily record since the stimulator implant.", "Cycle, coach and work without flares.", 7, times=FOUR)
    letter(d(2026, 12, 18), "gp-ten-year-summary", "gp", GP, PAIN_DOCTOR, "Summary of ten years of care.",
           "Injured on 15 October 2016. Operations: " + "; ".join(name for _, name in OPERATIONS) +
           ". What helped most: the osteotomy, the discectomy and the stimulator. What did not help: platelet-rich plasma, hyaluronic acid "
           "and gabapentin. What helped for a while: the first arthroscopy, the nerve operation and the cortisone injections.",
           f"Walks evenly. Left hip bending {bending(d(2026, 12, 18))} degrees.", "Latest X-ray 14 April 2026: early osteoarthritis.",
           "Long-term mixed hip, nerve and back pain.", "Stable. A hip replacement may be needed in later life.",
           "Continue duloxetine, amitriptyline and vitamin D. Review in six months.")


# reports of the reviews and short spells in between: (day, place, author, what was reported, assessment, advice)
REVIEWS = [
    (d(2017, 5, 15), "sports", SPORTS, "Much better eight weeks after the adductor injection.", "The tendon has settled.",
     "Full training. Keep up the adductor strength work."),
    (d(2018, 3, 13), "brigid", HERNIA, "Six weeks after the mesh repair. Pubic pain is less. Deep hip ache remains.",
     "Wounds healed. The repair has done its part.", "Build up cycling and swimming. Look at the hip if the ache stays."),
    (d(2018, 12, 4), "meridian", HIP, "Two weeks after arthroscopy. The adhesive dressing blistered the skin.",
     "Wounds are fine apart from the blisters.", "Non-adhesive dressings from now on. Continue on crutches as planned."),
    (d(2021, 9, 28), "neuro", NEURO, "Six weeks after discectomy. The leg pain has gone.", "Wound healed. Good early result.",
     "Stop tramadol. Start lifting light loads and build up."),
    (d(2022, 7, 26), "brigid", PRESERVE, "Six weeks after revision arthroscopy. The catching has gone.",
     "The reconstruction is doing well.", "Stop the brace and crutches. No running yet."),
    (d(2023, 4, 25), "brigid", PRESERVE, "Seven weeks after osteotomy. Calf swelling has settled.",
     "Healing as expected on blood thinning treatment.", "Continue rivaroxaban until the end of June and keep to partial weight."),
    (d(2025, 7, 1), "neuro", NEURO, "Six weeks after the stimulator implant.", "Wounds healed. Stimulator programmed.",
     "Start reconditioning with the physiotherapist."),
    (d(2026, 8, 25), "pain", PAIN_DOCTOR,
     "Function is good. The iliopsoas injection of 19 May 2026 and the radiofrequency of 16 June 2026 both helped.",
     "The injection is beginning to wear off.", "No further injection now. Keep up the strength work."),
]


def reviews() -> None:
    for day, place, author, said, assessment, advice in REVIEWS:
        letter(day, f"review-note-{place}", place, author, GP, "Planned review.", said,
               f"Left hip bending {bending(day)} degrees.", "No new scans at this visit.", f"Current main problem: {phase(day)[1]}.",
               assessment, advice)


def documents() -> dict[str, str]:
    assert PHASES == sorted(PHASES)
    DOCUMENTS.clear()
    SCANS.clear()
    for part in (onset, hernia_and_first_hip, nerve_and_back, revision_hip, osteotomy_years, stimulator_years, reviews):
        part()
    return {name: with_earlier(name, body) for name, body in sorted(DOCUMENTS.items())}


def main() -> None:
    import pdfplumber

    make_pdfs = importlib.import_module("make_pdfs")
    t.shared.NOTICE = NOTICE
    t.shared.STYLE += "h2, .caps { break-after: avoid; }"
    built = documents()
    make_pdfs.build(make_pdfs.PATIENTS / "maya", built)
    sizes = {}
    for name in built:
        with pdfplumber.open(make_pdfs.PATIENTS / "maya" / f"{name}.pdf") as pdf:
            sizes[name] = len(pdf.pages)
    print(f"{len(sizes)} PDFs, {sum(sizes.values())} pages")
    for low, high in ((1, 3), (4, 20), (21, 100), (101, 500), (501, 10**6)):
        print(f"  {low}-{high} pages: {sum(low <= n <= high for n in sizes.values())}")
    for name, pages in sorted(sizes.items(), key=lambda item: -item[1])[:12]:
        print(f"  {pages} {name}")


if __name__ == "__main__":
    main()

"""Sara Sample's made-up story: left lower back and pelvis, 2018 to 2024. A fixed seed, so every build reads the same."""

from __future__ import annotations

import datetime as dt
import random

import templates as t

SARA = {"clinic": "Northbay Sports Clinic", "address": "1 Example Quay, Northbay", "name": "Sara Sample",
        "born": "12 August 1994", "number": "NB-0002"}
HARBOUR = {**SARA, "clinic": "Harbour Physio", "address": "7 Sample Street, Northbay", "number": "HP-0311"}

DOCTOR = "Dr Ellis Grey, sports doctor"
PHYSIO = "Sam Holt, physiotherapist"
ACUPUNCTURIST = "Min Seo Park, Korean medicine practitioner"
HARBOUR_PHYSIO = "Jo Marsh, physiotherapist"
RADIOLOGIST = "Dr Kim Vale, radiologist"
LABORATORY = "Dr Ari Stone, laboratory doctor"
SPOT = "the spot just above the left iliolumbar ligament"

HEALTH = {
    "allergies": "Penicillin, which gave her a rash. No known allergy to latex or contrast dye.",
    "insurance": "Northbay Mutual, policy NM-000482. Covers 20 physiotherapy visits a year and injections ordered by a "
                 "doctor. She pays for further visits herself.",
    "illnesses": "Mild asthma since childhood. Anti-inflammatory tablets have never affected it. No diabetes, blood pressure, rheumatic or bleeding disease.",
    "medicines": "Salbutamol inhaler when needed.",
    "earlier": "Left ankle sprain in 2012. No operations and no fractures.",
    "family": "Her mother has rheumatoid arthritis.",
    "pregnancy": "Not pregnant and not breastfeeding.",
    "implants": "None.",
    "lifestyle": "Office work, sitting most of the day. Gym since January 2018. Does not smoke. Drinks alcohol rarely.",
    "contact": "Kim Sample, sister.",
    "doctor": "Dr Jo Berg.",
    "consent": "Given for treatment and for sharing records with her family doctor.",
}


WITH_VITAMIN_D = "Salbutamol inhaler when needed. Vitamin D 800 IU daily since July 2022."

NO_RED_FLAGS = ("No night pain that does not ease, no numbness in the saddle area, no bladder or bowel change, no fever, "
                "no unexplained weight loss.")


def score(pain: int) -> str:
    return f"Oswestry Disability Index {min(68, pain * 7 + 4)}% (0% is no difficulty)."


def injection_record(day: dt.date, what: str) -> dict[str, str]:
    code = "TA" if what.startswith("Cortisone") else "DX"
    return {
        "consent": "Written consent given.",
        "risks": "Infection, bleeding, pain flare, and no effect.",
        "guidance": "Ultrasound guided.",
        "batch": f"{code}-{day:%y%m%d}",
        "aftercare": "No heavy loading for one week. Contact the clinic if there is fever, redness or swelling.",
        "reaction": random.Random(f"{day}{what}").choice([
            "None in the 15 minutes after.", "Mild soreness at the site, settled within 15 minutes.",
            "Felt light-headed for a few minutes, then well."]),
    }


def health(**changed: str) -> t.Health:
    return {**HEALTH, **changed}

NO_LIFTING = "Office work, standing up every 30 minutes. May walk. No gym lifting, running or jumping."


def work_and_sport(day: dt.date) -> str:
    if day == FLARE_DAY:
        return "Two days at home, then office work. No lifting of any kind until the next review."
    if day >= dt.date(2023, 11, 15):
        return "Office work. May walk and use light weights in the gym. No heavy deadlifts."
    if day >= dt.date(2023, 8, 9):
        return "Office work. May walk and do the programme. No gym weights yet."
    if day >= dt.date(2022, 6, 15):
        return NO_LIFTING
    if day >= dt.date(2022, 3, 23):
        return "Office work. No lifting while the pain is spreading. May walk."
    if day >= dt.date(2022, 1, 19):
        return "Office work. No lifting for two weeks, then only light weights."
    return "Office work as usual. May train with lower weights. No heavy lifting."


def long_date(day: dt.date) -> str:
    return f"{day.day} {day:%B %Y}"


def weekly(first: dt.date, last: dt.date, skip: tuple[dt.date, ...] = ()) -> list[dt.date]:
    days = [first + dt.timedelta(weeks=n) for n in range((last - first).days // 7 + 1)]
    return [day for day in days if day not in skip]


# Injections and needle sessions with a fixed date: what was done, where, and how it went by the next visit.
EVENTS: dict[dt.date, tuple[str, str, str]] = {
    dt.date(2022, 7, 6): ("Cortisone injection: triamcinolone 20 mg", "Left iliolumbar ligament", "good"),
    dt.date(2022, 8, 17): ("Cortisone injection: triamcinolone 20 mg", "Left trochanteric bursa", "good"),
    dt.date(2022, 10, 5): ("Cortisone injection: triamcinolone 20 mg", "Left ischial bursa", "none"),
    dt.date(2022, 11, 9): ("Korean acupuncture, first session", "Lower back and " + SPOT, "good"),
    dt.date(2022, 11, 23): ("Acupotomy, first session", SPOT.capitalize(), "flare"),
    dt.date(2022, 12, 7): ("Cortisone injection: triamcinolone 20 mg", "Left iliopsoas bursa", "some"),
    dt.date(2023, 1, 18): ("Prolotherapy, session 1: dextrose 15%", "Pubic symphysis and pubic bone", "flare"),
    dt.date(2023, 2, 22): ("Prolotherapy, session 2: dextrose 15%", "Left sacroiliac and iliolumbar ligaments", "some"),
    dt.date(2023, 3, 8): ("Shockwave therapy, session 1 of 3: 2.0 bar, 2000 pulses", "Left gluteal tendons", "some"),
    dt.date(2023, 3, 15): ("Shockwave therapy, session 2 of 3: 2.2 bar, 2000 pulses", "Left gluteal tendons", "some"),
    dt.date(2023, 3, 22): ("Shockwave therapy, session 3 of 3: 2.2 bar, 2000 pulses", "Left gluteal tendons", "good"),
    dt.date(2023, 4, 5): ("Prolotherapy, session 3: dextrose 15%", "Pubic bone and left pelvic ligaments", "good"),
    dt.date(2023, 5, 17): ("Prolotherapy, session 4: dextrose 15%", "Left iliolumbar and sacrotuberous ligaments", "good"),
}
FLARE_DAY = dt.date(2023, 7, 12)

# The exercise programmes: from which day, what it was, and whether it worked.
PROGRAMMES = [
    (dt.date(2022, 6, 29), "no exercise programme yet, only gentle walking", True),
    (dt.date(2022, 7, 20), "programme 1: bridges, dead bugs and front planks", False),
    (dt.date(2022, 9, 21), "programme 2: clamshells, side planks and hip hinges", False),
    (dt.date(2023, 1, 4), "programme 3: hip hinges and split squats with body weight only", False),
    (dt.date(2023, 8, 9), "programme 4: slow graded loading, starting with breathing, holds and short walks", True),
]

HANDS_ON = [
    ("Manual therapy: soft tissue release", "Left gluteal muscles and lower back"),
    ("Manual therapy: gentle mobilisation", "Left sacroiliac joint"),
    ("Manual therapy: pressure release", "Left deep hip rotators"),
    ("Manual therapy: mobilisation", "Thoracic spine and lower ribs"),
    ("Manual therapy: muscle energy technique", "Pubic symphysis and inner thigh"),
    ("Manual therapy: soft tissue work", "Left side of the pelvis and outer thigh"),
]
SYMPTOMS = [
    "pain deep in the left lower back", "an ache across the whole pelvis", "pain on the side of the left hip",
    "pain radiating from the buttock down the back of the left leg", "tingling in the left calf",
    "tightness between the shoulder blades", "a sharp pain at the pubic bone when turning in bed",
    "burning along the left side of the pelvis", "a heavy feeling in the left leg after sitting",
]
TRIGGERS = [
    "sitting at work for more than half an hour", "standing on the left leg to get dressed", "walking uphill",
    "lying on the left side", "getting out of the car", "carrying shopping", "climbing stairs", "riding a long way on the bus",
]
SLEEP = [
    "Sleep was broken on most nights.", "Sleep was fair.", "She woke once or twice from hip pain.",
    "She slept through most nights.", "Turning over in bed woke her.",
]
EFFECTS = {
    "good": ("helped: she had several easier days", "The last treatment helped."),
    "some": ("helped a little for two or three days", "Slightly better, not a lasting change."),
    "none": ("made no difference", "No improvement from the last treatment."),
    "flare": ("flared the pain for several days before it settled", "Worse after the last treatment."),
}
SPOT_LINES = [
    f"Pressing {SPOT} brought on the whole pattern, down to the leg.",
    f"Pressing {SPOT} calmed the leg and pelvis pain for a few minutes.",
    f"{SPOT.capitalize()} was very tender and reproduced the buttock pain.",
    f"{SPOT.capitalize()} was quiet today and pressing it changed little.",
]


# Days that also have a physiotherapy report: pain, hip bending and straight leg raise must read the same in both.
MEASURED = {dt.date(2023, 8, 9): (6, 90, 55), dt.date(2024, 3, 13): (2, 115, 75)}

# What the clinician says at a visit about a scan or test.
REVIEWS = {
    dt.date(2022, 6, 29): "The MRI of 20 June 2022 and Dr Noa Lind's letter of 27 June 2022 were explained to her: mild disc "
                          "bulges without clear nerve compression, and mild irritation at the pubic symphysis and outer left hip. Blood tests requested.",
    dt.date(2022, 7, 6): "Blood tests of 1 July 2022 show no sign of inflammatory disease (CRP 1, ESR 7). Vitamin D is low at 41: advised vitamin D 800 IU daily.",
    dt.date(2022, 8, 10): "Ultrasound today: left trochanteric bursitis with mild gluteal tendinopathy.",
    dt.date(2023, 7, 19): "Ultrasound today: no tear and no new injury after the flare.",
}


def examine(rng: random.Random, pain: int, measured: tuple[int, int, int] | None = None) -> str:
    hip = 125 - pain * 6 + rng.randrange(-4, 5)
    raise_ = 85 - pain * 5 + rng.randrange(-4, 5)
    if measured:
        _, hip, raise_ = measured
    nerve = ("Straight leg raise reproduces leg symptoms; sciatic nerve irritation is suspected, not confirmed."
             if pain >= 6 else "Straight leg raise gives hamstring stretch only.")
    gait = rng.choice(["Walks with a short step on the left.", "Walks normally.", "Shifts weight to the right when standing.",
                       "Single-leg stance on the left is unsteady.", "The left side of the pelvis drops on one leg."])
    return (f"Left hip bending {hip} degrees. Straight leg raise {raise_} degrees. {nerve} {gait} "
            f"{rng.choice(SPOT_LINES)} Reflexes and strength in the legs are equal.")


def northbay_history() -> list[str]:
    rng = random.Random(2021)
    visits: list[str] = []

    early = [
        (dt.date(2021, 9, 15), "First visit", "Pain in the left lower back and pelvis came back after lifting a semi-heavy "
         "weight. In 2018 a similar problem settled in six months with manual and exercise therapy at Harbour Physio. She "
         "wants to keep training.", 4, "Likely a recurrence of the 2018 problem. Advised to lower the weights.",
         [("Manual therapy: soft tissue release", "Left lower back and pelvis"),
          ("Ibuprofen 400 mg, up to three times a day with food for 7 days.", "By mouth")]),
        (dt.date(2021, 11, 10), "Follow-up", "She has kept training through the pain. The side of the left hip now hurts too. "
         "The tablets helped for a week only.", 5, "Worse since September. Training load is too high. X-ray requested.",
         [("X-ray requested.", "Lumbar spine and pelvis"), ("Advised to stop heavy lifting.", "Whole body")]),
        (dt.date(2022, 1, 19), "Follow-up", "Still training four times a week. Pain has spread across the pelvis. The X-ray of "
         "24 November 2021 was explained to her.", 5, "No bone injury on the X-ray. The soft tissues are overloaded.",
         [("Manual therapy: pelvic mobilisation", "Left sacroiliac joint"),
          ("Advised two weeks of rest from lifting.", "Whole body")]),
        (dt.date(2022, 3, 23), "Follow-up", "She rested for one week only. New pain in the thoracic region and down the left "
         "leg.", 6, "Spreading pain. Warned that training on pain is making it worse.",
         [("Manual therapy: soft tissue work", "Thoracic spine and left hip"),
          ("Naproxen 250 mg, one tablet twice a day for 10 days.", "By mouth")]),
        (dt.date(2022, 6, 15), "Follow-up", "After nine months of training on the pain she can no longer train. Radiating pain "
         "down the left leg, tingling in the calf, pain all over the pelvis.", 8, "Marked worsening with signs of nerve "
         "irritation. MRI of the lumbar spine and pelvis requested. All lifting stopped.",
         [("MRI requested.", "Lumbar spine and pelvis"), ("Gabapentin 300 mg at night, to be reviewed in four weeks.", "By mouth"),
          ("Paracetamol 500 mg, 2 tablets up to four times a day for 2 weeks.", "By mouth"),
          ("Referred to Dr Noa Lind, orthopaedic doctor.", "Lower back and pelvis")]),
    ]
    for day, kind, says, pain, notes, treatments in early:
        visits.append(t.visit(day, DOCTOR, kind, says=f"{says} Today the pain is {pain} of 10. {rng.choice(SLEEP)}",
                              examination=examine(rng, pain), notes=notes, treatments=treatments,
                              follow_up="Come back after the next step, or sooner if the pain gets worse.",
                              onset="Pain returned in September 2021 while lifting a semi-heavy weight at the gym."
                              if kind == "First visit" else "",
                              red_flags=NO_RED_FLAGS if kind == "First visit" or pain >= 8 else "", score=score(pain), status=work_and_sport(day)))

    days = weekly(dt.date(2022, 6, 29), dt.date(2024, 3, 13),
                  skip=(dt.date(2022, 12, 28), dt.date(2023, 8, 2), dt.date(2023, 12, 27)))
    last_day, last_done, last_effect = dt.date(2022, 6, 15), "start of gabapentin", "some"
    for index, day in enumerate(days):
        start, programme, works = [p for p in PROGRAMMES if p[0] <= day][-1]
        phase_pain = 7 if day < dt.date(2022, 11, 1) else 6 if day < dt.date(2023, 4, 1) else 5
        if day >= dt.date(2023, 8, 9):
            phase_pain = max(2, 6 - (day - dt.date(2023, 8, 9)).days // 45)
        pain = phase_pain + {"good": -1, "some": 0, "none": 0, "flare": 2}[last_effect]
        if day == FLARE_DAY:
            pain = 8
        pain = max(1, min(9, pain))
        if day in MEASURED:
            pain = MEASURED[day][0]
        told, verdict = EFFECTS[last_effect]
        first, second = rng.sample(SYMPTOMS, 2)

        says = (f"The {last_done} on {long_date(last_day)} {told}. Since then she has had {first} and {second}. It is worst "
                f"when {rng.choice(TRIGGERS)}. {rng.choice(SLEEP)} Today the pain is {pain} of 10.")
        if day == FLARE_DAY:
            says = ("She went back to lifting too fast this week and did two heavy sets of deadlifts. Sharp pain in the left "
                    f"lower back and down the leg since. Today the pain is {pain} of 10.")
        notes = f"{verdict} "
        if day == start and programme.startswith("programme"):
            notes += f"Starting {programme}. "
        elif not works and pain >= 6:
            notes += f"She cannot tolerate {programme}; it is failing and will be changed. "
        elif works and programme.startswith("programme 4"):
            notes += f"Tolerating {programme}. Loading goes up only if the next day is calm. "
        else:
            notes += f"Current plan: {programme}. "
        complaint = "sharp pain in the left lower back and down the leg" if day == FLARE_DAY else first
        notes += f"Compared with the last visit, the main complaint is now {complaint}."
        if day in REVIEWS:
            notes += f" {REVIEWS[day]}"

        event = EVENTS.get(day)
        if event:
            done, area, effect = event
            treatments = [(done + ".", area)]
            short = done.split(":")[0].split(",")[0]
            seen_by = ACUPUNCTURIST if "Acu" in done or "acu" in done else DOCTOR
        else:
            hands, area = HANDS_ON[index % len(HANDS_ON)]
            treatments = [(hands + ".", area)]
            short, seen_by = "manual therapy", PHYSIO
            effect = rng.choices(["good", "some", "none", "flare"], weights=(4, 4, 2, 1))[0]
            if day >= dt.date(2022, 11, 9) and index % 4 == 1:
                kind = "Korean acupuncture" if index % 8 == 1 else "acupotomy"
                treatments = [(kind.capitalize() + ".", "At " + SPOT)]
                short, seen_by = kind, ACUPUNCTURIST
            if day >= dt.date(2023, 8, 9):
                effect = rng.choices(["good", "some", "none"], weights=(6, 3, 1))[0]
        if day == FLARE_DAY:
            treatments = [("Celecoxib 200 mg once a day for 14 days.", "By mouth"), ("Ultrasound requested.", "Left hip")]
            short, seen_by, effect = "new prescription", DOCTOR, "some"
        if day == dt.date(2022, 8, 3):
            treatments.append(("Ultrasound requested.", "Left hip"))
        home = "programme paused until the next review" if day == FLARE_DAY else programme
        treatments.append((f"Home: {home}.", "Lower back, pelvis and hips"))

        record = injection_record(day, event[0]) if event and event[0].startswith(("Cortisone", "Prolotherapy")) else None
        visits.append(t.visit(day, seen_by, "Follow-up", says=says, examination=examine(rng, pain, MEASURED.get(day)), notes=notes,
                              treatments=treatments, injection=record, red_flags=NO_RED_FLAGS if day == FLARE_DAY else "",
                              follow_up="Discharged today. Comes back if it flares." if day == days[-1] else "Next week.",
                              score=score(pain) if index % 4 == 0 else "",
                              status=work_and_sport(day) if index % 4 == 0 or day in (start, FLARE_DAY) else ""))
        last_day, last_done, last_effect = day, short if short.startswith("Korean") else short[0].lower() + short[1:], effect
    return visits


def harbour_history() -> list[str]:
    rng = random.Random(2018)
    visits = [t.visit(
        dt.date(2018, 3, 14), HARBOUR_PHYSIO, "First visit",
        says="She started at the gym in January and lifted too heavy. Pain in the left lower back and pelvis began during a "
             "deadlift session last week. Today the pain is 6 of 10.",
        examination="Left lower back and buttock tender. Bending forward painful. Legs: strength and reflexes equal.",
        notes="Overload of the left lower back and pelvis in a beginner.",
        treatments=[("Manual therapy: soft tissue release.", "Left lower back"), ("No lifting for four weeks.", "Whole body")],
        follow_up="Next week.", onset="Last week, during a deadlift session at the gym, lifting too heavy as a beginner.",
        red_flags=NO_RED_FLAGS, score=score(6),
        status="May work. No gym lifting for four weeks.")]
    last = dt.date(2018, 3, 14)
    for index, day in enumerate(weekly(dt.date(2018, 3, 21), dt.date(2018, 9, 12))):
        pain = max(0, 6 - index // 4)
        hands, area = HANDS_ON[index % 3]
        stage = "breathing and bridges" if index < 8 else "hip hinges and split squats" if index < 17 else "light deadlifts"
        visits.append(t.visit(
            day, HARBOUR_PHYSIO, "Follow-up",
            says=f"After the session on {long_date(last)} she felt {rng.choice(['looser', 'a bit sore', 'clearly better'])}. "
                 f"Pain is {pain} of 10, most when {rng.choice(TRIGGERS)}.",
            examination=f"Bending forward {'still sore' if pain > 2 else 'comfortable'}. "
                        f"{rng.choice(['Buttock tender.', 'Lower back relaxed.', 'Hip movement improving.'])}",
            notes="Steady improvement." if index % 5 else "Slower week, same plan.",
            treatments=[(hands + ".", area), (f"Exercise therapy: {stage}.", "Lower back and hips")],
            follow_up="Discharged today." if day == dt.date(2018, 9, 12) else "Next week."))
        last = day
    return visits


def documents() -> dict[str, str]:
    d = dt.date
    return {
        "2018-09-12-harbour-clinic-history": t.clinic_history(
            HARBOUR, long_date(d(2018, 9, 12)), HARBOUR_PHYSIO, health=health(),
            diagnoses=["14 March 2018: overload of the left lower back and pelvis."],
            goals="Daily life without pain, then return to the gym.",
            visits=harbour_history(), discharge="12 September 2018. Pain free after six months. Return to lifting gradually.",
            status="May work and train. Adds weight to lifts slowly."),
        "2018-09-12-harbour-physiotherapy-report": t.physio_report(
            HARBOUR, long_date(d(2018, 9, 12)), HARBOUR_PHYSIO, health=health(),
            assessment="14 March 2018. Left lower back and pelvis pain after lifting too heavy.",
            goals="Daily life without pain, then return to the gym.",
            sessions=[t.session("14 March 2018", "Pain 6 of 10.", "Bending forward painful.", "Manual therapy.",
                                "Sore that evening.", "Weekly."),
                      t.session("12 September 2018", "No pain.", "Full movement.", "Final review.", "Good.", "Discharge.")],
            exercises=[["Bridge", "3 x 10", "Daily"], ["Hip hinge", "3 x 8", "Three times a week"]],
            movements=["Hip bending", "Straight leg raise"],
            measures=[["14 March 2018", "6", "Not measured", "Not measured"], ["12 September 2018", "0", "Normal", "Normal"]]),
        "2021-11-24-x-ray-report": t.xray_report(
            SARA, long_date(d(2021, 11, 24)), RADIOLOGIST, health=health(), referred_by=DOCTOR, question="Is there a bone injury?",
            body_part="Lumbar spine and pelvis", views="Front and side of the lumbar spine, front of the pelvis.",
            earlier="None.", findings="Disc heights are kept. No fracture. Hip and sacroiliac joints look normal.",
            conclusion="No bone injury seen."),
        "2022-06-20-mri-lumbar-spine": t.mri_report(
            SARA, long_date(d(2022, 6, 20)), RADIOLOGIST, health=health(), referred_by=DOCTOR, question="Is a nerve root compressed?",
            body_part="Lumbar spine", technique="1.5 tesla. Sagittal and axial sequences. No contrast.",
            earlier="X-ray of 24 November 2021.",
            findings=[["L4-L5 disc", "Mild bulge."], ["L5-S1 disc", "Mild bulge, slightly to the left."],
                      ["Nerve roots", "No clear compression."], ["Left iliolumbar ligament", "Mildly thickened."]],
            conclusion="Mild disc bulges without clear nerve root compression. The MRI does not explain the leg pain."),
        "2022-06-20-mri-pelvis": t.mri_report(
            SARA, long_date(d(2022, 6, 20)), RADIOLOGIST, health=health(), referred_by=DOCTOR, question="What explains the pelvis pain?",
            body_part="Pelvis, mainly left", technique="1.5 tesla. Coronal and axial sequences. No contrast.",
            earlier="X-ray of 24 November 2021.",
            findings=[["Pubic symphysis", "Mild bone marrow oedema."], ["Left trochanteric bursa", "Small amount of fluid."],
                      ["Left gluteus medius tendon", "Mild tendinopathy."], ["Sacroiliac joints", "Normal."]],
            conclusion="Mild irritation at the pubic symphysis and at the outer left hip."),
        "2022-06-15-prescription": t.prescription(
            SARA, long_date(d(2022, 6, 15)), DOCTOR, health=health(),
            medicines=[["Gabapentin", "300 mg", "1 capsule", "At night", "4 weeks"],
                       ["Paracetamol", "500 mg", "2 tablets", "Up to four times a day", "2 weeks"]],
            reason="Radiating pain in the left leg and pelvis.", collected="15 June 2022", price="164 SEK"),
        "2022-06-27-doctor-letter": t.doctor_letter(
            SARA, long_date(d(2022, 6, 27)), "Dr Noa Lind, orthopaedic doctor", to=DOCTOR,
            health=health(medicines="Gabapentin 300 mg at night, paracetamol, salbutamol inhaler."),
            reason="Left lower back, pelvis and leg pain.",
            history="Lifting injury in 2018, recovered. Returned in September 2021 and worsened over nine months of training.",
            red_flags=NO_RED_FLAGS,
            examination="Tender over the left iliolumbar ligament and outer hip. Reflexes equal.",
            diagnosis="27 June 2022: long-term left lumbopelvic pain. Sciatic nerve irritation suspected, not confirmed.",
            scans="MRI of 20 June 2022: mild disc bulges, no clear nerve compression. Mild irritation at the pubic symphysis.",
            assessment="Sciatic nerve irritation is possible near the iliolumbar region but cannot be confirmed. No surgery.",
            request="Targeted injections and a graded exercise programme."),
        "2022-07-04-lab-results": t.lab_results(
            SARA, long_date(d(2022, 7, 4)), LABORATORY, health=health(), sampled="1 July 2022", ordered_by=DOCTOR,
            results=[["CRP", "1", "mg/L", "below 5"], ["ESR", "7", "mm/h", "below 20"],
                     ["Vitamin D", "41", "nmol/L", "50-125"], ["Haemoglobin", "128", "g/L", "117-153"]],
            comment="Taken to look for inflammatory disease."),
        "2022-08-10-ultrasound-left-hip": t.ultrasound_report(
            SARA, long_date(d(2022, 8, 10)), RADIOLOGIST, health=health(), referred_by=DOCTOR, question="Is the outer hip bursa inflamed?",
            body_part="Left hip", examined="Trochanteric bursa and gluteal tendons.",
            findings="Bursa thickened with a little fluid. Gluteus medius tendon mildly thickened.",
            conclusion="Left trochanteric bursitis with mild gluteal tendinopathy."),
        "2023-07-19-ultrasound-left-hip": t.ultrasound_report(
            SARA, long_date(d(2023, 7, 19)), RADIOLOGIST, health=health(), referred_by=DOCTOR, question="Is there a new tear after lifting?",
            body_part="Left hip", examined="Gluteal tendons, hamstring origin and bursae.",
            findings="No tear. No bursa fluid. Gluteus medius tendon unchanged since 10 August 2022.",
            conclusion="No new injury seen after the flare."),
        "2023-07-12-prescription": t.prescription(
            SARA, long_date(d(2023, 7, 12)), DOCTOR, health=health(medicines=WITH_VITAMIN_D),
            medicines=[["Celecoxib", "200 mg", "1 capsule", "Once a day", "14 days"]],
            reason="Flare after returning to heavy lifting.", collected="12 July 2023", price="97 SEK"),
        "2024-03-13-northbay-clinic-history": t.clinic_history(
            SARA, long_date(d(2024, 3, 13)), DOCTOR,
            health=health(medicines=WITH_VITAMIN_D, earlier="Left ankle sprain in 2012. Left lower back and pelvis pain in 2018, recovered after six "
                                  "months at Harbour Physio. No operations and no fractures."),
            diagnoses=[
                "March 2018: overload of the left lower back and pelvis, recovered (Harbour Physio).",
                "15 September 2021: recurrence of left lower back and pelvis pain.",
                "27 June 2022: long-term left lumbopelvic pain. Sciatic nerve irritation suspected, not confirmed.",
                "10 August 2022: left trochanteric bursitis with mild gluteal tendinopathy.",
            ],
            goals="Sit for an hour, walk for 45 minutes, and lift light weights without a flare.",
            visits=northbay_history(),
            discharge="13 March 2024. Much better, not fully gone. Continues programme 4 and comes back if it flares.",
            status="May work as usual and lift light weights, adding load slowly. No heavy deadlifts yet."),
        "2024-03-13-physiotherapy-report": t.physio_report(
            SARA, long_date(d(2024, 3, 13)), PHYSIO, health=health(),
            assessment="9 August 2023. Three earlier exercise programmes failed. Started again from breathing and holds.",
            goals="Sit for an hour, walk for 45 minutes, and lift light weights without a flare.",
            sessions=[t.session("9 August 2023", "Sensitive after the July flare.", "Cannot stand on the left leg for 10 s.",
                                "Breathing and holds.", "Calm the next day.", "Add short walks."),
                      t.session("15 November 2023", "Fewer flares.", "Stands on the left leg for 30 s.",
                                "Hip hinge with no weight.", "Coped well.", "Add a light weight."),
                      t.session("13 March 2024", "Much better.", "Deadlift with 20 kg without pain.", "Review.",
                                "Good.", "Carry on alone.")],
            exercises=[["Breathing with hold", "5 breaths x 3", "Daily"], ["Side-lying hold", "3 x 20 s", "Daily"],
                       ["Hip hinge", "3 x 8", "Three times a week"]],
            movements=["Hip bending", "Straight leg raise"],
            measures=[[long_date(day), str(pain), f"{hip} degrees", f"{leg} degrees"]
                      for day, (pain, hip, leg) in MEASURED.items()]),
        "2024-03-18-doctor-letter": t.doctor_letter(
            SARA, long_date(d(2024, 3, 18)), DOCTOR, to="Dr Jo Berg, family doctor", reason="Summary after treatment.",
            health=health(medicines=WITH_VITAMIN_D),
            history="Weekly treatment from June 2022: cortisone injections, prolotherapy, shockwave, acupuncture, acupotomy, "
                    "manual therapy and four exercise programmes.",
            red_flags=NO_RED_FLAGS,
            examination="Mild tenderness above the left iliolumbar ligament. Full movement.",
            diagnosis="13 March 2024: long-term left lumbopelvic pain, much improved.",
            scans="MRI of June 2022 and ultrasound of July 2023: no tear and no clear nerve compression.",
            assessment="Long-term left lumbopelvic pain, much improved. Sciatic involvement never confirmed.",
            request="No further referral now."),
    }

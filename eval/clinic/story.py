"""Turns one patient's facts (roster.py) into their documents. Seeded by patient number, so every build reads the same."""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass, field

import sara
import templates as t

from rehab import Phase
from sara import long_date

SCANS = {"MRI": t.mri_report, "X-ray": t.xray_report, "Ultrasound": t.ultrasound_report}
MRI_HOW = "1.5 tesla. Sagittal, coronal and axial sequences. No contrast."
ULTRASOUND_HOW = "Scanned at rest and while moving."
LIMB_RED_FLAGS = ("No night pain that does not ease, no new numbness or weakness, no calf swelling, no fever, "
                  "no unexplained weight loss.")
TOLD = {"good": "helped", "some": "helped a little", "none": "made no difference", "flare": "made it worse for a few days"}
RESPONSE = {"good": "Several easier days after.", "some": "Helped a little.", "none": "No change.",
            "flare": "Sore for a few days after."}
TEAM = "Assistant: Dr Ash Lee. Anaesthetist: Dr Rin Ward."


@dataclass(frozen=True)
class Kind:
    """One injury type: the words and measures its visits are written from. {side} is left or right."""

    diagnosis: str
    area: str
    symptoms: list[str]
    triggers: list[str]
    signs: list[str]
    hands_on: list[tuple[str, str]]
    stages: list[str]
    status: list[str]  # early, middle, late
    goals: str
    measure: tuple[str, int, int, str]  # label, at the start, at the goal, unit
    score: tuple[str, int, int]  # name, at the start, at the goal
    red_flags: str = LIMB_RED_FLAGS


@dataclass(frozen=True)
class Scan:
    date: dt.date
    type: str
    body: str
    question: str
    findings: str | list[list[str]]  # an MRI lists them by structure
    conclusion: str


@dataclass(frozen=True)
class Surgery:
    date: dt.date
    operation: str
    findings: str
    done: str
    implants: str
    plan: str
    diagnosis: str = ""
    problems: str = "None."
    position: str = ""
    times: str = ""
    blood_loss: str = "Minimal."
    clots: str = "Compression stockings and early walking."
    rehab: tuple[Phase, ...] = ()
    eases: tuple[str, ...] = ()  # a symptom holding one of these words is gone after the operation


@dataclass(frozen=True)
class Patient:
    number: str
    name: str
    born: str
    pronoun: str  # "She" or "He"
    kind: Kind
    side: str
    health: dict[str, str]
    onset: str
    first: dt.date
    last: dt.date
    gap: int  # days between visits
    pain: tuple[int, int]  # at the first and the last visit
    discharge: str
    injections: dict[dt.date, tuple[str, str, str]] = field(default_factory=dict)  # what, where, and how it went
    notes: dict[dt.date, str] = field(default_factory=dict)  # what only this patient's clinician wrote that day
    scans: list[Scan] = field(default_factory=list)
    medicines: list[tuple[dt.date, list[str], str, str]] = field(default_factory=list)  # date, row, reason, price
    surgeries: list[Surgery] = field(default_factory=list)  # oldest first
    # pain, what was reported, what changes, for how many days, and what is done instead
    setbacks: dict[dt.date, tuple[int, str, str, int, str]] = field(default_factory=dict)
    lab: tuple[dt.date, list[list[str]], str] | None = None
    earlier_clinic: str = ""
    fractures: list[tuple[dt.date, str]] = field(default_factory=list)
    # The first repair giving way: the measure falls between these days, from the first value to the second.
    failing: tuple[dt.date, dt.date, int, int] | None = None
    # These replace the injury type's words where they do not fit the person.
    triggers: list[str] = field(default_factory=list)
    stages: list[str] = field(default_factory=list)
    status: tuple[str, ...] = ()
    goals: str = ""

    @property
    def folder(self) -> str:
        return self.number.lower()


@dataclass
class Seen:
    """What one visit recorded, so the physiotherapy report reads the same numbers as the history."""

    day: dt.date
    pain: int
    value: int
    stage: str
    text: str
    effect: str


def cap(text: str) -> str:
    return text[0].upper() + text[1:]


def operated(op: Surgery) -> str:
    return f"{op.operation}, {long_date(op.date)}."


def health(p: Patient, day: dt.date) -> t.Health:
    """The facts as they stood on that day: an operation on the day itself is not yet an earlier one."""
    woman = p.pronoun == "She"
    base = {
        "allergies": "No known allergies.",
        "insurance": f"Northbay Mutual, policy NM-{int(p.number[-4:]) * 137 + 1000:06d}. Covers 20 physiotherapy visits "
                     "a year. Further visits are paid by the patient.",
        "illnesses": "No known illnesses.", "medicines": "None regularly.",
        "family": "Nothing relevant.", "pregnancy": "Not pregnant and not breastfeeding." if woman else "Does not apply.",
        "implants": "None.", "lifestyle": "Office work. Does not smoke.", "contact": "A relative, number on file.",
        "doctor": "Dr Jo Berg.", "consent": "Given for treatment and for sharing records with the family doctor.",
    }
    facts = {**base, **p.health}
    before = [op for op in p.surgeries if op.date < day]
    earlier = [p.health["earlier"]] if "earlier" in p.health else []
    earlier += [operated(op) for op in before] + [what for when, what in p.fractures if when <= day]
    facts["earlier"] = " ".join(earlier) or "No operations and no fractures."
    implants = [f"{op.implants.rstrip('.')} ({long_date(op.date)})." for op in before if op.implants != "None."]
    if implants:
        facts["implants"] = " ".join(implants)
    return facts


def operation_before(p: Patient, day: dt.date) -> Surgery | None:
    return next((op for op in reversed(p.surgeries) if op.date < day), None)


def fixed_days(p: Patient) -> set[dt.date]:
    return {p.first, p.last, *p.injections, *p.notes, *p.setbacks, *(scan.date for scan in p.scans), *(m[0] for m in p.medicines)}


def visit_days(p: Patient) -> list[dt.date]:
    rng = random.Random(f"{p.number} days")
    fixed = fixed_days(p)
    days = set(fixed)
    day = p.first
    while day < p.last:
        # A routine visit is now and then cancelled.
        if all(abs((day - other).days) >= 6 for other in fixed) and rng.random() > 0.08:
            days.add(day)
        day += dt.timedelta(days=p.gap)
    for op in p.surgeries:  # no clinic visits in the two weeks after an operation
        days = {d for d in days if not 0 <= (d - op.date).days < 14 or d in fixed}
    return sorted(days)


def phase_on(p: Patient, day: dt.date) -> tuple[Phase, float] | None:
    """The stretch after an operation that this day falls in, and how far through it."""
    op = operation_before(p, day)
    if not op:
        return None
    weeks = (day - op.date).days / 7
    start = 0
    for phase in op.rehab:
        if weeks < phase.weeks:
            return phase, (weeks - start) / (phase.weeks - start)
        start = phase.weeks
    return None


def progress(p: Patient, day: dt.date) -> float:
    op = operation_before(p, day)
    start = op.date if op else p.first
    return min(1.0, max(0.0, (day - start).days / max(1, (p.last - start).days)))


def restriction(p: Patient, day: dt.date) -> str:
    """What a setback still limits the patient to on that day, or nothing."""
    return next((instead for start, (*_, days, instead) in p.setbacks.items() if 0 <= (day - start).days < days), "")


def history(p: Patient) -> tuple[list[str], list[Seen]]:
    rng = random.Random(p.number)
    kind, side = p.kind, p.side
    doctor, physio = sara.DOCTOR, sara.PHYSIO
    stages, statuses = p.stages or kind.stages, p.status or kind.status
    days = visit_days(p)
    # A test is asked for at the last visit before it, however long ago that was.
    requests: dict[dt.date, list[tuple[str, str]]] = {}
    for scan in p.scans:
        asked = max((d for d in days if d < scan.date), default=scan.date)
        requests.setdefault(asked, []).append((f"{scan.type} requested.", scan.body))
    if p.lab:
        asked = max((d for d in days if d < p.lab[0]), default=p.first)
        requests.setdefault(asked, []).append(("Blood tests requested.", "Blood"))

    visits: list[str] = []
    seen: list[Seen] = []
    last_day, last_done, effect, stage_before, status_before = p.first, "first advice", "some", "", ""
    symptoms_before = ""
    for index, day in enumerate(days):
        share = progress(p, day)
        op = operation_before(p, day)
        now = phase_on(p, day)
        phase = now[0] if now else None
        setback = p.setbacks.get(day)
        start_pain = 7 if op else p.pain[0]
        pain = round(start_pain + (p.pain[1] - start_pain) * share) + rng.choice([-1, 0, 0, 1])
        pain += {"good": -1, "some": 0, "none": 0, "flare": 2}[effect]
        pain = max(1, min(9, pain))
        if setback:
            pain = setback[0]
        elif day == p.first:
            pain = p.pain[0]
        elif day == p.last:
            pain = p.pain[1]

        label, low, high, unit = kind.measure
        if now:
            start, end = now[0].value
            value = round(start + (end - start) * now[1] + rng.randrange(-2, 3))
        else:
            if op and op.rehab:
                low = op.rehab[-1].value[1]
                high = max(high, low)
            value = round(low + (high - low) * share * (0.6 if setback else 1.0) + rng.randrange(-2, 3))

        giving_way = p.failing is not None and op == p.surgeries[0] and day >= p.failing[0]
        if giving_way and p.failing:
            start_day, end_day, top, bottom = p.failing
            fallen = min(1.0, (day - start_day).days / (end_day - start_day).days)
            value = round(top + (bottom - top) * fallen + rng.randrange(-2, 3))

        if phase:
            stage, status = phase.stage, phase.status
            symptoms, triggers, signs, hands_on = phase.symptoms, phase.triggers, phase.signs, phase.hands_on
        else:
            # Once the weeks after an operation are over, nothing goes back to the first stage.
            stage = stages[min(3, max(2 if op else 0, int(share * 4)))]
            status = statuses[min(2, max(1 if op else 0, int(share * 3)))]
            symptoms, triggers, signs, hands_on = kind.symptoms, p.triggers or kind.triggers, kind.signs, kind.hands_on
            if op:
                symptoms = [s for s in symptoms if not any(word in s for word in op.eases)]
        limited = restriction(p, day)
        stage = limited or stage
        late = share > 0.8 and not phase and not setback
        choices = [s for s in symptoms if s != symptoms_before and not (late and "night" in s)]
        symptom = rng.choice(choices).format(side=side)
        symptoms_before = symptom
        if late:
            symptom += ", only now and then"
        trigger = rng.choice(triggers).format(side=side)

        if day == p.first:
            says = f"{p.pronoun} has {symptom}, mostly when {trigger}. Today the pain is {pain} of 10."
        else:
            told = TOLD[effect]
            says = rng.choice([
                f"The {last_done} on {long_date(last_day)} {told}. {p.pronoun} still has {symptom}. Worst when {trigger}.",
                f"Since {long_date(last_day)} {p.pronoun.lower()} reports {symptom}. The {last_done} {told}.",
                f"{p.pronoun} says the {last_done} {told}. The main problem this time is {symptom}, noticed when {trigger}.",
                f"This time: {symptom}. It comes on when {trigger}. The {last_done} of {long_date(last_day)} {told}.",
            ]) + f" Today the pain is {pain} of 10."
        if op and last_day <= op.date:
            says = (f"{op.operation} was done on {long_date(op.date)}. This is the first visit since. {p.pronoun} has {symptom}. "
                    f"Today the pain is {pain} of 10.")
        if setback:
            says = f"{setback[1]} Today the pain is {pain} of 10."

        sign = rng.choice(signs).format(side=side)
        examination = f"{label} ({side}): {value} {unit}. {sign}"
        note = []
        if day == p.last:
            note.append(f"Discharge review. {p.discharge}")
        elif setback:
            note.append(setback[2])
        elif stage != stage_before:
            note.append(f"Starting {stage}.")
        elif pain >= 6:
            note.append(rng.choice([f"Stays on {stage} until the pain is calmer the next morning.",
                                    f"Coping with {stage}; no change to the plan.", f"Fewer repetitions of {stage} this week.",
                                    "Talked through pacing the week and sleep positions."]))
        else:
            note.append(rng.choice([f"Continuing {stage}.", f"{cap(stage)} is going to plan.",
                                    f"Technique checked on {stage} and corrected.", f"Tolerating {stage} well.",
                                    "Talked through the goals and what is left to do.", "Home programme reviewed."]))
        if p.lab and day == min((d for d in days if d >= p.lab[0]), default=None):
            flagged = [f"{row[0]} is {t.flag(row).lower()}" for row in p.lab[1] if t.flag(row)]
            found = ", ".join(flagged) or "all in the normal range"
            note.append(f"Blood tests of {long_date(p.lab[0])} discussed: {found}.")
        note += [f"{scan.type} of {long_date(scan.date)} discussed: {scan.conclusion}" for scan in p.scans if scan.date == day]
        if day in p.notes:
            note.append(p.notes[day])
        stage_before = stage

        treatments: list[tuple[str, str]] = []
        injection = p.injections.get(day)
        record = None
        if injection:
            what, area, next_effect = injection
            treatments.append((f"{what}.", area))
            done, seen_by = what.split(":")[0].split(",")[0].lower(), doctor
            if what.startswith(("Cortisone", "Prolotherapy")):
                record = sara.injection_record(day, what)
        else:
            hands, area = hands_on[index % len(hands_on)]
            if "scar" in hands and not op:
                hands = "Manual therapy: soft tissue work"
            treatments.append((f"{hands}.", cap(area.format(side=side))))
            done, seen_by = hands.split(":")[0].lower(), physio
            next_effect = rng.choices(["good", "some", "none", "flare"], weights=(5, 4, 2, 1))[0]
        for date, row, _, _ in p.medicines:
            if date == day:
                treatments.append((f"{row[0]} {row[1]}, {row[2]}, {row[3].lower()} for {row[4]}.", "By mouth"))
                seen_by = doctor
        treatments += requests.get(day, [])
        home = f"{stage}, reduced until this settles" if setback and not limited else stage
        treatments.append((f"Home: {home}.", cap(kind.area.format(side=side))))

        due = next((o for o in p.surgeries if day < o.date and (index + 1 == len(days) or days[index + 1] > o.date)), None)
        follow_up = (f"Operation on {long_date(due.date)}." if due else
                     f"In {p.gap // 7} week{'s' if p.gap > 7 else ''}.")
        points, goal = kind.score[1], kind.score[2]
        gained = 0.2 if giving_way else share
        score = f"{kind.score[0]} {round(points + (goal - points) * gained)}." if index % 4 == 0 or day == p.last else ""
        red_flags = kind.red_flags if day == p.first or setback else ""

        visits.append(t.visit(
            day, seen_by, "First visit" if day == p.first else "Follow-up", says=says, examination=examination,
            notes=" ".join(note), treatments=treatments, injection=record, score=score,
            onset=p.onset if day == p.first else "", red_flags=red_flags,
            status=status if index % 4 == 0 or day == p.last or status != status_before else "",
            follow_up="Discharged today." if day == p.last else follow_up))
        seen.append(Seen(day, pain, value, stage, treatments[0][0], next_effect))
        status_before = status
        last_day, last_done, effect = day, done, next_effect
    return visits, seen


def report_sessions(p: Patient, seen: list[Seen], count: int = 6) -> list[Seen]:
    """First and last visit, the first after each operation, each setback, and a few in between."""
    keep = {0, len(seen) - 1}
    keep |= {next(i for i, s in enumerate(seen) if s.day > op.date) for op in p.surgeries}
    keep |= {i for i, s in enumerate(seen) if s.day in p.setbacks}
    keep |= {round(n * (len(seen) - 1) / (count - 1)) for n in range(count)}
    return [seen[i] for i in sorted(keep)]


def exercises(stages: list[str]) -> list[list[str]]:
    return [[cap(stages[2]), "3 x 8", "Three times a week"], [cap(stages[3]), "3 x 6", "Twice a week"]]


def treatment_summary(p: Patient, visits: int) -> str:
    """What the final letter says was done."""
    lines = [p.onset]
    lines += [f"Operation: {operated(op)}" for op in p.surgeries]
    given: dict[str, list[str]] = {}
    for day, (what, _, _) in sorted(p.injections.items()):
        given.setdefault(what.split(":")[0].split(",")[0], []).append(long_date(day))
    lines += [f"{what}: {', '.join(days)}." for what, days in given.items()]
    lines += [f"{row[0]} {row[1]} prescribed on {long_date(day)}." for day, row, _, _ in p.medicines]
    lines.append(f"Manual therapy and exercise from {long_date(p.first)} to {long_date(p.last)}, {visits} visits.")
    return " ".join(lines)


def documents(p: Patient) -> dict[str, str]:
    who: t.Patient = {"clinic": sara.SARA["clinic"], "address": sara.SARA["address"], "name": p.name, "born": p.born,
                      "number": p.number}
    kind, side = p.kind, p.side
    visits, seen = history(p)
    diagnosis = f"{long_date(p.first)}: {kind.diagnosis.format(side=side)}."
    diagnoses = [diagnosis] + [f"{long_date(s.date)}: {s.conclusion}" for s in p.scans]
    diagnoses += [f"{long_date(op.date)}: operated, {op.operation[0].lower()}{op.operation[1:]}." for op in p.surgeries]
    if p.earlier_clinic:
        diagnoses.insert(0, p.earlier_clinic)

    out = {f"{p.last}-clinic-history": t.clinic_history(
        who, long_date(p.last), sara.DOCTOR, health=health(p, p.last), diagnoses=diagnoses, goals=p.goals or kind.goals, visits=visits,
        discharge=f"{long_date(p.last)}. {p.discharge}", status=(p.status or kind.status)[2])}

    picked = report_sessions(p, seen)
    label, _, _, unit = kind.measure
    since = "".join(f" {operated(op)}" for op in p.surgeries)
    out[f"{p.last}-physiotherapy-report"] = t.physio_report(
        who, long_date(p.last), sara.PHYSIO, health=health(p, p.last),
        assessment=f"{long_date(p.first)}. {p.onset}" + (f" Later:{since}" if since else ""), goals=p.goals or kind.goals,
        sessions=[t.session(long_date(s.day), f"Pain {s.pain} of 10.", f"{label}: {s.value} {unit}.", s.text,
                            "Discharged." if s.day == p.last else RESPONSE[s.effect], cap(s.stage) + ".") for s in picked],
        exercises=exercises(p.stages or kind.stages),
        movements=[label], measures=[[long_date(s.day), str(s.pain), f"{s.value} {unit}"] for s in picked])

    for scan in p.scans:
        name = f"{scan.date}-{scan.type.lower()}-{scan.body.lower().replace(' ', '-')}"
        asked = dict(health=health(p, scan.date), referred_by=sara.DOCTOR, question=scan.question, body_part=scan.body,
                     findings=scan.findings, conclusion=scan.conclusion)
        before = [s for s in p.scans if s.body == scan.body and s.date < scan.date]
        earlier = " ".join(f"{s.type} of {long_date(s.date)}." for s in before) or "None."
        if scan.type == "MRI":
            asked.update(technique=MRI_HOW, earlier=earlier)
        elif scan.type == "X-ray":
            views = {"Pelvis": "One view, front.", "Left ankle": "Three views: front, side and mortise.",
                     "Right ankle": "Three views: front, side and mortise."}.get(scan.body, "Two views, front and side.")
            asked.update(views=views, earlier=earlier)
        else:
            asked.update(examined=ULTRASOUND_HOW)
        out[name] = SCANS[scan.type](who, long_date(scan.date), sara.RADIOLOGIST, **asked)

    for date, row, reason, price in p.medicines:
        out[f"{date}-prescription"] = t.prescription(
            who, long_date(date), sara.DOCTOR, health=health(p, date), medicines=[row], reason=reason, collected=long_date(date),
            price=price)

    for op in p.surgeries:
        facts = health(p, op.date)
        allergic = "Penicillin" in facts["allergies"]
        given = "Clindamycin 600 mg, because of the penicillin allergy." if allergic else "Cefazolin 2 g."
        first_diagnosis = op.diagnosis or kind.diagnosis.format(side=side).capitalize() + "."
        out[f"{op.date}-surgery-report"] = t.surgery_report(
            who, long_date(op.date), "Dr Noa Lind, orthopaedic doctor", health=facts, diagnosis=first_diagnosis,
            operation=op.operation + ".", surgeon="Dr Noa Lind", anaesthetic="General.", findings=op.findings, done=op.done,
            implants=op.implants, problems=op.problems, plan=op.plan, after=first_diagnosis + " Confirmed at operation.",
            team=TEAM, times=op.times, antibiotics=f"{given} Before the first cut.", position=op.position,
            blood_loss=op.blood_loss, specimens="None sent.", closure="Stitches to the skin and a dry dressing.",
            clots=op.clots)

    if p.lab:
        date, results, comment = p.lab
        out[f"{date}-lab-results"] = t.lab_results(
            who, long_date(date), sara.LABORATORY, health=health(p, date), sampled=long_date(date),
            ordered_by=sara.DOCTOR, results=results, comment=comment)

    written = p.last + dt.timedelta(days=5)
    facts = health(p, written)
    out[f"{written}-doctor-letter"] = t.doctor_letter(
        who, long_date(written), sara.DOCTOR, health=facts, to=facts["doctor"], reason="Summary after treatment.",
        history=treatment_summary(p, len(seen)), red_flags=kind.red_flags,
        examination=f"{label} ({side}): {seen[-1].value} {unit}. Pain {seen[-1].pain} of 10.",
        scans=" ".join(f"{s.type} of {long_date(s.date)}: {s.conclusion}" for s in p.scans) or "No imaging.",
        diagnosis=diagnosis + "".join(f" Operated: {operated(op)}" for op in p.surgeries), assessment=p.discharge,
        request="No further referral now.")
    return out

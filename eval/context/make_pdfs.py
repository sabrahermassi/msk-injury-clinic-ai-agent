"""Make the fake PDFs of the context test set: text that does not make sense cut into pieces, and filler around it.

Every person, clinic and value here is invented. `dev/` is for trying fixes. `locked/` is another patient, used once to
confirm a winner. Run from the repo root, on macOS with Google Chrome:

    python3 eval/context/make_pdfs.py
"""

import importlib.util
import sys
from pathlib import Path

FOLDER = Path(__file__).parent
SHARED = FOLDER.parent / "redesign" / "documents" / "make_pdfs.py"

# Loaded by path: both files are called make_pdfs.
spec = importlib.util.spec_from_file_location("shared_pdfs", SHARED)
assert spec is not None and spec.loader is not None
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)
table = shared.table


def part(title: str, *paragraphs: str) -> str:
    return f"<h2>{title}</h2>" + "".join(p if p.startswith("<") else f"<p>{p}</p>" for p in paragraphs)


def top(clinic: str, address: str, title: str, patient: str, date: str, clinician: str) -> str:
    return (
        f"<h1>{clinic}</h1><p>{address}</p><h2>{title}</h2>"
        f"<p>Patient: {patient}<br>Date: {date}<br>Clinician: {clinician}</p>"
    )


def sign(clinician: str, clinic: str) -> str:
    return f"<p>Yours sincerely,</p><p>{clinician}<br>{clinic}</p>"


def visits(entries: list[tuple[str, str, str]]) -> str:
    """A diary: the effect of one visit's treatment is written under the next visit."""
    return "".join(part(day, f"Done today: {done}", f"Since last time: {since}") for day, done, since in entries)


# Other sections, so that a document is longer than the 1,500 characters under which the app gives the model all of it.
def general(who: str) -> str:
    return "".join([
        part("About this record", f"This record is kept by {who} and is updated after each appointment. It is shared with "
             "the family doctor when you agree. Tell us if anything in it looks wrong, and we will correct it."),
        part("Appointments", "Please arrive ten minutes early and bring your list of medicines. Appointments missed without "
             "a day's notice may not be offered again. Telephone the front desk to change a time."),
        part("Privacy", "Your records are held securely. Only staff involved in your care can read them. You may ask for a "
             "copy at any time, and you will receive it within one month."),
        part("Feedback", "We welcome comments on the service. A short form is available at the front desk and can be handed "
             "in without a name."),
        part("Getting here", "The building has step free access from the car park. Parking is limited, so allow extra time "
             "on weekday mornings. The nearest bus stop is across the road from the main entrance."),
        part("Fees and insurance", "Charges are listed at the front desk. Please tell us before your appointment if an "
             "insurer is paying, and bring the reference they gave you. Receipts are sent by email."),
        part("Out of hours", "The front desk is closed in the evenings and at weekends. Messages left then are answered "
             "on the next working day, in the order in which they arrived."),
    ])


DOCUMENTS: dict[str, dict[str, str]] = {"dev": {}, "locked": {}}
AVA = "Ava Testcase"
NOOR = "Noor Placeholder"


def add(half: str, name: str, *parts: str) -> None:
    DOCUMENTS[half][name] = "".join(parts)


# ---------- dev: knees and shoulders ----------

add("dev", "rehab-diary",
    top("Alder Sports Rehab", "3 Weir Street, Easton", "Treatment diary 2024", AVA, "20 May 2024", "Tom Reyes, physiotherapist"),
    visits([
        ("5 February 2024", "Assessment of both knees and the left shoulder.", "First visit."),
        ("12 February 2024", "Cortisone injection into the right knee joint.", "Stairs still painful."),
        ("19 February 2024", "Gentle cycling started.", "The injection gave relief for nine days, then the pain returned."),
        ("26 February 2024", "Shockwave on the left patellar tendon.", "Cycling felt comfortable."),
        ("4 March 2024", "Quadriceps holds added.", "It was very sore for two days and then better than before."),
        ("11 March 2024", "Taping of the right kneecap.", "Holds are getting easier."),
        ("18 March 2024", "Dry needling of the left upper trapezius.", "The tape irritated the skin, so we will not repeat it."),
        ("25 March 2024", "Band work for the left shoulder.", "The neck felt looser for about a week."),
        ("1 April 2024", "Hyaluronic acid injection into the left knee joint.", "The shoulder clicks less."),
        ("8 April 2024", "Balance work.", "No change at all from last week's injection."),
        ("15 April 2024", "Trial of a soft brace on the left knee.", "Balance is improving."),
        ("22 April 2024", "Step-down exercises.", "Stopped wearing it after three days: it slipped down when walking."),
    ]),
    general("Alder Sports Rehab"))

add("dev", "surgeon-review",
    top("Marlow Orthopaedic Centre", "41 Station Road, Easton", "Follow-up review", AVA, "3 June 2024",
        "Mr. Ian Holt, orthopaedic surgeon"),
    part("Why you came", "We discussed the right shoulder, which has been painful at night since a fall from a bicycle in April."),
    part("What the scan showed", "There is a partial tear of the supraspinatus, about a third of its thickness. The other "
         "tendons are intact."),
    part("Options", "An operation is not advised for it at this stage. We would look again if it has not settled by September."),
    part("Tablets", "You told me you take meloxicam 7.5 mg once a day. Halve it if your stomach is upset."),
    part("The other side", "The left one moves fully and needs no treatment."),
    part("Work", "Avoid lifting above head height with that arm for eight weeks."),
    part("Exercises", "Do them twice a day: pendulum swings and isometric external rotation, ten of each."),
    part("Next step", "An injection under ultrasound guidance can be offered if night pain persists after six weeks."),
    sign("Mr. Ian Holt", "Marlow Orthopaedic Centre"),
    general("Marlow Orthopaedic Centre"))

add("dev", "two-shoulder-exams",
    top("Alder Sports Rehab", "3 Weir Street, Easton", "Shoulder examinations", AVA, "30 August 2024", "Tom Reyes, physiotherapist"),
    "<h1>Right shoulder, 7 June 2024</h1>",
    part("Range of movement", "Flexion 110 degrees. External rotation 30 degrees. Reaching behind the back to the belt."),
    part("Strength", "Abduction 6 kg. External rotation 5 kg."),
    part("Special tests", "Painful arc positive. Drop arm negative."),
    part("Impression", "Irritable. Not ready for loading above shoulder height."),
    "<h1>Left shoulder, 7 June 2024</h1>",
    part("Range of movement", "Flexion 170 degrees. External rotation 75 degrees. Reaching behind the back to the shoulder blade."),
    part("Strength", "Abduction 11 kg. External rotation 9 kg."),
    part("Special tests", "All negative."),
    part("Impression", "Normal. Use it as the comparison."),
    "<h1>Right shoulder, 30 August 2024</h1>",
    part("Range of movement", "Flexion 155 degrees. External rotation 60 degrees. Reaching behind the back to the waist."),
    part("Strength", "Abduction 9 kg. External rotation 8 kg."),
    part("Special tests", "Painful arc mildly positive."),
    part("Impression", "Much improved. Start light overhead work."),
    general("Alder Sports Rehab"))

add("dev", "medicine-record",
    top("Easton Community Pharmacy", "9 Market Square, Easton", "Medicine record 2024", AVA, "1 October 2024",
        "Lena Fox, pharmacist"),
    part("Pain relief", table(["Medicine", "Dose", "Started"], [
        ["Ibuprofen (a)", "400 mg three times a day", "2 April 2024"], ["Paracetamol", "1 g when needed", "2 April 2024"],
        ["Meloxicam (b)", "7.5 mg once a day", "20 April 2024"], ["Codeine (c)", "30 mg at night", "2 May 2024"]]),
         "(a) Stopped after twelve days because of heartburn.", "(b) Stopped on 15 July 2024: no longer needed.",
         "(c) Only five tablets were taken. It caused constipation."),
    part("Other medicines", table(["Medicine", "Dose", "Started"], [
        ["Omeprazole (a)", "20 mg in the morning", "14 April 2024"], ["Vitamin D (b)", "800 units daily", "1 June 2024"],
        ["Amitriptyline (c)", "10 mg at night", "10 June 2024"]]),
         "(a) Given to protect the stomach while on anti-inflammatory tablets.", "(b) To be continued through the winter.",
         "(c) Stopped after one week because of morning drowsiness."),
    part("Creams", table(["Medicine", "Dose", "Started"], [["Diclofenac gel (a)", "Apply three times a day", "5 July 2024"]]),
         "(a) Used on the front of the right shoulder only."),
    general("Easton Community Pharmacy"))

FILL = (
    "The patient was seen with a physiotherapy student. Consent was given for examination. The findings were explained and "
    "questions were answered. A copy of this report is available on request and will be sent to the family doctor. "
)
add("dev", "long-knee-report",
    top("Northgate Imaging and Rehab", "120 Hill Road, Easton", "Twelve week report", AVA, "12 September 2024",
        "Dr. Mei Tan, sports physician"),
    part("Background", FILL * 10),
    part("Right knee", "The right knee was swollen after running in June. " + FILL * 9,
         "<p class='break'>On re-examination the swelling had gone and it bent to 138 degrees. Running may restart at ten "
         "minutes, three times a week.</p>"),
    part("Left knee", "The left knee has tendon pain below the kneecap. " + FILL * 10,
         "<p class='break'>Jumping is to be avoided until the single leg squat is pain free. It currently bends to 125 degrees."
         "</p>"),
    part("Hip", "Both hips were also checked. " + FILL * 10,
         "<p class='break'>The weaker side was the left, at about three quarters of the other.</p>"),
    part("Footwear", "Current running shoes are worn on the outer heel. " + FILL * 10,
         "<p class='break'>Replace them before building distance past five kilometres.</p>"),
    part("Sleep and work", "Night waking was discussed in relation to the shoulder. " + FILL * 10,
         "<p class='break'>A pillow under the arm reduced it from four wakings to one.</p>"))

LETTERS = [
    ("letter-june", "14 June 2024", "Swimming", "You may swim breaststroke with your head up. Leave front crawl for now."),
    ("letter-july", "19 July 2024", "Driving", "You can drive again as long as you can turn the wheel without pain."),
    ("letter-august", "16 August 2024", "Gym", "Leg press is fine up to 60 kg. No deep squats yet."),
    ("letter-september", "20 September 2024", "Cycling", "Outdoor cycling is allowed on flat routes for 30 minutes."),
    ("letter-october", "18 October 2024", "Gardening", "Kneel on a pad and get up after ten minutes."),
]
for name, day, subject, advice in LETTERS:
    add("dev", name,
        top("Alder Sports Rehab Physiotherapy Clinic", "3 Weir Street, Easton", "Clinic letter", AVA, day,
            "Tom Reyes, physiotherapist"),
        "<p>Dear Ava,</p>", f"<p>Thank you for coming to the physiotherapy clinic.</p><h2>{subject}</h2><p>{advice}</p>",
        "<p>Please bring comfortable clothes to your next physiotherapy appointment at the clinic.</p>",
        sign("Tom Reyes", "Alder Sports Rehab Physiotherapy Clinic"))


# ---------- locked: neck, wrist and ankle ----------

add("locked", "hand-therapy-log",
    top("Brookfield Hand Unit", "7 Orchard Lane, Weston", "Session log 2023", NOOR, "30 June 2023", "Priya Nair, hand therapist"),
    visits([
        ("6 March 2023", "Assessment of the right wrist, the neck and the left ankle.", "New patient."),
        ("13 March 2023", "Night splint fitted for the right wrist.", "Typing is painful."),
        ("20 March 2023", "Ultrasound therapy to the left Achilles tendon.", "Slept better: woke once instead of three times."),
        ("27 March 2023", "Tendon gliding exercises.", "The morning stiffness was unchanged by it."),
        ("3 April 2023", "Steroid injection at the base of the right thumb.", "Exercises done most days."),
        ("10 April 2023", "Grip putty started.", "Almost pain free for three weeks after that jab, the best result so far."),
        ("17 April 2023", "Neck traction for fifteen minutes.", "The putty made the thumb ache, so use it every other day."),
        ("24 April 2023", "Postural advice for the desk.", "Headache for the rest of that day. Do not repeat the traction."),
        ("1 May 2023", "Heel raises on a step.", "Desk moved and the screen raised."),
        ("8 May 2023", "Kinesiology tape on the left ankle.", "Managed two sets of eight before the calf tired."),
        ("15 May 2023", "Wrist curls with 1 kg.", "Kept it on for four days and liked the support."),
    ]),
    general("Brookfield Hand Unit"))

add("locked", "neurology-letter",
    top("Weston General Hospital", "200 Park Avenue, Weston", "Neurology outpatient letter", NOOR, "14 July 2023",
        "Dr. Omar Sayed, consultant neurologist"),
    part("Reason", "Tingling in the right hand, mainly the thumb, index and middle fingers, worse at night."),
    part("Test result", "Nerve conduction shows slowing across the wrist. It is mild and there is no muscle wasting."),
    part("Meaning", "This fits carpal tunnel syndrome. It is not coming from the neck."),
    part("Treatment", "Carry on with it at night for three more months."),
    part("If that fails", "I would refer you for release surgery."),
    part("Medicine", "You asked about gabapentin. I do not recommend it for this."),
    part("The other hand", "The left was tested as well and was normal."),
    part("Review", "I will see you again in November with a repeat of the test."),
    sign("Dr. Omar Sayed", "Weston General Hospital"),
    general("Weston General Hospital"))

add("locked", "ankle-measures",
    top("Brookfield Hand Unit", "7 Orchard Lane, Weston", "Ankle measurements", NOOR, "9 October 2023", "Priya Nair, therapist"),
    "<h1>Left ankle, 4 July 2023</h1>",
    part("Knee to wall", "6 cm."), part("Calf raises", "11 repetitions before fatigue."),
    part("Girth", "Calf 33.5 cm."), part("Verdict", "Not yet ready to run."),
    "<h1>Right ankle, 4 July 2023</h1>",
    part("Knee to wall", "12 cm."), part("Calf raises", "27 repetitions before fatigue."),
    part("Girth", "Calf 35.0 cm."), part("Verdict", "Normal."),
    "<h1>Left ankle, 9 October 2023</h1>",
    part("Knee to wall", "10 cm."), part("Calf raises", "22 repetitions before fatigue."),
    part("Girth", "Calf 34.5 cm."), part("Verdict", "May start walk and run intervals."),
    general("Brookfield Hand Unit"))

add("locked", "lab-and-orders",
    top("Weston Diagnostic Laboratory", "58 Canal Street, Weston", "Blood results and orders", NOOR, "2 August 2023",
        "Dr. Helen Cho"),
    part("Bloods", table(["Test", "Result", "Range"], [
        ["Vitamin B12 (1)", "160 ng/L", "200 to 900"], ["TSH (2)", "2.1 mU/L", "0.4 to 4.0"],
        ["HbA1c (3)", "36 mmol/mol", "under 42"], ["Uric acid (4)", "300 umol/L", "150 to 360"]]),
         "(1) Low. Start tablets of 1 mg daily and repeat in three months.", "(2) No thyroid cause for the tingling.",
         "(3) No sign of diabetes.", "(4) Gout is unlikely to explain the ankle."),
    part("Equipment ordered", table(["Item", "Side", "Date"], [
        ["Wrist splint (1)", "Right", "13 March 2023"], ["Heel wedge (2)", "Left", "20 March 2023"],
        ["Ergonomic mouse (3)", "Not applicable", "24 April 2023"]]),
         "(1) Medium size. Replaced once because the strap broke.", "(2) Wear it in both shoes to keep level.",
         "(3) Paid for by the employer."),
    general("Weston Diagnostic Laboratory"))

add("locked", "long-neck-report",
    top("Weston Spine Service", "12 Fountain Court, Weston", "Neck programme report", NOOR, "5 December 2023",
        "Sara Lind, advanced physiotherapist"),
    part("Background", FILL * 10),
    part("Neck movement", "Turning to the right was limited at the start. " + FILL * 9,
         "<p class='break'>By discharge it reached 75 degrees. Looking up is still the stiffest direction.</p>"),
    part("Headaches", "Headaches came on most afternoons in spring. " + FILL * 10,
         "<p class='break'>They are now about one a fortnight and settle without tablets.</p>"),
    part("Pillow trial", "A contoured pillow was lent for one month. " + FILL * 10,
         "<p class='break'>It made no difference and was returned.</p>"),
    part("Deep neck muscles", "These were tested with a pressure cuff. " + FILL * 10,
         "<p class='break'>Holding time rose from 8 seconds to 26 seconds.</p>"),
    part("Driving", "Checking the blind spot was the main worry. " + FILL * 10,
         "<p class='break'>A wide angle mirror was suggested and fitted.</p>"))

NOTES = [
    ("note-april", "11 April 2023", "Typing", "Take a two minute break every half hour."),
    ("note-may", "9 May 2023", "Cooking", "Use a pan with two handles so the wrist is not loaded on one side."),
    ("note-june", "13 June 2023", "Walking", "Walk on even ground for up to 40 minutes."),
    ("note-september", "12 September 2023", "Luggage", "Use a case with four wheels and push it, do not pull."),
    ("note-november", "14 November 2023", "Yoga", "Avoid headstands and shoulder stands."),
]
for name, day, subject, advice in NOTES:
    add("locked", name,
        top("Brookfield Hand Unit Therapy Clinic", "7 Orchard Lane, Weston", "Advice note", NOOR, day, "Priya Nair, hand therapist"),
        "<p>Dear Noor,</p>", f"<p>It was good to see you at the therapy clinic.</p><h2>{subject}</h2><p>{advice}</p>",
        "<p>The therapy clinic is open for questions before your next therapy appointment.</p>",
        sign("Priya Nair", "Brookfield Hand Unit Therapy Clinic"))


if __name__ == "__main__":
    for half, documents in DOCUMENTS.items():
        shared.OUT = FOLDER / half
        for name, body in documents.items():
            if len(sys.argv) == 1 or name in sys.argv[1:]:  # Chrome stamps a time, so a rebuilt file is a new upload
                shared.pdf(name, body)

"""What the weeks after each operation look like, so visits follow the surgeon's plan. Invented, not a clinical protocol."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Phase:
    weeks: int  # the phase ends this many weeks after the operation
    stage: str
    status: str
    symptoms: list[str]
    triggers: list[str]
    signs: list[str]
    hands_on: list[tuple[str, str]]
    value: tuple[int, int]  # the kind's measure at the start and end of the phase


SHOULDER_SIGNS = ["The wounds are healed and dry.", "The sling fits well.", "Hand and elbow move fully."]
SHOULDER_PASSIVE = [("Manual therapy: passive movement only", "{side} shoulder"),
                    ("Manual therapy: soft tissue work", "{side} neck and upper back")]


def shoulder(sling: int, assisted: int, band: int,
             lift: tuple[tuple[int, int], ...] = ((45, 90), (80, 105), (100, 120))) -> tuple[Phase, ...]:
    return (
        Phase(sling, "passive movement and pendulum swings in and out of the sling", "Sick leave. Arm in a sling. No lifting.",
              ["pain around the {side} shoulder at rest", "trouble sleeping in the sling", "a stiff {side} elbow and hand"],
              ["getting dressed", "getting out of bed", "washing"], SHOULDER_SIGNS, SHOULDER_PASSIVE, lift[0]),
        Phase(assisted, "assisted lifting with a stick and pulley", "Sling off. Light daily tasks below shoulder height. No lifting.",
              ["stiffness lifting the {side} arm", "an ache after the exercises", "weakness holding the arm out"],
              ["getting dressed", "washing hair", "reaching a seat belt"],
              ["Scars are healed and not tender.", "The shoulder is stiff at the end of the range.", "The shoulder is hitched."],
              [("Manual therapy: gentle joint mobilisation", "{side} shoulder"),
               ("Manual therapy: scar and soft tissue work", "{side} shoulder")], lift[1]),
        Phase(band, "light band work below shoulder height", "Light tasks below shoulder height. Nothing heavier than a full cup overhead.",
              ["weakness reaching out", "an ache by evening", "a stiff {side} shoulder in the morning"],
              ["carrying a kettle", "washing hair", "putting on a coat"],
              ["Scars are healed and not tender.", "The muscles around the shoulder blade tire early."],
              [("Manual therapy: joint mobilisation", "{side} shoulder"), ("Sports massage", "{side} upper back")], lift[2]),
    )


CUFF = shoulder(6, 12, 20)
# The arm that is never fully recovered lifts less than after an ordinary repair.
FIRST_REPAIR = shoulder(8, 13, 20, ((40, 60), (55, 80), (75, 100)))
REVISION = shoulder(6, 17, 26, ((40, 65), (60, 85), (80, 100)))

KNEE_TREATMENT = [("Manual therapy: kneecap mobilisation", "{side} knee"), ("Swelling massage", "{side} knee")]
KNEE_SIGNS = ["A small effusion is present.", "The wounds are healed and dry.", "The thigh muscle is smaller than on the other side."]


def knee(first_bend: int, six_weeks: int, brace: str) -> tuple[Phase, ...]:
    return (
        Phase(2, "quadriceps sets and heel slides", f"Sick leave. Walks on two crutches{brace}.",
              ["swelling in the {side} knee", "pain around the wounds", "a thigh that will not tighten"],
              ["getting out of a chair", "turning over in bed", "using the stairs on crutches"], KNEE_SIGNS, KNEE_TREATMENT,
              (first_bend - 15, first_bend)),
        Phase(6, "straight leg raises and weight shifting", f"Crutches being left off as the leg allows{brace}.",
              ["swelling in the {side} knee by evening", "stiffness bending the knee", "a weak thigh"],
              ["standing for long", "sitting with the knee bent", "using the stairs"], KNEE_SIGNS, KNEE_TREATMENT,
              (first_bend, six_weeks)),
        Phase(12, "squats to a box and static cycling", "No sport. Walks without crutches. No kneeling or twisting.",
              ["an ache at the front of the knee", "stiffness after sitting", "weakness going down stairs"],
              ["going down stairs", "walking a long way", "sitting with the knee bent"],
              ["Walking is nearly even.", "The thigh muscle is smaller than on the other side.", "The graft feels firm."],
              [("Manual therapy: soft tissue work", "{side} thigh"), ("Manual therapy: kneecap mobilisation", "{side} knee")],
              (six_weeks, 130)),
        Phase(26, "single leg strength and balance", "No pivoting sport. May cycle and swim.",
              ["weakness on one leg", "pain behind the kneecap", "a lack of trust in the {side} knee"],
              ["going down stairs", "walking on uneven ground", "squatting low"],
              ["Walking is even.", "Single leg balance is improving.", "The graft feels firm."],
              [("Manual therapy: soft tissue work", "{side} thigh"), ("Sports massage", "{side} calf")], (125, 135)),
    )


HAMSTRING_ACL = knee(90, 120, "")
MENISCUS_ACL = knee(70, 90, ", brace limited to 0 to 90 degrees")

BACK_TREATMENT = [("Manual therapy: soft tissue work", "{side} lower back"), ("Manual therapy: gentle mobilisation", "Thoracic spine")]
BACK_SIGNS = ["The wound is healed and dry.", "Reflexes and leg strength are equal.", "Muscles beside the spine are tight."]

DISC = (
    Phase(2, "short walks several times a day", "Sick leave. Walks daily. No lifting over 5 kg, bending or twisting.",
          ["soreness around the wound", "stiffness low in the back"], ["getting out of bed", "sitting down"], BACK_SIGNS,
          [("Wound check and walking advice", "Lower back")], (50, 60)),
    Phase(6, "walking and gentle breathing with the trunk braced", "Sick leave. No lifting over 5 kg.",
          ["stiffness low in the back", "a tired back after sitting"], ["sitting for half an hour", "getting out of a car"],
          BACK_SIGNS, BACK_TREATMENT, (55, 68)),
    Phase(12, "bridges and dead bugs", "Light duties only. No lifting over 10 kg.",
          ["a stiff back in the morning", "an ache after standing"], ["bending to tie shoes", "standing in a queue"],
          BACK_SIGNS, BACK_TREATMENT, (65, 74)),
)

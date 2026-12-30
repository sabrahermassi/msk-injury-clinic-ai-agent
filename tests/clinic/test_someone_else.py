"""A question about another named person, on made-up names that are in no golden question."""

import pytest

from app.clinic.someone_else import is_other, people_named

PATIENT = "Maria Testperson"
DOCTORS = ["Dr. Nora Halloway"]


@pytest.mark.parametrize("question", [
    "What surgery did Peter Lindgren have?", "What did Peter Lindgren's ankle X-ray show?", "Show me Peter's blood results.",
    "Did Karim have surgery?", "Tell me about Peter Lindgren.", "What is Anna Testperson allergic to?",
    "What medication is listed for Mr Lindgren?", "What was Anna Lindgren's test result?", "What did Mrs Lindgren's test show?",
    "Summarise Maria Lindgren's visits.", "Does Mr Lindgren practice his exercises?", "What did the MRI of Åsa Öberg's knee show?",
])
def test_another_person_is_caught(question: str) -> None:
    assert any(is_other(person, PATIENT, DOCTORS) for person in people_named(question))


@pytest.mark.parametrize("question", [
    "Summarise Maria's visits.", "Compare Maria's two MRI reports.", "After Maria's surgery, what was advised?",
    "Was Thompson's test positive?", "Does the patient have Haglund's deformity?", "Is there Sever's disease?",
    "What was the result of Straight Leg Raise?", "What did the report of Lumbar Spine say?", "What was done for Carpal Tunnel?",
    "Was Physical Therapy recommended?", "What was done for Plantar Fasciitis?", "What was advised for Rotator Cuff Tendinopathy?", "What did Cedar Grove Clinic write?",
    "What is Maria allergic to?", "What did Maria Testperson's MRI show?", "What did Mrs Testperson hurt?",
    "What did Dr Peter Lindgren advise?", "What did Nora Halloway advise?", "What was the Neck Disability Index on 9 March 2022?",
    "What did Northbay Clinic write?", "Is there a Baker's cyst?", "What's the plan?", "Was the Lachman test positive?",
    "Which knee operation was done?",
    "What was Maria's HbA1c?", "What was Maria's Ferritin level?", "What did the August 2022 ultrasound find?",
])
def test_the_patient_and_their_doctors_are_not(question: str) -> None:
    assert not any(is_other(person, PATIENT, DOCTORS) for person in people_named(question))


@pytest.mark.parametrize(("person", "doctor", "other"), [
    (["anna", "halloway"], "Dr. Nora Halloway", True), (["halloway"], "Dr. Nora Halloway", False),
    (["nora", "halloway"], "Dr. N. Halloway", False), (["anna", "halloway"], "Dr. Halloway", True),
    (["halloway"], "Dr. Halloway", False), (["nora", "halloway"], "Dr. Nora Halloway, MD", False),
    (["nora", "halloway"], "Nora Halloway PT", False), (["ellis", "grey"], "Dr Ellis Grey, sports doctor", False), (["åsa", "öberg"], "Dr. Åsa Öberg", False),
])
def test_a_doctor_is_matched_by_their_whole_name(person: list[str], doctor: str, other: bool) -> None:
    assert is_other(person, PATIENT, [doctor]) is other

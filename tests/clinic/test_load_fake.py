"""The command that loads the made-up patients: what it queues, and that a second run adds nothing."""

import os
from pathlib import Path

import pytest

from app.ask_notes import worker
from app.clinic import load_fake, manage
from tests.ask_notes.test_ingest_document import MODEL, Models, models, pdf  # noqa: F401
from tests.clinic.test_access import schema  # noqa: F401

needs_database = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (use --env-file .env.test, see README.md)")
PATIENTS = [("Loaded Made Up", "one"), ("Loaded Made Up", "two")]  # two people with one name


def test_every_made_up_patient_has_a_name_and_their_own_folder() -> None:
    patients = load_fake.fake_patients()
    assert len(patients) == 21 and len({sub for _, sub in patients}) == 21


def test_it_stops_before_adding_anyone_when_a_pdf_folder_is_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(manage, "add_patient", lambda name: pytest.fail("a patient was added"))
    with pytest.raises(manage.NotDone, match="make_pdfs"):
        load_fake.load(PATIENTS, tmp_path, MODEL)


@needs_database
def test_a_second_run_adds_nothing(tmp_path: Path, schema: None, models: Models) -> None:  # noqa: F811
    for number, sub in enumerate(("one", "two")):
        (tmp_path / sub).mkdir()
        (tmp_path / sub / "knee.pdf").write_bytes(pdf() + b"\n" * number)

    def loaded() -> list[str]:
        return [patient_id for patient_id, name in manage.list_patients() if name == "Loaded Made Up"]

    try:
        assert load_fake.load(PATIENTS, tmp_path, MODEL) == (2, 0)
        assert load_fake.load(PATIENTS, tmp_path, MODEL) == (0, 2)  # still waiting
        while worker.run_next(MODEL):
            pass
        (tmp_path / "one" / "knee.pdf").write_bytes(pdf() + b"\n\n\n")  # built again: other bytes, the same name
        assert load_fake.load(PATIENTS, tmp_path, MODEL) == (0, 2)
        first = loaded()
        assert len(first) == 2
        manage.remove_patient(first[0])
        assert load_fake.load(PATIENTS, tmp_path, MODEL) == (1, 1)  # a removed patient comes back under a new id
        assert len(loaded()) == 2 and first[0] not in loaded()
    finally:
        for patient_id in loaded():
            manage.remove_patient(patient_id)

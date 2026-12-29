"""Who may see which patient. Every clinic route calls `owner_of` before it reads or writes anything.

The id it returns is what `documents`, `jobs` and search filter on as `user_id`. The model never picks it.
"""

from dataclasses import dataclass
from datetime import date

from app.core.db import connect


class NoAccess(Exception):
    """One error for an unknown patient and an unassigned one, so neither can be told apart."""


@dataclass(frozen=True)
class Patient:
    id: str
    name: str
    born: date | None


def owner_of(actor_id: str, patient_id: str) -> str:
    """The patient's owner id, if this account is a clinician assigned to them. Else NoAccess."""
    with connect(with_vectors=False, read_limits=True) as conn:
        row = conn.execute(
            "SELECT a.patient_id FROM patient_access a JOIN users u ON u.id = a.user_id"
            " WHERE a.user_id = %s AND a.patient_id = %s AND u.role = 'clinician'",
            (actor_id, patient_id),
        ).fetchone()
    if row is None:
        raise NoAccess
    return str(row[0])


def patients_of(actor_id: str) -> list[Patient]:
    """A clinician's assigned patients, every patient's name for an admin, and none for anyone else."""
    with connect(with_vectors=False, read_limits=True) as conn:
        rows = conn.execute(
            "SELECT p.id, p.name, p.born FROM patients p JOIN users u ON u.id = %s"
            " WHERE u.role = 'admin' OR (u.role = 'clinician' AND EXISTS"
            " (SELECT 1 FROM patient_access a WHERE a.user_id = u.id AND a.patient_id = p.id))"
            " ORDER BY p.name, p.id",
            (actor_id,),
        ).fetchall()
    return [Patient(str(row[0]), str(row[1]), row[2]) for row in rows]

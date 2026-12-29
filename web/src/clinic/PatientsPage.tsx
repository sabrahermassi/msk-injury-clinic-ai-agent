import { useState } from "react";
import PdfUpload from "../documents/PdfUpload";
import SavedDocuments from "../documents/SavedDocuments";
import { useUploads } from "../documents/useUploads";
import { patientDocuments, type Patient } from "./api";
import "../journal/JournalPage.css";

// Patient files: pick a patient, upload their PDFs, and see the saved ones.
export default function PatientsPage({ visit, patients, patient }: {
  visit: number;
  patients: Patient[] | null; // null: not loaded yet
  patient: Patient | null; // the one picked in the menu
}) {
  const chosen = patient?.id ?? "";
  const [picks, setPicks] = useState<Record<string, number>>({}); // by patient picked so far: a pick reloads that list only
  const [seen, setSeen] = useState("");
  if (chosen !== seen) {
    setSeen(chosen);
    if (chosen) setPicks((all) => ({ ...all, [chosen]: (all[chosen] ?? 0) + 1 }));
  }

  return (
    <main>
      <header className="page-head">
        <h1>Patient files</h1>
        <p>Upload and check one patient's PDFs. A scan without selectable text can't be read.</p>
      </header>

      {patients === null && <p className="loading">Loading your patients…</p>}
      {patients !== null && patients.length === 0 && (
        <p className="empty">No patients are assigned to you yet. Ask your clinic's admin to assign one.</p>
      )}
      {patients !== null && patients.length > 0 && !patient && <p className="empty">Choose a patient in the menu.</p>}

      {/* One per patient, only hidden on a switch, so an upload stays with the patient it was chosen for.
          A patient no longer on the list is removed, with what was loaded. */}
      {patients
        ?.filter((patient) => patient.id in picks)
        .map((patient) => (
          <div key={patient.id} hidden={patient.id !== chosen}>
            <PatientFiles patient={patient} reload={visit + picks[patient.id]} />
          </div>
        ))}
    </main>
  );
}

function PatientFiles({ patient, reload }: { patient: Patient; reload: number }) {
  const base = patientDocuments(patient.id);
  const uploads = useUploads(true, base);
  return (
    <>
      <PdfUpload {...uploads} hint={`For ${patient.name} · up to 50 MB and 500 pages each`} />
      <SavedDocuments base={base} title={`${patient.name}'s documents`} uploaded={uploads.finished + reload} />
    </>
  );
}

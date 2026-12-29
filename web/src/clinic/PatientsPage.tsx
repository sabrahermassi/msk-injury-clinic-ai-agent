import { useEffect, useState } from "react";
import PdfUpload from "../documents/PdfUpload";
import SavedDocuments from "../documents/SavedDocuments";
import { useUploads } from "../documents/useUploads";
import Failed from "../journal/Failed";
import { messageFor } from "../server-message";
import { fetchPatients, patientDocuments, patientLabel, type Patient } from "./api";
import "../journal/JournalPage.css";
import "./PatientsPage.css";

// Patient files: pick a patient, upload their PDFs, and see the saved ones.
export default function PatientsPage({ visit }: { visit: number }) {
  const [patients, setPatients] = useState<Patient[] | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0); // "Try again" adds one
  const [chosen, setChosen] = useState("");
  const [picks, setPicks] = useState<Record<string, number>>({}); // by patient picked so far: a pick reloads that list only

  useEffect(() => {
    let current = true;
    fetchPatients()
      .then((found) => {
        if (!current) return;
        setPatients(found);
        setError("");
      })
      .catch((failure: unknown) => {
        if (current) setError(messageFor(failure, "Could not load your patients. Try again in a moment."));
      });
    return () => {
      current = false;
    };
  }, [visit, attempt]);

  function choose(id: string) {
    setChosen(id);
    setPicks((all) => ({ ...all, [id]: (all[id] ?? 0) + 1 }));
  }

  return (
    <main>
      <header className="page-head">
        <h1>Patient files</h1>
        <p>Upload and check one patient's PDFs. A scan without selectable text can't be read.</p>
      </header>

      {error && (
        <Failed
          message={error}
          onRetry={() => {
            setError("");
            setAttempt((n) => n + 1);
          }}
        />
      )}
      {patients === null && !error && <p className="loading">Loading your patients…</p>}
      {patients !== null && patients.length === 0 && (
        <p className="empty">No patients are assigned to you yet. Ask your clinic's admin to assign one.</p>
      )}
      {patients !== null && patients.length > 0 && (
        <section className="upload-card">
          <label className="filter patient-pick">
            Patient
            <span className="drop">
              <select value={patients.some((patient) => patient.id === chosen) ? chosen : ""} onChange={(e) => choose(e.target.value)}>
                <option value="" disabled>
                  Choose a patient
                </option>
                {patients.map((patient) => (
                  <option key={patient.id} value={patient.id}>
                    {patientLabel(patient)}
                  </option>
                ))}
              </select>
            </span>
          </label>
        </section>
      )}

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
      <PdfUpload {...uploads} hint={`For ${patientLabel(patient)} · up to 50 MB and 500 pages each`} />
      <SavedDocuments base={base} title={`Documents for ${patientLabel(patient)}`} uploaded={uploads.finished + reload} />
    </>
  );
}

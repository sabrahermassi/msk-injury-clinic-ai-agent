import { useCallback, useEffect, useState } from "react";
import { UploadStatus } from "../documents/PdfUpload";
import SavedDocuments from "../documents/SavedDocuments";
import { useUploads } from "../documents/useUploads";
import { patientDocuments, patientLabel, type Patient } from "./api";
import PatientUpload from "./PatientUpload";
import "./PatientsPage.css";

// Patient files: add the picked patient's PDFs on the left, see the saved ones on the right. The pick is in the top bar.
export default function PatientsPage({ visit, patients, patient, onFiles, onWaiting }: {
  visit: number;
  patients: Patient[] | null; // null: not loaded yet
  patient: Patient | null;
  onFiles: () => void; // the patient's PDFs changed
  onWaiting: (patientId: string, count: number) => void; // files chosen, not yet uploaded
}) {
  const chosen = patient?.id ?? "";
  const [picks, setPicks] = useState<Record<string, number>>({}); // by patient picked so far: a pick reloads that list only
  const [seen, setSeen] = useState("");
  if (chosen !== seen) {
    setSeen(chosen);
    if (chosen) setPicks((all) => ({ ...all, [chosen]: (all[chosen] ?? 0) + 1 }));
  }

  return (
    <main className="files-page">
      <h1 className="visually-hidden">Patient files</h1>
      {/* One per patient, only hidden on a switch, so an upload stays with the patient it was chosen for.
          A patient no longer on the list is removed, with what was loaded. */}
      {patients
        ?.filter((patient) => patient.id in picks)
        .map((patient) => (
          <div key={patient.id} hidden={patient.id !== chosen}>
            <PatientFiles patient={patient} reload={visit + picks[patient.id]} onFiles={onFiles} onWaiting={onWaiting} />
          </div>
        ))}
    </main>
  );
}

function PatientFiles({ patient, reload, onFiles, onWaiting }: {
  patient: Patient;
  reload: number;
  onFiles: () => void;
  onWaiting: (patientId: string, count: number) => void;
}) {
  const base = patientDocuments(patient.id);
  const uploads = useUploads(true, base);

  useEffect(() => {
    if (uploads.finished > 0) onFiles();
  }, [uploads.finished, onFiles]);

  const waiting = useCallback((count: number) => onWaiting(patient.id, count), [onWaiting, patient.id]);

  return (
    <div className="files">
      <PatientUpload
        busy={uploads.busy}
        onCount={waiting}
        onUpload={(files) => void uploads.uploadAll(files)}
        hint={`For ${patientLabel(patient)} · up to 50 MB and 500 pages each. A scan without selectable text can't be read.`}
      />
      <section className="files-card">
        <UploadStatus uploads={uploads.uploads} unreachable={uploads.unreachable} />
        <SavedDocuments base={base} title={`Documents for ${patientLabel(patient)}`} uploaded={uploads.finished + reload} onChanged={onFiles} />
      </section>
    </div>
  );
}

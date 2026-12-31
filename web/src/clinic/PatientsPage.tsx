import { useCallback, useEffect, useState } from "react";
import { UploadStatus } from "../documents/PdfUpload";
import SavedDocuments from "../documents/SavedDocuments";
import { useUploads } from "../documents/useUploads";
import { patientDocuments, type Patient } from "./api";
import DocumentRow, { DocumentHeading } from "./DocumentRow";
import PatientUpload from "./PatientUpload";
import FilesSplit from "./FilesSplit";
import type { SavedDocument } from "../documents/api";
import "./PatientsPage.css";

// Patient files: add the picked patient's PDFs on the left, see the saved ones on the right. The pick is in the top bar.
export default function PatientsPage({ visit, patients, patient, onFiles, onWaiting, onAsk }: {
  visit: number;
  patients: Patient[] | null; // null: not loaded yet
  patient: Patient | null;
  onFiles: () => void; // the patient's PDFs changed
  onWaiting: (patientId: string, count: number) => void; // files chosen, not yet uploaded
  onAsk: () => void;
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
            <PatientFiles patient={patient} reload={visit + picks[patient.id]} onFiles={onFiles} onWaiting={onWaiting} onAsk={onAsk} />
          </div>
        ))}
    </main>
  );
}

function PatientFiles({ patient, reload, onFiles, onWaiting, onAsk }: {
  patient: Patient;
  reload: number;
  onFiles: () => void;
  onWaiting: (patientId: string, count: number) => void;
  onAsk: () => void;
}) {
  const base = patientDocuments(patient.id);
  const uploads = useUploads(true, base);
  const [documents, setDocuments] = useState<SavedDocument[] | null>(null);
  const [adding, setAdding] = useState<boolean | null>(null); // null: not pressed yet
  const open = uploads.busy || (adding ?? uploads.uploads.length > 0); // an upload under way stays in sight

  useEffect(() => {
    if (uploads.finished > 0) onFiles();
  }, [uploads.finished, onFiles]);

  const waiting = useCallback((count: number) => onWaiting(patient.id, count), [onWaiting, patient.id]);

  return (
    <FilesSplit patientId={patient.id} documents={documents}>
      <div className="files">
        <div className="files-actions">
          <button type="button" className="secondary" aria-expanded={open} disabled={uploads.busy} onClick={() => setAdding(!open)}>
            Add PDFs
          </button>
          <button type="button" onClick={onAsk}>
            Ask the AI agent
          </button>
        </div>
        {/* Only hidden, so files chosen and not yet uploaded are kept. */}
        <div className={open ? "fold" : "fold closing"} inert={!open}>
          <div>
            <PatientUpload
              busy={uploads.busy}
              onCount={waiting}
              onUpload={(files) => {
                setAdding(true); // the results stay until the panel is closed
                void uploads.uploadAll(files);
              }}
              hint="PDF with selectable text · up to 50 MB and 500 pages"
            >
              <UploadStatus uploads={uploads.uploads} unreachable={uploads.unreachable} />
            </PatientUpload>
          </div>
        </div>
        <section className="files-card">
          <SavedDocuments
            base={base}
            title="Documents"
            Item={DocumentRow}
            heading={<DocumentHeading />}
            uploaded={uploads.finished + reload}
            onChanged={onFiles}
            onList={setDocuments}
            byYear
          />
        </section>
      </div>
    </FilesSplit>
  );
}

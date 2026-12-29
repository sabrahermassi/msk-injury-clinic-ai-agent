import { useCallback, useState } from "react";
import ListCard from "../ListCard";
import PageLayout from "../PageLayout";
import PdfUpload from "../documents/PdfUpload";
import SavedDocuments from "../documents/SavedDocuments";
import type { SavedDocument } from "../documents/api";
import { useUploads } from "../documents/useUploads";
import { patientDocuments, patientLabel, type Patient } from "./api";
import PatientRecord from "./PatientRecord";

// Patient files: upload the picked patient's PDFs and see the saved ones. The pick is in the menu.
export default function PatientsPage({ visit, patients, patient }: {
  visit: number;
  patients: Patient[] | null; // null: not loaded yet
  patient: Patient | null;
}) {
  const chosen = patient?.id ?? "";
  const [picks, setPicks] = useState<Record<string, number>>({}); // by patient picked so far: a pick reloads that list only
  const [seen, setSeen] = useState("");
  if (chosen !== seen) {
    setSeen(chosen);
    if (chosen) setPicks((all) => ({ ...all, [chosen]: (all[chosen] ?? 0) + 1 }));
  }

  const [lists, setLists] = useState<Record<string, SavedDocument[]>>({}); // each patient's PDFs, for the right column
  const keep = useCallback((id: string, documents: SavedDocument[]) => setLists((all) => ({ ...all, [id]: documents })), []);
  const shown = patient && lists[patient.id];

  return (
    <PageLayout
      title="Patient files"
      intro="Upload and check one patient's PDFs. A scan without selectable text can't be read."
      rail={
        <>
          <ListCard title="Good to upload" items={["Scan and MRI reports", "Referral and physio letters", "Lab results", "Discharge and surgery notes"]} />
          {shown && <PatientRecord documents={shown} />}
        </>
      }
    >
      {/* One per patient, only hidden on a switch, so an upload stays with the patient it was chosen for.
          A patient no longer on the list is removed, with what was loaded. */}
      {patients
        ?.filter((patient) => patient.id in picks)
        .map((patient) => (
          <div key={patient.id} hidden={patient.id !== chosen}>
            <PatientFiles patient={patient} reload={visit + picks[patient.id]} onList={keep} />
          </div>
        ))}
    </PageLayout>
  );
}

function PatientFiles({ patient, reload, onList }: {
  patient: Patient;
  reload: number;
  onList: (id: string, documents: SavedDocument[]) => void;
}) {
  const listed = useCallback((documents: SavedDocument[]) => onList(patient.id, documents), [onList, patient.id]);
  const base = patientDocuments(patient.id);
  const uploads = useUploads(true, base);
  return (
    <>
      <PdfUpload {...uploads} hint={`For ${patientLabel(patient)} · up to 50 MB and 500 pages each`} />
      <SavedDocuments base={base} title={`Documents for ${patientLabel(patient)}`} uploaded={uploads.finished + reload} onList={listed} />
    </>
  );
}

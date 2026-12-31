import { shortDate, type SavedDocument } from "../documents/api";
import type { Patient } from "./api";

function age(born: string): number {
  const [year, month, day] = born.split("-").map(Number);
  const today = new Date();
  const had = today.getMonth() + 1 > month || (today.getMonth() + 1 === month && today.getDate() >= day);
  return today.getFullYear() - year - (had ? 0 : 1);
}

// The patient in view, on every clinic page: the picker, then what is recorded about them.
export default function PatientBar({ patient, documents, failed, picker }: {
  patient: Patient;
  documents: SavedDocument[] | null;
  failed: boolean; // the documents could not be loaded
  picker: React.ReactNode;
}) {
  const facts = [
    ["Age", patient.born ? age(patient.born) : "not recorded"],
    ["Born", patient.born ? shortDate(patient.born) : "not recorded"],
    ["Documents", documents?.length],
    ["Pages", documents?.reduce((sum, document) => sum + document.page_count, 0)],
  ] as const;
  return (
    <div className="patient-bar">
      {picker}
      <dl>
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value ?? (failed ? "not loaded" : "…")}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

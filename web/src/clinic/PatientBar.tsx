import { shortDate, type SavedDocument } from "../documents/api";
import Heart from "../Heart";
import { initials } from "../initials";
import type { Patient } from "./api";

function age(born: string): number {
  const [year, month, day] = born.split("-").map(Number);
  const today = new Date();
  const had = today.getMonth() + 1 > month || (today.getMonth() + 1 === month && today.getDate() >= day);
  return today.getFullYear() - year - (had ? 0 : 1);
}

function longest(documents: SavedDocument[]): string {
  const most = documents.reduce((top, document) => Math.max(top, document.page_count), 0);
  return most ? `${most} ${most === 1 ? "page" : "pages"}` : "—";
}

function lastDate(documents: SavedDocument[]): string {
  const newest = documents.map((document) => document.doc_date ?? "").sort((a, b) => a.localeCompare(b)).at(-1);
  return newest ? shortDate(newest) : "No date";
}

// The patient in view, on every clinic page: the picker, then what is recorded about them.
export default function PatientBar({ patient, documents, failed, picker, large = false }: {
  patient: Patient;
  documents: SavedDocument[] | null;
  failed: boolean; // the documents could not be loaded
  picker: React.ReactNode;
  large?: boolean; // the patient's own page: more room, and the date of the last record
}) {
  const facts = [
    ["Age", patient.born ? age(patient.born) : "not recorded"],
    ["Born", patient.born ? shortDate(patient.born) : "not recorded"],
    ["Documents", documents?.length],
    ["Pages", documents?.reduce((sum, document) => sum + document.page_count, 0)],
    ["Longest PDF", documents && longest(documents)],
    ...(large ? [["Last record", documents && lastDate(documents)] as const] : []),
  ] as const;
  return (
    <div className={large ? "patient-bar large" : "patient-bar"}>
      <span className="app-name">
        <Heart size={26} /> MSK Query AI
      </span>
      <div className="patient-who">
        <span className="avatar" aria-hidden="true">
          {initials(patient.name)}
        </span>
        {picker}
      </div>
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

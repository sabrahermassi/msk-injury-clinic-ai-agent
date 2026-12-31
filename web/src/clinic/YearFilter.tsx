import type { SavedDocument } from "../documents/api";
import { yearOf } from "./yearOf";


// Narrows a long list to one year. Not shown when every document has the same one.
export default function YearFilter({ documents, value, onChange }: { documents: SavedDocument[]; value: string; onChange: (year: string) => void }) {
  const years = [...new Set(documents.map(yearOf))].sort((a, b) => Number(a === "No date") - Number(b === "No date") || b.localeCompare(a));
  if (years.length < 2) return null;
  return (
    <label className="year-filter">
      <span>Year</span>
      <span className="drop">
        <select value={value} onChange={(event) => onChange(event.target.value)}>
          <option value="">All years</option>
          {years.map((year) => (
            <option key={year} value={year}>
              {year}
            </option>
          ))}
        </select>
      </span>
    </label>
  );
}

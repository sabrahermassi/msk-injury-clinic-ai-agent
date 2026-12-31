import type { ReactNode } from "react";
import type { SavedDocument } from "../documents/api";
import YearFilter from "./YearFilter";
import { yearOf } from "./yearOf";

// The top row of a patient's file list: its name and count, then the year and what can be added.
export default function ListHead({
  title,
  documents,
  year,
  onYear,
  children,
}: {
  title: string;
  documents: SavedDocument[] | null;
  year: string;
  onYear: (year: string) => void;
  children?: ReactNode;
}) {
  return (
    <div className="list-head">
      <h2>{title}</h2>
      {documents && <span className="list-count">{documents.filter((document) => !year || yearOf(document) === year).length}</span>}
      <div className="list-tools">
        <YearFilter documents={documents ?? []} value={year} onChange={onYear} />
        {children}
      </div>
    </div>
  );
}

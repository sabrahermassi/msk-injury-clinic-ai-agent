import CountsCard from "../CountsCard";
import ListCard from "../ListCard";
import { DOC_TYPE_LABELS, shortDate, type SavedDocument } from "../documents/api";

// The right column of Patient files, counted from the patient's saved PDFs.
export default function PatientRecord({ documents }: { documents: SavedDocument[] }) {
  const regions = new Map<string, number>();
  for (const { body_part } of documents) {
    const region = body_part?.trim().toLowerCase().replace(/^(left|right|both|bilateral)\s+/, ""); // one region, either side
    if (region) regions.set(region, (regions.get(region) ?? 0) + 1);
  }
  const latest = documents
    .filter((document) => document.doc_date !== null)
    .sort((a, b) => b.doc_date!.localeCompare(a.doc_date!))[0];
  const counts = [
    { label: "PDFs", count: documents.length },
    { label: "body regions", count: regions.size },
    { label: "pages", count: documents.reduce((sum, document) => sum + document.page_count, 0) },
  ];
  return (
    <>
      <CountsCard title="Patient record" counts={counts} />
      {regions.size > 0 && (
        <ListCard
          title="Body regions"
          items={[...regions].map(([region, count]) => `${region[0].toUpperCase()}${region.slice(1)} · ${count} ${count === 1 ? "PDF" : "PDFs"}`)}
        />
      )}
      {latest && (
        <ListCard
          title="Newest dated document"
          items={[latest.title, [latest.doc_type && DOC_TYPE_LABELS[latest.doc_type], shortDate(latest.doc_date!)].filter(Boolean).join(" · ")]}
        />
      )}
    </>
  );
}

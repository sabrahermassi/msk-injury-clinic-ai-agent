import { use, useState, type MouseEvent } from "react";
import DeleteButton from "../DeleteButton";
import { pageCount, readableName, shortDate, type SavedDocument } from "../documents/api";
import { DocumentDetails } from "../documents/DocumentCard";
import Fold from "../Fold";
import { ViewDocument } from "./viewDocument";

export const DocumentHeading = () => (
  <div className="doc-columns" aria-hidden="true">
    <span>Document</span>
    <span>Date</span>
    <span>Author</span>
    <span>Body region</span>
  </div>
);

// One of the patient's PDFs as a table row. The row opens what was read from it, to check and fix.
export default function DocumentRow({
  document,
  base,
  onChanged,
  onDeleted,
  readOnly = false,
  hidden = false,
}: {
  document: SavedDocument;
  base: string;
  onChanged: (fixed: SavedDocument) => void;
  onDeleted: () => void;
  readOnly?: boolean; // the demo: nothing to edit or delete
  hidden?: boolean; // filtered out of the list
}) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const name = readableName(document.title);
  const view = use(ViewDocument);
  const regions = (document.body_part ?? "").split(",").map((region) => region.trim()).filter(Boolean);

  function toggle(event: MouseEvent) {
    if (!(event.target as Element).closest("a, button")) setOpen(!open);
  }

  return (
    <li className="doc-card" hidden={hidden}>
      <div className="doc-row" onClick={toggle}>
        <div>
          <h3>{name}</h3>
          <small>{pageCount(document)}</small>
        </div>
        <span>{document.doc_date ? shortDate(document.doc_date) : "No date"}</span>
        <span>{document.doctor ?? "—"}</span>
        <span className="regions" title={regions.length > 3 ? regions.join(", ") : undefined}>
          {regions.length === 0 && "—"}
          {regions.slice(0, 3).map((region, index) => (
            <span key={index} className="region">
              {region}
            </span>
          ))}
          {regions.length > 3 && <span className="region">+{regions.length - 3}</span>}
        </span>
        <div className="doc-actions">
          <button type="button" className="secondary" aria-label={`View ${name}`} onClick={(event) => view(document.id, event.currentTarget)}>
            View
          </button>
          <button type="button" className="secondary more" aria-label={`More about ${name}`} aria-expanded={open} onClick={() => setOpen(!open)}>
            ⋮
          </button>
        </div>
      </div>
      {/* A closed row being edited stays mounted, only hidden: closing it must not lose what was typed. */}
      <div hidden={editing && !open}>
      <Fold open={open || editing}>
        <p className="doc-file">{document.title}</p>
        <DocumentDetails document={document} base={base} editing={editing} onEditing={setEditing} onSaving={setSaving} onChanged={onChanged} />
        {!readOnly && (
          <DeleteButton url={`${base}/${document.id}`} what="PDF" onDeleted={onDeleted}>
            {(remove, question) => (
              <>
                <div className="doc-actions">
                  <button type="button" className="secondary" disabled={saving} aria-expanded={editing} onClick={() => setEditing(!editing)}>
                    Edit details
                  </button>
                  {remove}
                </div>
                {question}
              </>
            )}
          </DeleteButton>
        )}
      </Fold>
      </div>
    </li>
  );
}

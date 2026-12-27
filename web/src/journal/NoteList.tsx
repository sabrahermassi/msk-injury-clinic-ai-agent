import { useRef, useState } from "react";
import { DeleteQuestion } from "../DeleteButton";
import Fold from "../Fold";
import type { Note } from "../ask-notes/api";
import { documentFileUrl, shortDate, type SavedDocument } from "../documents/api";
import type { JournalNote } from "./api";
import CheckFields from "./CheckFields";
import { painClass, sentenceCase } from "./words";

type Entry = { kind: "note"; note: JournalNote } | { kind: "document"; document: SavedDocument };

const dateOf = (entry: Entry) => (entry.kind === "note" ? entry.note.note_date : entry.document.doc_date);

// Newest first, no date last. Array.sort is stable, so entries with the same date keep their order.
function byDate(a: Entry, b: Entry): number {
  const first = dateOf(a);
  const second = dateOf(b);
  if (first === second) return 0;
  if (first === null) return 1;
  if (second === null) return -1;
  return second.localeCompare(first);
}

// One note. Its edit fields or its delete question open below it, never both, so the two buttons stay where they are.
function NoteRow({
  note,
  editing,
  onEdit,
  onAsking,
  onDeleted,
  onEdited,
}: {
  note: JournalNote;
  editing: boolean;
  onEdit: (open: boolean) => void;
  onAsking: (open: boolean) => void;
  onDeleted: () => void;
  onEdited: (note: Note) => void;
}) {
  const [asking, setAsked] = useState(false); // the delete question
  const setAsking = (open: boolean) => {
    setAsked(open);
    onAsking(open);
  };
  const [deleting, setDeleting] = useState(false);
  const [lost, setLost] = useState(""); // why a save failed after its form was closed
  const deleteButton = useRef<HTMLButtonElement>(null);
  return (
    <li>
      <span className="when">{note.note_date ? shortDate(note.note_date) : "No date"}</span>
      <div className="what">
        <span className="part">{sentenceCase(note.body_part ?? "Body part unknown")}</span>
        <p className="note-text">{note.text}</p>
      </div>
      <div className="tags">
        <span className={note.severity === null ? "pill" : `pill ${painClass(note.severity)}`}>{note.severity === null ? "No pain level" : `${note.severity} / 10`}</span>
        <button
          type="button"
          className="secondary"
          disabled={deleting}
          aria-expanded={editing}
          onClick={() => {
            setLost("");
            setAsking(false);
            onEdit(!editing);
          }}
        >
          Edit fields
        </button>
        <button
          ref={deleteButton}
          type="button"
          className="secondary delete-open"
          disabled={deleting}
          aria-label="Delete this note"
          aria-expanded={asking}
          onClick={() => {
            onEdit(false);
            setAsking(true);
          }}
        >
          Delete
        </button>
      </div>
      <Fold open={editing}>
        <CheckFields noteId={note.id} initial={note} onSkip={() => onEdit(false)} onSaved={onEdited} onFixed={() => onEdit(false)} onLost={setLost} />
      </Fold>
      {lost && (
        <p className="error" role="alert">
          Your changes were not saved. {lost}
        </p>
      )}
      <Fold open={asking} reveal>
        <DeleteQuestion
          url={`/api/notes/${note.id}`}
          what="note"
          onDeleted={onDeleted}
          onBusy={setDeleting}
          onCancel={() => {
            setAsking(false);
            deleteButton.current?.focus();
          }}
        />
      </Fold>
    </li>
  );
}

// Only `step` rows at first, so a long journal never fills the page. With no documents the notes keep the order they came in:
// a typed search puts the best match first.
export default function NoteList({
  notes,
  documents = [],
  step,
  onDeleted,
  onEdited,
}: {
  notes: JournalNote[];
  documents?: SavedDocument[];
  step: number;
  onDeleted: (noteId: number) => void;
  onEdited: (note: Note) => void;
}) {
  const [shown, setShown] = useState(step);
  const [editing, setEditing] = useState<number | null>(null); // one edit form at a time
  const [asked, setAsked] = useState<ReadonlySet<number>>(new Set()); // rows with their delete question open
  const entries: Entry[] = [
    ...notes.map((note): Entry => ({ kind: "note", note })),
    ...documents.map((document): Entry => ({ kind: "document", document })),
  ];
  if (documents.length > 0) entries.sort(byDate);
  // a newer note must not push an open row out of view
  const visible = entries.filter((entry, at) => at < shown || (entry.kind === "note" && (editing === entry.note.id || asked.has(entry.note.id))));
  return (
    <>
      <ul className="results">
        {visible.map((entry) =>
          entry.kind === "note" ? (
            <NoteRow
              key={`note-${entry.note.id}`}
              note={entry.note}
              editing={editing === entry.note.id}
              onEdit={(open) => setEditing((now) => (open ? entry.note.id : now === entry.note.id ? null : now))}
              onAsking={(open) =>
                setAsked((ids) => {
                  const next = new Set(ids);
                  if (open) next.add(entry.note.id);
                  else next.delete(entry.note.id);
                  return next;
                })
              }
              onDeleted={() => onDeleted(entry.note.id)}
              onEdited={onEdited}
            />
          ) : (
            <li key={`document-${entry.document.id}`}>
              <span className="when">{entry.document.doc_date ? shortDate(entry.document.doc_date) : "No date"}</span>
              <div className="what">
                <span className="part">{sentenceCase(entry.document.body_part ?? "Body part unknown")}</span>
                <p className="note-text">{entry.document.diagnosis ?? entry.document.title}</p>
                <p className="doc-line">
                  {[entry.document.doctor, entry.document.clinic, entry.document.title].filter(Boolean).join(" · ")}
                </p>
              </div>
              <div className="tags">
                <span className="pill">PDF</span>
                <a className="open-pdf" href={documentFileUrl(entry.document.id)} target="_blank" rel="noopener noreferrer">
                  Open PDF
                </a>
              </div>
            </li>
          ),
        )}
      </ul>
      {entries.length > visible.length && (
        <button type="button" className="secondary show-more" onClick={() => setShown((n) => n + step)}>
          Show more ({entries.length - visible.length} left)
        </button>
      )}
    </>
  );
}

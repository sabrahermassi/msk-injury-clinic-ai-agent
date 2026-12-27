import { useEffect, useRef, useState } from "react";
import { fetchNote, type Note } from "../ask-notes/api";
import { FixRefused, messageFor } from "../server-message";
import { fixFields, type NoteFields } from "./api";
import Failed from "./Failed";
import PainSlider from "./PainSlider";

// The fields as the form holds them ("" = unknown).
const asShown = (note: NoteFields) => ({
  injury: note.injury ?? "",
  body_part: note.body_part ?? "",
  cause: note.cause ?? "",
  severity: note.severity === null ? "" : String(note.severity),
  note_date: note.note_date ?? "",
});
type Shown = ReturnType<typeof asShown>;
const EMPTY: Shown = { injury: "", body_part: "", cause: "", severity: "", note_date: "" };

const saves = new Map<number, number>(); // the latest save started for each note

// The fields the model read from the note just saved, to confirm or fix. Each saved note gets its own form (a new `key`), so a
// late answer about a note that was skipped or deleted can't change the next one.
export default function CheckFields({
  noteId,
  initial,
  created,
  onSkip,
  onSaved,
  onFixed,
  onLost,
}: {
  noteId: number;
  initial?: NoteFields; // already at hand: the form opens filled in
  created?: boolean; // left out: an older note is being edited, not a new one checked
  onSkip: () => void;
  onSaved: (note: Note) => void; // the note changed, even if this form has closed meanwhile
  onFixed: () => void;
  onLost: (message: string) => void; // the save failed after this form had closed
}) {
  const [fixing, setFixing] = useState(false); // the fixes are being saved: the fields are locked
  const [error, setError] = useState("");
  // The fields load after the save: a failed load must not look like a failed save.
  const [start] = useState(() => (initial ? asShown(initial) : null));
  const [fieldsLoaded, setFieldsLoaded] = useState(start !== null);
  const [fieldsError, setFieldsError] = useState("");
  const [attempt, setAttempt] = useState(0); // "Try again" adds one
  const [fields, setFields] = useState<Shown>(start ?? EMPTY); // the fields as the form shows them
  const set = (name: keyof Shown, value: string) => setFields((now) => ({ ...now, [name]: value }));
  const [loaded, setLoaded] = useState(start ? JSON.stringify(start) : ""); // the fields as read, to tell whether one was changed
  const shown = useRef(false); // false once this form is gone
  const form = useRef<HTMLDivElement>(null);

  useEffect(() => {
    shown.current = true;
    return () => {
      shown.current = false;
    };
  }, []);

  // Read even when the fields are at hand: the list they came from may not have the last save yet.
  useEffect(() => {
    let current = true;
    fetchNote(noteId)
      .then((note) => {
        if (!current) return;
        const read = asShown(note);
        const was = start ?? EMPTY;
        setFields((now) => {
          const next = { ...now };
          for (const name of Object.keys(next) as (keyof Shown)[]) {
            if (next[name] === was[name]) next[name] = read[name]; // what was typed meanwhile stays
          }
          return next;
        });
        setLoaded(JSON.stringify(read));
        setFieldsLoaded(true);
      })
      .catch((failure: unknown) => {
        // with fields already shown, Save reads them again and says if that fails
        if (current && !start) setFieldsError(`The note is saved, but its details couldn't be loaded. ${messageFor(failure, "")}`.trim());
      });
    return () => {
      current = false;
    };
  }, [noteId, attempt, start]);

  const changed = fieldsLoaded && JSON.stringify(fields) !== loaded;

  // A closing form is still on screen for its slide, but nobody reads it any more.
  const open = () => shown.current && !form.current?.closest("[inert]");

  function handleFix() {
    const was = JSON.parse(loaded) as Shown;
    setFixing(true);
    setError("");
    const turn = (saves.get(noteId) ?? 0) + 1;
    saves.set(noteId, turn);
    // All five fields are replaced, so an untouched one is read again: it may have been corrected on another page meanwhile.
    fetchNote(noteId)
      .then((now) => {
        const words = (name: "injury" | "body_part" | "cause") => (fields[name] === was[name] ? now[name] : fields[name].trim() || null);
        return fixFields(noteId, {
          injury: words("injury"),
          body_part: words("body_part"),
          cause: words("cause"),
          severity: fields.severity === was.severity ? now.severity : fields.severity ? Number(fields.severity) : null,
          note_date: fields.note_date === was.note_date ? now.note_date : fields.note_date || null,
        });
      })
      // a newer save of this note started meanwhile: this answer may hold older values, so read it again
      .then((note) => (saves.get(noteId) === turn ? note : fetchNote(noteId)))
      .then((note) => {
        onSaved(note);
        if (open()) onFixed();
      })
      .catch((failure: unknown) => {
        const message = failure instanceof FixRefused ? failure.message : messageFor(failure, "Saving the fixes failed. Check the details and try again.");
        if (open()) setError(message);
        else onLost(message);
      })
      .finally(() => setFixing(false));
  }

  return (
    <div className="confirm" ref={form}>
      {created === undefined && <h3>Edit this note's fields</h3>}
      <p>
        {fieldsLoaded && created !== undefined && "Details we read (optional to fix). "}
        {fieldsLoaded && "Fix any that are wrong; leave one empty if it isn't known."}
      </p>
      {fieldsError && (
        <Failed
          message={fieldsError}
          onRetry={() => {
            setFieldsError("");
            setAttempt((n) => n + 1);
          }}
        />
      )}
      {!fieldsLoaded && !fieldsError && <p className="loading">Loading the details…</p>}
      {fieldsLoaded && (
        <fieldset className="confirm-fields" disabled={fixing}>
          <div className="filters">
            <label className="filter">
              Injury
              <input value={fields.injury} maxLength={200} onChange={(event) => set("injury", event.target.value)} />
            </label>
            <label className="filter">
              Body part
              <input value={fields.body_part} maxLength={100} onChange={(event) => set("body_part", event.target.value)} />
            </label>
            <label className="filter">
              Cause
              <input value={fields.cause} maxLength={200} onChange={(event) => set("cause", event.target.value)} />
            </label>
            <label className="filter">
              Date
              <input type="date" value={fields.note_date} onChange={(event) => set("note_date", event.target.value)} />
            </label>
            <PainSlider
              label="Pain"
              name="Pain level"
              value={Number(fields.severity || 0)}
              words={fields.severity ? `${fields.severity} out of 10` : "Not known"}
              onChange={(level) => set("severity", level ? String(level) : "")}
            />
          </div>
        </fieldset>
      )}
      {error && <p className="error">{error}</p>}
      <div className="confirm-buttons">
        {fieldsLoaded && (
          <button type="button" className={changed ? undefined : "secondary"} disabled={fixing || !changed} onClick={handleFix}>
            {fixing ? "Saving…" : created === undefined ? "Save" : "Save fixes"}
          </button>
        )}
        <button type="button" className={changed || created === undefined ? "secondary" : undefined} disabled={fixing} onClick={onSkip}>
          {created === undefined ? "Cancel" : !fieldsLoaded ? "Skip" : changed ? "Discard changes" : "Done"}
        </button>
      </div>
    </div>
  );
}

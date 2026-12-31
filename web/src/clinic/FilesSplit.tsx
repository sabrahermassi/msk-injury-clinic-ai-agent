import { useEffect, useRef, useState, type ReactNode } from "react";
import type { SavedDocument } from "../documents/api";
import { slide } from "../slide";
import RecordViewer, { type Target } from "./RecordViewer";
import { ViewDocument } from "./viewDocument";

// Patient files with the PDFs on the right once a row's View is pressed, in the same window the agent page has.
export default function FilesSplit({ patientId, documents, children }: { patientId: string; documents: SavedDocument[] | null; children: ReactNode }) {
  const [target, setTarget] = useState<Target | null>(null);
  const [presses, setPresses] = useState(0); // the same PDF pressed again jumps to its start again
  const open = !!target && !!documents?.some((document) => document.id === target.documentId);

  const viewer = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  // The focus follows the window: into it, so Escape works and a full-screen one is not typed behind, then back to View.
  useEffect(() => {
    if (target) viewer.current?.focus({ preventScroll: true });
    else opener.current?.focus();
  }, [target]);

  function view(documentId: number, pressed: HTMLElement) {
    opener.current = pressed;
    setPresses(presses + 1);
    slide(() => setTarget({ documentId, page: 1, key: `view-${documentId}-${presses}` }));
  }

  return (
    <ViewDocument value={view}>
      <div className={open ? "files-split viewing" : "files-split"}>
        {children}
        {open && (
          <aside ref={viewer} tabIndex={-1} className="files-viewer card" aria-label="Patient records" onKeyDown={(event) => event.key === "Escape" && slide(() => setTarget(null))}>
            <RecordViewer patientId={patientId} documents={documents!} target={target} looking={false} onClose={() => slide(() => setTarget(null))} />
          </aside>
        )}
      </div>
    </ViewDocument>
  );
}

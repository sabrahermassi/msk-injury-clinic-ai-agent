import { useEffect, useState } from "react";
import { fetchDocuments, type SavedDocument } from "../documents/api";
import { messageFor } from "../server-message";
import { patientDocuments } from "./api";

// One patient's PDFs, asked for again when `visit` goes up. null: not loaded yet, never another patient's list.
export default function usePatientDocuments(patientId: string | undefined, visit: number) {
  const [attempt, setAttempt] = useState(0); // "Try again" adds one
  const [loaded, setLoaded] = useState<{ id: string; documents: SavedDocument[] | null; error: string } | null>(null);

  useEffect(() => {
    if (!patientId) return;
    let current = true;
    fetchDocuments(patientDocuments(patientId)).then(
      (documents) => current && setLoaded({ id: patientId, documents, error: "" }),
      (failure: unknown) =>
        current && setLoaded({ id: patientId, documents: null, error: messageFor(failure, "Could not load the documents. Try again in a moment.") }),
    );
    return () => {
      current = false;
    };
  }, [patientId, visit, attempt]);

  const shown = loaded && loaded.id === patientId ? loaded : null;
  return { documents: shown?.documents ?? null, error: shown?.error ?? "", retry: () => setAttempt((n) => n + 1) };
}

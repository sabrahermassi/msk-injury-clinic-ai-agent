import { useEffect, useRef, useState, type ReactNode } from "react";
import ListHead from "../clinic/ListHead";
import { yearOf } from "../clinic/yearOf";
import Failed from "../journal/Failed";
import DocumentCard from "./DocumentCard";
import { fetchDocuments, MY_DOCUMENTS, type SavedDocument } from "./api";
import { messageFor } from "../server-message";
import "./UploadPage.css";

// `uploaded` goes up as each upload ends and on each visit: the list reloads. `onChanged` reports a fixed or deleted PDF.
export default function SavedDocuments({
  uploaded,
  onChanged,
  onList,
  base = MY_DOCUMENTS,
  title = "Your documents",
  Item = DocumentCard,
  heading,
  byYear = false,
  action,
  under,
}: {
  uploaded: number;
  onChanged?: () => void;
  onList?: (documents: SavedDocument[]) => void; // the list as shown, for a page that counts it
  base?: string;
  title?: string;
  Item?: typeof DocumentCard; // how one PDF is shown
  heading?: ReactNode; // over the list, when there is one
  byYear?: boolean; // a drop-down that narrows the list to one year
  action?: ReactNode; // a button beside the year, only with byYear
  under?: ReactNode; // between that row and the list, only with byYear
}) {
  const [documents, setDocuments] = useState<SavedDocument[] | null>(null);
  const [error, setError] = useState("");
  const [picked, setYear] = useState("");
  // the last PDF of the picked year can be deleted or re-dated: the whole list shows again
  const year = documents?.some((document) => yearOf(document) === picked) ? picked : "";
  const [attempt, setAttempt] = useState(0); // "Try again" adds one
  const fixes = useRef(0); // goes up with each saved correction and each delete: a list asked for before it is out of date

  useEffect(() => {
    let current = true; // false once a newer request started: a late, older answer is ignored
    const askedAt = fixes.current;
    fetchDocuments(base)
      .then((found) => {
        if (!current) return;
        if (fixes.current !== askedAt) {
          setAttempt((n) => n + 1); // a correction or a delete was saved while this list was on its way: ask again, never show it
          return;
        }
        setDocuments(found);
        setError("");
      })
      .catch((failure: unknown) => {
        if (current) setError(messageFor(failure, "Could not load the documents. Try again in a moment."));
      });
    return () => {
      current = false;
    };
  }, [base, uploaded, attempt]);

  useEffect(() => {
    if (documents) onList?.(documents);
  }, [documents, onList]);

  return (
    <>
      {byYear ? (
        <ListHead title={title} documents={documents} year={year} onYear={setYear}>
          {action}
        </ListHead>
      ) : (
        <h2 className="section-title">{title}</h2>
      )}
      {under}
      {error && (
        <Failed
          message={error}
          onRetry={() => {
            setError("");
            setAttempt((n) => n + 1);
          }}
        />
      )}
      {documents === null && !error && <p className="loading">Loading the documents…</p>}
      {documents !== null && documents.length === 0 && <p className="empty">No documents yet.</p>}
      {documents !== null && documents.length > 0 && (
        <>
          {heading}
          <ul className="doc-list">
            {documents.map((document) => (
              <Item
                hidden={!!year && yearOf(document) !== year}
                key={document.id}
                document={document}
                base={base}
                onChanged={(fixed) => {
                  fixes.current += 1;
                  onChanged?.();
                  setDocuments((all) => all && all.map((doc) => (doc.id === fixed.id ? fixed : doc)));
                }}
                onDeleted={() => {
                  fixes.current += 1;
                  onChanged?.();
                  setDocuments((all) => all && all.filter((doc) => doc.id !== document.id));
                }}
              />
            ))}
          </ul>
        </>
      )}
    </>
  );
}

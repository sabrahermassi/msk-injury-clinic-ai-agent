import type { Status, useUploads } from "./useUploads";
import "./UploadPage.css";

const LABELS: Record<Status, string> = {
  sending: "Waiting",
  waiting: "Waiting",
  retrying: "Waiting to try again",
  reading: "Reading",
  saved: "Saved",
  already: "Already saved",
  refused: "Not saved",
  unsure: "Check saved documents", // the result is not known: the PDF may be saved
};

export default function PdfUpload({
  uploads,
  busy,
  unreachable,
  uploadAll,
  hint = "Up to 10 MB and 50 pages each",
}: ReturnType<typeof useUploads> & { hint?: string }) {
  return (
    <section className="upload-card">
      <label className={busy ? "file-pick busy" : "file-pick"}>
        <input
          className="file-input"
          type="file"
          accept="application/pdf,.pdf"
          multiple
          disabled={busy}
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            event.target.value = ""; // the same file can be chosen again
            if (files.length > 0) void uploadAll(files);
          }}
        />
        <span className="file-pick-button">{busy ? "Uploading…" : "Choose PDFs"}</span>
        <span className="file-pick-hint">{hint}</span>
      </label>

      <UploadStatus uploads={uploads} unreachable={unreachable} />
    </section>
  );
}

export function UploadStatus({ uploads, unreachable }: Pick<ReturnType<typeof useUploads>, "uploads" | "unreachable">) {
  return (
    <>
      {unreachable && (
        <p className="upload-message error" role="alert">
          Could not check on your uploads. Trying again.
        </p>
      )}
      {uploads.length > 0 && (
        <ul className="upload-status" aria-live="polite">
          {uploads.map((upload) => (
            <li key={upload.key} className={`upload-${upload.status}`}>
              <span className="upload-name">{upload.name}</span>
              <span className="upload-state">{LABELS[upload.status]}</span>
              {upload.message && (
                <span className={upload.status === "refused" ? "upload-message error" : "upload-message"}>{upload.message}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

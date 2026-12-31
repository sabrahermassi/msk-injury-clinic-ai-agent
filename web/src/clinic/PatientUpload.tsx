import { useEffect, useState } from "react";
import ClinicIcon from "./ClinicIcon";

const size = (bytes: number) =>
  bytes < 100 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
const isPdf = (file: File) => file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
const same = (a: File, b: File) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

// Files wait here until "Start upload", so a wrong one can be taken out before it reaches the patient.
export default function PatientUpload({ hint, busy, onUpload, onCount }: {
  hint: string;
  busy: boolean;
  onUpload: (files: File[]) => void;
  onCount: (waiting: number) => void;
}) {
  const [staged, setStaged] = useState<File[]>([]);
  const [skipped, setSkipped] = useState(0); // dropped files that are not PDFs

  useEffect(() => onCount(staged.length), [staged.length, onCount]);

  function add(files: File[]) {
    const pdfs = files.filter(isPdf);
    setSkipped(files.length - pdfs.length);
    setStaged((all) => [...all, ...pdfs.filter((file) => !all.some((kept) => same(kept, file)))]);
  }

  return (
    // The whole card takes a drop: a file that misses it is opened by the browser, which leaves the app.
    <section
      className="files-card"
      aria-labelledby="add-documents"
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault();
        add(Array.from(event.dataTransfer.files));
      }}
    >
      <h2 id="add-documents">Add documents</h2>
      <div className="drop-zone">
        <ClinicIcon name="upload-simple" />
        <p>Drag PDFs here, or</p>
        <label className="file-pick">
          <input
            className="file-input"
            type="file"
            accept="application/pdf,.pdf"
            multiple
            onChange={(event) => {
              add(Array.from(event.target.files ?? []));
              event.target.value = ""; // the same file can be chosen again
            }}
          />
          <span className="file-pick-button">Choose PDFs</span>
        </label>
        <small>{hint}</small>
      </div>
      {skipped > 0 && (
        <p className="error" role="alert">
          {skipped === 1 ? "1 file was left out: it is not a PDF." : `${skipped} files were left out: they are not PDFs.`} Choose PDF files only.
        </p>
      )}
      {staged.length > 0 && (
        <>
          <div className="staged-head">
            <h3>
              Ready to upload ({staged.length} · {size(staged.reduce((sum, file) => sum + file.size, 0))})
            </h3>
            <div>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setStaged([]);
                  setSkipped(0);
                }}
              >
                Clear all
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  onUpload(staged);
                  setStaged([]);
                }}
              >
                {busy ? "Uploading…" : "Start upload"}
              </button>
            </div>
          </div>
          <ul className="staged">
            {staged.map((file) => (
              <li key={`${file.name}-${file.size}-${file.lastModified}`}>
                <span>{file.name}</span>
                <small>{size(file.size)}</small>
                <button type="button" aria-label={`Remove ${file.name}`} title="Remove" onClick={() => setStaged((all) => all.filter((kept) => kept !== file))}>
                  <ClinicIcon name="trash" />
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

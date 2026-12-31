// Medical PDFs: the shapes the TS API sends back, and the calls for them. `base` is whose PDFs: yours, or one patient's.

import { callApi } from "../call-api";
import { RECORDED } from "../demo/mode";
import { failure, fixFailure } from "../server-message";

export const MY_DOCUMENTS = "/api/documents";

export type DocType = "report" | "letter" | "lab_result";

// The 8 fields of a document. null means the PDF does not say.
export type DocumentFields = {
  doc_date: string | null;
  doctor: string | null;
  clinic: string | null;
  diagnosis: string | null;
  medications: string | null;
  follow_ups: string | null;
  body_part: string | null;
  doc_type: DocType | null;
};

export type SavedDocument = DocumentFields & { id: number; title: string; page_count: number };

// created: false = already saved; blank_pages: no text, not searchable
export type UploadResult = { document: SavedDocument; created: boolean; chunks: number; blank_pages: number[] };

// The upload's 202: the file is saved, and a job will read it.
export type Queued = { job_id: number };

export type Job = {
  id: number;
  title: string;
  state: "uploading" | "waiting" | "running" | "done" | "failed" | "dead";
  message: string | null; // why it was not saved
  tries: number; // above 0 on a waiting job: it is waiting to try again
  chunks: number | null;
  blank_pages: number[];
};

// `uncertain`: the PDF may still have been saved (a timeout, a 502, a failed connection, an answer that could not be read).
// Only a coded refusal means "not saved".
export class UploadFailed extends Error {
  readonly uncertain: boolean;
  constructor(message: string, uncertain = false) {
    super(message);
    this.uncertain = uncertain;
  }
}

const UPLOAD_FALLBACK = "Uploading failed. Try again in a moment.";

// The TS API answers a refusal as {"detail": {"code", "message"}} and its own failures as {"error"}. Only a coded refusal is
// certain: any other failed answer (a gateway's 503, the API's 502 or 504) may have come after the file was saved.
async function uploadFailure(response: Response): Promise<UploadFailed> {
  const body: unknown = await response.json().catch(() => null);
  if (typeof body === "object" && body !== null) {
    const { detail, error } = body as { detail?: { code?: unknown; message?: unknown }; error?: unknown };
    if (typeof detail?.message === "string") return new UploadFailed(detail.message, typeof detail.code !== "string");
    if (typeof error === "string") return new UploadFailed(error, response.status !== 429); // over a limit: not saved
  }
  return new UploadFailed(UPLOAD_FALLBACK, true);
}

// One PDF. A new file is queued to be read; a file saved before comes back at once.
export async function uploadDocument(file: File, base: string): Promise<UploadResult | Queued> {
  const form = new FormData();
  form.append("file", file);
  let response: Response;
  try {
    response = await callApi(base, { method: "POST", body: form });
  } catch {
    throw new UploadFailed(UPLOAD_FALLBACK, true);
  }
  if (!response.ok) throw await uploadFailure(response);
  try {
    return await response.json();
  } catch {
    throw new UploadFailed("The answer could not be read. The file may have been saved: check the saved documents.", true);
  }
}

export async function fetchJobs(base: string): Promise<Job[]> {
  const response = await callApi(`${base}/jobs`);
  if (!response.ok) throw await failure(response, "Could not check on your uploads");
  return (await response.json()).jobs;
}

export async function fetchDocuments(base = MY_DOCUMENTS): Promise<SavedDocument[]> {
  const response = await callApi(base);
  if (!response.ok) throw await failure(response, "Could not load the documents");
  return (await response.json()).documents;
}

// All 8 fields are sent; null means unknown.
export async function fixDocumentFields(id: number, fields: DocumentFields, base: string): Promise<SavedDocument> {
  const response = await callApi(`${base}/${id}/fields`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  });
  if (!response.ok) throw await fixFailure(response);
  return response.json();
}

// The saved PDF, for the browser's own viewer. `#page=N` opens it at that page.
export function documentFileUrl(id: number, page?: number, base = MY_DOCUMENTS): string {
  const file = RECORDED ? `/demo/files/${id}.pdf` : `${base}/${id}/file`;
  return `${file}${page ? `#page=${page}` : ""}`;
}

export const pageCount = (document: SavedDocument) => `${document.page_count} ${document.page_count === 1 ? "page" : "pages"}`;

// "2024-02-07-physiotherapy-report.pdf" → "Physiotherapy report". The date has its own place beside the name.
export function readableName(title: string): string {
  const name = title.replace(/\.pdf$/i, "").replace(/^\d{4}-\d{2}-\d{2}/, "").replace(/[-_\s]+/g, " ").trim();
  return name ? name.replace(/\bmri\b/gi, "MRI").replace(/^./, (first) => first.toUpperCase()) : title;
}

// "2026-04-02" → "Apr 2, 2026" in the browser's language. Read as a local date, so it never shifts a day.
export function shortDate(isoDate: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export const DOC_TYPE_LABELS: Record<DocType, string> = { report: "Report", letter: "Letter", lab_result: "Lab result" };

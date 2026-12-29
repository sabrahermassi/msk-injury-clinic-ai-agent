import { DOCUMENT_UPLOAD_TIMEOUT_MS, READ_TIMEOUT_MS } from "../config.js";
import { deleteInPython } from "../delete-route.js";
import { callPython } from "../python.js";
import { errorBody, failed, refuseTooLong } from "../python-errors.js";
import {
  Document,
  DocumentList,
  JobList,
  PythonRefusal,
  Queued,
  UploadResult,
  type DocumentFieldsRequest,
  type Job,
  type RefusalCode,
} from "./schemas.js";

// Python refused the upload with one of the known codes. The route passes it on; any other failure is a 502.
export class UploadRefused extends Error {
  constructor(
    readonly code: RefusalCode,
    readonly refusal: string,
  ) {
    super(`Python refused the upload: ${code}`);
  }
}

type DocumentFile = { bytes: Uint8Array } | { missing: "document" | "file" };

// Project 4.2: the calls to the Python service for documents. An interface, so tests can pass a fake.
export interface DocumentsClient {
  upload(name: string, bytes: Uint8Array): Promise<UploadResult | Queued>; // throws UploadRefused
  jobs(): Promise<Job[]>;
  list(): Promise<Document[]>;
  fixFields(id: number, fields: DocumentFieldsRequest): Promise<Document | null>; // null: not this user's document
  file(id: number): Promise<DocumentFile>;
  remove(id: number): Promise<boolean>; // false: not this user's document
}

// `base` is Python's path to one owner's documents: the logged-in user's, or a patient's (clinic/python-client.ts).
export const documentsClientAt = (base: string, uploadTimeoutMs = DOCUMENT_UPLOAD_TIMEOUT_MS): DocumentsClient => ({
  async upload(name, bytes) {
    const form = new FormData();
    form.append("file", new Blob([bytes as BlobPart], { type: "application/pdf" }), name);
    const response = await callPython(base, {
      method: "POST",
      body: form,
      signal: AbortSignal.timeout(uploadTimeoutMs), // the file to pass on and write
    });
    if (response.status === 202) return Queued.parse(await response.json());
    if (response.ok) return UploadResult.parse(await response.json());
    const refusal = PythonRefusal.safeParse(await errorBody(response.clone()));
    if (refusal.success) throw new UploadRefused(refusal.data.detail.code, refusal.data.detail.message);
    return failed(response, base);
  },
  async jobs() {
    const response = await callPython(`${base}/jobs`, { signal: AbortSignal.timeout(READ_TIMEOUT_MS) });
    if (!response.ok) return failed(response, `${base}/jobs`);
    return JobList.parse(await response.json()).jobs;
  },
  async list() {
    const response = await callPython(base, { signal: AbortSignal.timeout(READ_TIMEOUT_MS) });
    if (!response.ok) return failed(response, base);
    return DocumentList.parse(await response.json()).documents; // check Python's answer too
  },
  async fixFields(id, fields) {
    const response = await callPython(`${base}/${id}/fields`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(fields),
      signal: AbortSignal.timeout(READ_TIMEOUT_MS),
    });
    if (response.status === 404) return null;
    await refuseTooLong(response);
    if (!response.ok) return failed(response, `${base}/${id}/fields`);
    return Document.parse(await response.json());
  },
  async file(id) {
    const response = await callPython(`${base}/${id}/file`, { signal: AbortSignal.timeout(READ_TIMEOUT_MS) });
    if (response.status === 404) {
      const body = (await errorBody(response)) as { detail?: unknown } | null;
      return { missing: typeof body?.detail === "string" && body.detail.startsWith("The file is missing") ? "file" : "document" };
    }
    if (!response.ok) return failed(response, `${base}/${id}/file`);
    return { bytes: new Uint8Array(await response.arrayBuffer()) };
  },
  remove: (id) => deleteInPython(`${base}/${id}`),
});

export const documentsClient = documentsClientAt("/documents");

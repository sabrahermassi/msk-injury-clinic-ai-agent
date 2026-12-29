import { z } from "zod";

// Project 4.2, Medical PDFs: the document routes. The shapes are the same as Python's (see tests/python-contract.test.ts).
const noNul = (text: string) => !text.includes("\u0000");
const isoDate = z.iso.date(); // a real calendar date: 2024-02-30 is rejected
// Text fields have no length limit here: only Python knows the value already saved, and a saved value that is longer than the
// limit may stay while another field is edited. Python refuses a longer new value with the code `too_long` (see FieldTooLong).
const text = z.string().refine(noNul, "must not contain NUL").nullable();

// The 8 fields of a document. doc_type is one of three words or null.
const docType = z.enum(["report", "letter", "lab_result"]).nullable();

// What React sends to PUT /api/documents/:id/fields: all 8 fields, null = unknown.
export const DocumentFieldsRequest = z
  .object({
    doc_date: isoDate.nullable(),
    doctor: text,
    clinic: text,
    diagnosis: text,
    medications: text,
    follow_ups: text,
    body_part: text,
    doc_type: docType,
  })
  .strict(); // like Python's StrictRequest: unknown keys are rejected
export type DocumentFieldsRequest = z.infer<typeof DocumentFieldsRequest>;

// One document, as Python returns it from the upload, the list and the fix. There is no field for the patient's name.
export const Document = z.object({
  id: z.number().int().min(1),
  title: z.string(),
  page_count: z.number().int().min(0),
  doc_date: z.string().nullable(),
  doctor: z.string().nullable(),
  clinic: z.string().nullable(),
  diagnosis: z.string().nullable(),
  medications: z.string().nullable(),
  follow_ups: z.string().nullable(),
  body_part: z.string().nullable(),
  doc_type: docType,
});
export type Document = z.infer<typeof Document>;

export const UploadResult = z.object({
  document: Document,
  created: z.boolean(), // false: its document was already there (a new EMBED_MODEL still adds chunks)
  chunks: z.number().int().min(0),
  blank_pages: z.array(z.number().int().min(1)), // pages with no text: not searchable, and the page tells the user
});
export type UploadResult = z.infer<typeof UploadResult>;

export const DocumentList = z.object({ documents: z.array(Document) });

// The upload's 202: the file is saved, and the worker will read it.
export const Queued = z.object({ job_id: z.number().int().min(1) });
export type Queued = z.infer<typeof Queued>;

export const Job = z.object({
  id: z.number().int().min(1),
  title: z.string(),
  state: z.enum(["uploading", "waiting", "running", "done", "failed", "dead"]),
  code: z.string().nullable(), // why it was not saved
  message: z.string().max(500).nullable(), // the words for the code
  document_id: z.number().int().min(1).nullable(),
  chunks: z.number().int().min(0).nullable(),
  blank_pages: z.array(z.number().int().min(1)),
  tries: z.number().int().min(0),
  created_at: z.string(),
});
export type Job = z.infer<typeof Job>;

export const JobList = z.object({ jobs: z.array(Job) });

// The refusals of the upload: the status and the message are written once, in docs/redesign/pdf-ingestion-spec.md ("Refusals").
// Python's message is passed on; this table says which codes are known and which status each one has.
export const REFUSALS = {
  not_pdf: 415,
  too_large: 413,
  library_full: 409,
  too_many_pages: 422,
  no_text: 422,
  empty: 422,
  unreadable: 422,
  bad_upload: 400,
  fields_failed: 503,
  model_down: 503,
  save_failed: 500,
} as const;
export type RefusalCode = keyof typeof REFUSALS;

// Python's body for a refusal. A body that does not match, or a code that is not in the table, is not passed on.
export const PythonRefusal = z.object({
  detail: z.object({
    code: z.enum(Object.keys(REFUSALS) as [RefusalCode, ...RefusalCode[]]),
    message: z.string().min(1).max(500),
  }),
});

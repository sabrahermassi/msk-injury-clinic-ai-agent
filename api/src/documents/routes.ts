import { Router, type Request, type Response as ExpressResponse } from "express";
import { Readable } from "node:stream";
import { MAX_UPLOAD_BYTES } from "../config.js";
import { deleteRoute } from "../delete-route.js";
import { FieldTooLong, sendFailure } from "../python-errors.js";
import { UploadRefused, type DocumentsClient } from "./python-client.js";
import { DocumentFieldsRequest, REFUSALS, type RefusalCode } from "./schemas.js";

const FRAMING_BYTES = 100_000; // the multipart framing around the file, like Python's upload_limit
const PDF_START = new TextEncoder().encode("%PDF-");
const NOT_AVAILABLE = "The documents service is not available.";

// The refusals this API makes itself, before Python sees the file. The messages are the spec's "Refusals" (Python says the same).
const OWN_MESSAGES = {
  not_pdf: "This file is not a PDF. Upload a PDF.",
  empty: "This file is empty.",
} as const;

const tooLarge = (maxBytes: number) => `This PDF is larger than ${maxBytes / (1024 * 1024)} MB.`;

function refuse(res: ExpressResponse, code: RefusalCode, message: string): void {
  res.status(REFUSALS[code]).json({ detail: { code, message } }); // Python's body shape, so the page reads one
}

// A bad upload (no file, two files, not multipart): the same coded body as Python's, so the page reads one shape.
function badUpload(res: ExpressResponse): void {
  refuse(res, "bad_upload", "Upload exactly one PDF file.");
}

const startsLikePdf = (bytes: Uint8Array) => PDF_START.every((byte, index) => bytes[index] === byte);

// base (upload, list), base/jobs, base/:id (delete), and its /fields and /file. `python` gives the client for a request's owner.
export function addDocumentRoutes(
  router: Router,
  base: string,
  python: (req: Request) => DocumentsClient,
  maxBytes = MAX_UPLOAD_BYTES,
): void {
  const bodyCap = maxBytes + FRAMING_BYTES;
  router.post(base, async (req, res) => {
    const type = req.headers["content-type"] ?? "";
    if (!/^multipart\/form-data;\s*boundary=/i.test(type)) {
      badUpload(res);
      return;
    }
    const declared = Number(req.headers["content-length"]);
    if (Number.isFinite(declared) && declared > bodyCap) {
      refuse(res, "too_large", tooLarge(maxBytes)); // refused before a byte is read
      return;
    }

    // Count the bytes as they arrive, so a body sent in chunks with no Content-Length can't get past the limit either.
    let seen = 0;
    let overflow = false;
    const counted = (Readable.toWeb(req) as ReadableStream<Uint8Array>).pipeThrough(
      new TransformStream<Uint8Array, Uint8Array>({
        transform(chunk, controller) {
          seen += chunk.length;
          if (seen > bodyCap) {
            overflow = true;
            controller.error(new Error("body too large"));
          } else {
            controller.enqueue(chunk);
          }
        },
      }),
    );

    let form: FormData;
    try {
      form = await new Response(counted, { headers: { "content-type": type } }).formData();
    } catch {
      if (overflow) refuse(res, "too_large", tooLarge(maxBytes));
      else badUpload(res);
      return;
    }

    const entries = [...form.entries()];
    const [first] = entries;
    if (entries.length !== 1 || first[0] !== "file" || typeof first[1] === "string") {
      badUpload(res);
      return;
    }
    const file = first[1];
    if (file.size === 0) {
      refuse(res, "empty", OWN_MESSAGES.empty);
      return;
    }
    if (file.size > maxBytes) {
      refuse(res, "too_large", tooLarge(maxBytes));
      return;
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (!startsLikePdf(bytes)) {
      refuse(res, "not_pdf", OWN_MESSAGES.not_pdf); // by content, never by the name or the type the client sent
      return;
    }

    try {
      const taken = await python(req).upload(file.name, bytes);
      res.status("job_id" in taken ? 202 : 200).json(taken);
    } catch (error) {
      if (error instanceof UploadRefused) {
        refuse(res, error.code, error.refusal);
        return;
      }
      // Python may still finish and queue it, so say that: the same file again then answers with the same job.
      const tooSlow = "Uploading this PDF took too long. It may still be read: check the saved documents, then try again.";
      sendFailure(res, error, "The AI service is not available.", tooSlow);
    }
  });

  router.get(`${base}/jobs`, async (req, res) => {
    try {
      res.json({ jobs: await python(req).jobs() });
    } catch (error) {
      sendFailure(res, error, NOT_AVAILABLE);
    }
  });

  router.get(base, async (req, res) => {
    try {
      res.json({ documents: await python(req).list() });
    } catch (error) {
      sendFailure(res, error, NOT_AVAILABLE);
    }
  });

  router.put(`${base}/:id/fields`, async (req, res) => {
    const id = Number(req.params.id);
    const parsed = DocumentFieldsRequest.safeParse(req.body);
    if (!Number.isInteger(id) || id < 1 || !parsed.success) {
      res.status(400).json({ error: "Invalid document id or fields." });
      return;
    }
    try {
      const document = await python(req).fixFields(id, parsed.data);
      if (document === null) {
        res.status(404).json({ error: "Document not found." });
        return;
      }
      res.json(document);
    } catch (error) {
      if (error instanceof FieldTooLong) {
        res.status(400).json({ error: error.message });
        return;
      }
      sendFailure(res, error, NOT_AVAILABLE);
    }
  });

  router.delete(`${base}/:id`, (req, res) => deleteRoute("document", (id) => python(req).remove(id))(req, res));

  router.get(`${base}/:id/file`, async (req, res) => {
    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id < 1) {
      res.status(400).json({ error: "Invalid document id." });
      return;
    }
    try {
      const file = await python(req).file(id);
      if ("missing" in file) {
        res.status(404).json({
          error: file.missing === "file" ? "The file is missing. Upload it again." : "Document not found.",
        });
        return;
      }
      // Set here, never copied from Python: the file is only ever served as a PDF, with a name that is not the original.
      res
        .status(200)
        .set({
          "Content-Type": "application/pdf",
          "Content-Disposition": `inline; filename="document-${id}.pdf"`,
        })
        .send(Buffer.from(file.bytes));
    } catch (error) {
      sendFailure(res, error, NOT_AVAILABLE);
    }
  });

}

export function documentsRoutes(python: DocumentsClient): Router {
  const router = Router();
  addDocumentRoutes(router, "/api/documents", () => python);
  return router;
}

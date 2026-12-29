import { afterEach, describe, expect, it, vi } from "vitest";
import { createApp } from "../src/app.js";
import { clinicClient } from "../src/clinic/python-client.js";
import { CLINIC_MAX_UPLOAD_BYTES, MAX_UPLOAD_BYTES } from "../src/config.js";
import { fromPage } from "./from-page.js";

const app = createApp({ clinic: clinicClient });
const DOCUMENTS = "/api/clinic/patients/pat_1a/documents";
let asked: string[] = [];

function pythonAnswers(status: number, body: unknown) {
  asked = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    asked.push(`${init.method ?? "GET"} ${new URL(url).pathname}`);
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("The clinic routes", () => {
  it("lists the patients Python says this person may see", async () => {
    pythonAnswers(200, { patients: [{ id: "pat_1a", name: "Made Up", born: "1979-05-27" }] });
    const response = await fromPage(app).get("/api/clinic/patients");
    expect([response.status, response.body]).toEqual([200, { patients: [{ id: "pat_1a", name: "Made Up", born: "1979-05-27" }] }]);
    expect(asked).toEqual(["GET /clinic/patients"]);
  });

  it.each([
    ["get", DOCUMENTS, "GET /clinic/patients/pat_1a/documents", { documents: [] }],
    ["get", `${DOCUMENTS}/jobs`, "GET /clinic/patients/pat_1a/documents/jobs", { jobs: [] }],
  ] as const)("%s %s asks Python for that patient", async (method, path, call, body) => {
    pythonAnswers(200, body);
    expect((await fromPage(app)[method](path)).body).toEqual(body);
    expect(asked).toEqual([call]);
  });

  it("deletes one of the patient's PDFs", async () => {
    pythonAnswers(204, null);
    expect((await fromPage(app).delete(`${DOCUMENTS}/3`)).status).toBe(204);
    expect(asked).toEqual(["DELETE /clinic/patients/pat_1a/documents/3"]);
  });

  it.each([
    ["get", DOCUMENTS],
    ["get", `${DOCUMENTS}/jobs`],
    ["get", `${DOCUMENTS}/3/file`],
    ["delete", `${DOCUMENTS}/3`],
  ] as const)("%s %s is a 404 for a patient that is not this person's", async (method, path) => {
    pythonAnswers(404, { detail: { code: "no_patient", message: "Patient not found." } });
    const response = await fromPage(app)[method](path);
    expect([response.status, response.body]).toEqual([404, { error: "Patient not found.", code: "no_patient" }]);
  });

  it("sends a question about a patient to that patient's address and streams the events back", async () => {
    asked = [];
    vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
      asked.push(`${init.method} ${new URL(url).pathname}`);
      return new Response('data: {"type":"text","text":"made up"}\n\n', { status: 200 });
    });
    const response = await fromPage(app)
      .post("/api/clinic/patients/pat_1a/agent/stream")
      .send({ conversation_id: "00000000-0000-4000-8000-000000000000", question: "What did the MRI show?" });
    expect(response.text).toBe('data: {"type":"text","text":"made up"}\n\n');
    expect(asked).toEqual(["POST /clinic/patients/pat_1a/agent/stream"]);
  });

  const pdfOver = (bytes: number) => Buffer.concat([Buffer.from("%PDF-1.4\n"), Buffer.alloc(bytes)]);

  it("passes on a patient's PDF that is over the journal's 10 MB", async () => {
    pythonAnswers(202, { job_id: 4 });
    const response = await fromPage(app).post(DOCUMENTS).attach("file", pdfOver(MAX_UPLOAD_BYTES), "long.pdf");
    expect([response.status, response.body]).toEqual([202, { job_id: 4 }]);
    expect(asked).toEqual(["POST /clinic/patients/pat_1a/documents"]);
  });

  it("refuses a patient's PDF over 50 MB and names that limit", async () => {
    pythonAnswers(202, { job_id: 4 });
    const response = await fromPage(app).post(DOCUMENTS).attach("file", pdfOver(CLINIC_MAX_UPLOAD_BYTES), "huge.pdf");
    expect([response.status, response.body]).toEqual([
      413,
      { detail: { code: "too_large", message: "This PDF is larger than 50 MB." } },
    ]);
    expect(asked).toEqual([]);
  });

  it("never sends Python an id that is not a patient's", async () => {
    pythonAnswers(200, { documents: [] });
    const response = await fromPage(app).get("/api/clinic/patients/..%2F..%2Fauth/documents");
    expect(response.status).toBe(404);
    expect(asked).toEqual([]);
  });
});

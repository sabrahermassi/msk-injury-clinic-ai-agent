import { afterEach, describe, expect, it, vi } from "vitest";
import { createApp } from "../src/app.js";
import { clinicClient } from "../src/clinic/python-client.js";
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
    pythonAnswers(200, { patients: [{ id: "pat_1a", name: "Made Up" }] });
    const response = await fromPage(app).get("/api/clinic/patients");
    expect([response.status, response.body]).toEqual([200, { patients: [{ id: "pat_1a", name: "Made Up" }] }]);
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
    expect([response.status, response.body]).toEqual([404, { error: "Patient not found." }]);
  });

  it("never sends Python an id that is not a patient's", async () => {
    pythonAnswers(200, { documents: [] });
    const response = await fromPage(app).get("/api/clinic/patients/..%2F..%2Fauth/documents");
    expect(response.status).toBe(404);
    expect(asked).toEqual([]);
  });
});

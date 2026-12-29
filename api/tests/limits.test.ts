import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agentClient } from "../src/agent/python-client.js";
import { authClient } from "../src/auth/python-client.js";
import { askNotesClient } from "../src/ask-notes/python-client.js";
import { createApp } from "../src/app.js";
import { documentsClient } from "../src/documents/python-client.js";
import { journalClient } from "../src/journal/python-client.js";
import { fromPage } from "./from-page.js";

// A 429 from a fake Python reaches the page, and Python is told the browser's address.
const app = createApp({ auth: authClient, journal: journalClient, askNotes: askNotesClient, agent: agentClient, documents: documentsClient });
const MESSAGE = "Limit reached: 20 questions in 5 minutes. Try again in 3 minutes.";
const CHAT = "11111111-1111-4111-8111-111111111111";

let addresses: (string | null)[];

beforeEach(() => {
  addresses = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    addresses.push(new Headers(init.headers).get("X-Client-Address"));
    const body = JSON.stringify({ detail: { code: "rate_limited", message: MESSAGE } });
    return new Response(body, { status: 429, headers: { "Retry-After": "180" } });
  }));
});
afterEach(() => vi.unstubAllGlobals());

const ROUTES = [
  ["a question", () => fromPage(app).post("/api/agent/stream").send({ conversation_id: CHAT, question: "knee?" })],
  ["a saved note", () => fromPage(app).post("/api/notes").send({ text: "knee sore" })],
  ["a summary", () => fromPage(app).post("/api/journal/summary/highlights").send({ body_part: "knee" })],
  ["an upload", () => fromPage(app).post("/api/documents").attach("file", Buffer.from("%PDF-1.4"), "a.pdf")],
  ["a log in", () => fromPage(app).post("/api/auth/login").send({ email: "a@example.com", password: "x" })],
  ["an invite", () => fromPage(app).post("/api/auth/invite").send({ code: "c", email: "a@example.com", password: "x" })],
  ["a reset", () => fromPage(app).post("/api/auth/reset").send({ code: "c", password: "x" })],
  ["deleting the account", () => fromPage(app).post("/api/account/delete").send({ password: "x" })],
] as const;

describe("over a limit", () => {
  it.each(ROUTES)("%s answers 429 with Python's message and Retry-After", async (_name, send) => {
    const response = await send();
    expect(response.status).toBe(429);
    expect(response.body).toEqual({ error: MESSAGE, code: "rate_limited" });
    expect(response.headers["retry-after"]).toBe("180");
  });

  it("replaces an address the browser made up", async () => {
    await fromPage(app).post("/api/auth/login").set("X-Client-Address", "9.9.9.9").set("X-Forwarded-For", "8.8.8.8")
      .send({ email: "a@example.com", password: "x" });
    expect(addresses).toHaveLength(1);
    expect(addresses[0]).toMatch(/127\.0\.0\.1|::1/);
  });
});

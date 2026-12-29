import request from "supertest";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createApp } from "../src/app.js";
import { healthClient } from "../src/health/python-client.js";

const app = createApp({ health: healthClient });
const get = (path: string) => request(app).get(path).set("Host", "localhost");

const python = (status: number, body: string) =>
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(body, { status }));

afterEach(() => vi.restoreAllMocks());

describe("health", () => {
  it("answers without asking Python or needing a session", async () => {
    const fetched = vi.spyOn(globalThis, "fetch");
    const answer = await get("/api/health");
    expect([answer.status, answer.body]).toEqual([200, { status: "ok" }]);
    expect(fetched).not.toHaveBeenCalled();
  });

  it("is ready when Python says so", async () => {
    const fetched = python(200, '{"status":"ready"}');
    const answer = await get("/api/ready");
    expect([answer.status, answer.body]).toEqual([200, { status: "ready" }]);
    expect(String(fetched.mock.calls[0]?.[0])).toMatch(/\/ready$/);
  });

  it.each(["database", "migrations", "ollama", "models", "worker"])("never names the failing part: %s", async (part) => {
    python(503, JSON.stringify({ status: "not ready", failing: [part] }));
    const answer = await get("/api/ready");
    expect([answer.status, answer.body]).toEqual([503, { status: "not ready" }]);
  });

  it.each([
    [200, "not JSON"],
    [200, '{"status":"starting"}'],
    [500, '{"status":"ready"}'],
  ])("is not ready on an unexpected answer (%i %s)", async (status, body) => {
    python(status, body);
    expect((await get("/api/ready")).status).toBe(503);
  });

  it("is not ready, and logs it, when Python is down", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("fetch failed"));
    const warned = vi.spyOn(console, "warn").mockImplementation(() => {});
    const answer = await get("/api/ready");
    expect([answer.status, answer.body]).toEqual([503, { status: "not ready" }]);
    expect(warned).toHaveBeenCalledOnce();
  });

  it("keeps the Host check on", async () => {
    expect((await request(app).get("/api/ready").set("Host", "evil.example")).status).toBe(403);
  });
});

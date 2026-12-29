import { AsyncLocalStorage } from "node:async_hooks";
import type { RequestHandler, Response as ExpressResponse } from "express";
import { z } from "zod";

// Every call to the Python service goes through callPython, which adds the session of the browser that asked.
// Python decides whether the session is good and whose it is: this API never names a user.

const PYTHON_URL = process.env.PYTHON_URL ?? "http://localhost:8000";
export const SESSION_COOKIE = "session";
const SESSION_ID = /^[\w-]{1,200}$/;

const LimitBody = z.object({ detail: z.object({ code: z.literal("rate_limited"), message: z.string().max(500) }) });

const NoSessionBody = z.object({ detail: z.object({ code: z.literal("no_session"), message: z.string() }) });

// Python answered 401 no_session: this browser is not logged in. `message` is Python's text for the user.
class NoSession extends Error {}

const NoPatientBody = z.object({ detail: z.object({ code: z.literal("no_patient"), message: z.string() }) });

// Python answered 404 no_patient: unknown, or not assigned to this person.
class NoPatient extends Error {}

// Python answered 429: over a limit. `message` is Python's text for the user, `retryAfter` its Retry-After header.
class OverLimit extends Error {
  constructor(
    message: string,
    readonly retryAfter: string | null,
  ) {
    super(message);
  }
}

// Whose request this is: the cookie's session id and the browser's network address.
const caller = new AsyncLocalStorage<{ session: string | undefined; address: string | undefined }>();

function sessionIn(cookies: string | undefined): string | undefined {
  for (const pair of (cookies ?? "").split(";")) {
    const [name, value] = pair.trim().split("=", 2);
    if (name === SESSION_COOKIE && value !== undefined && SESSION_ID.test(value)) return value;
  }
  return undefined;
}

// Keeps the cookie's session id and the address for the calls this request makes. An X-Session-Id or
// X-Client-Address header from the browser is never read: the calls to Python set their own.
export const withSession: RequestHandler = (req, _res, next) =>
  caller.run({ session: sessionIn(req.headers.cookie), address: req.ip }, next);

export async function callPython(path: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers);
  const { session, address } = caller.getStore() ?? {};
  if (session !== undefined) headers.set("X-Session-Id", session);
  if (address !== undefined) headers.set("X-Client-Address", address);
  const response = await fetch(`${PYTHON_URL}${path}`, { ...init, headers });
  if (response.status === 401) {
    const body = NoSessionBody.safeParse(await response.clone().json().catch(() => null));
    if (body.success) throw new NoSession(body.data.detail.message);
  }
  if (response.status === 404) {
    const body = NoPatientBody.safeParse(await response.clone().json().catch(() => null));
    if (body.success) throw new NoPatient(body.data.detail.message);
  }
  if (response.status === 429) {
    const body = LimitBody.safeParse(await response.clone().json().catch(() => null));
    if (body.success) throw new OverLimit(body.data.detail.message, response.headers.get("Retry-After"));
  }
  return response;
}

// For a route's catch: answers 401 when not logged in, 404 for a patient that is not this person's and 429 over a limit,
// and says whether it did. Only the code no_session means "log in".
export function refusedByPython(res: ExpressResponse, error: unknown): boolean {
  if (error instanceof NoSession) {
    res.status(401).json({ error: error.message, code: "no_session" });
    return true;
  }
  if (error instanceof NoPatient) {
    res.status(404).json({ error: error.message, code: "no_patient" });
    return true;
  }
  if (error instanceof OverLimit) {
    if (error.retryAfter !== null) res.set("Retry-After", error.retryAfter);
    res.status(429).json({ error: error.message, code: "rate_limited" });
    return true;
  }
  return false;
}

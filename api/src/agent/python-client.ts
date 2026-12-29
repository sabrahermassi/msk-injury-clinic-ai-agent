import { z } from "zod";
import { READ_TIMEOUT_MS, SAVE_TIMEOUT_MS } from "../config.js";
import { deleteInPython } from "../delete-route.js";
import { callPython } from "../python.js";
import { failed } from "../python-errors.js";
import { readEvents } from "../ask-notes/python-client.js";
import { FactList, type AgentRequest, type ConfirmRequest } from "./schemas.js";

const RequestId = z.uuid();

// Project 4: the calls the API makes to the Python agent. An interface, so tests can pass a fake.
export interface AgentClient {
  // The trace events, as Python sends them (checked by the route). onRequestId gets Python's id for this question.
  stream(request: AgentRequest, signal: AbortSignal, onRequestId: (id: string) => void): AsyncIterable<unknown>;
  // Python's status and JSON body: the route checks both.
  confirm(request: ConfirmRequest): Promise<{ status: number; body: unknown }>;
  facts(): Promise<FactList>;
  forgetFact(id: number): Promise<boolean>; // false: not this user's fact
}

export async function* streamAt(path: string, ...[request, signal, onRequestId]: Parameters<AgentClient["stream"]>) {
  const response = await callPython(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal,
  });
  const id = RequestId.safeParse(response.headers.get("X-Request-ID"));
  if (id.success) onRequestId(id.data);
  if (!response.ok) return failed(response, path);
  if (response.body === null) throw new Error(`Python service answered nothing on ${path}`);
  yield* readEvents(response.body);
}

export const agentClient: AgentClient = {
  stream: (request, signal, onRequestId) => streamAt("/agent/stream", request, signal, onRequestId),
  async confirm(request) {
    const response = await callPython(`/agent/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
      signal: AbortSignal.timeout(SAVE_TIMEOUT_MS),
    });
    return { status: response.status, body: await response.json() };
  },
  async facts() {
    const response = await callPython(`/facts`, { signal: AbortSignal.timeout(READ_TIMEOUT_MS) });
    if (!response.ok) return failed(response, "/facts");
    return FactList.parse(await response.json());
  },
  forgetFact: (id) => deleteInPython(`/facts/${id}`),
};

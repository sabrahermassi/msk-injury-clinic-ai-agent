import { z } from "zod";
import { READY_TIMEOUT_MS } from "../config.js";
import { callPython } from "../python.js";

const Ready = z.object({ status: z.literal("ready") });

// An interface, so tests can pass a fake.
export interface HealthClient {
  ready(): Promise<boolean>;
}

export const healthClient: HealthClient = {
  // Python names the failing part in its body and its log. Only yes or no leaves this API.
  async ready() {
    const response = await callPython("/ready", { signal: AbortSignal.timeout(READY_TIMEOUT_MS) });
    const body: unknown = await response.json().catch(() => null);
    return response.ok && Ready.safeParse(body).success;
  },
};

import { Router } from "express";
import type { HealthClient } from "./python-client.js";

// No session: a server, a deploy and an uptime check ask these. The Host check still applies.
export function healthRoutes(python: HealthClient): Router {
  const router = Router();

  // This process only: it asks nothing else.
  router.get("/api/health", (_req, res) => {
    res.json({ status: "ok" });
  });

  router.get("/api/ready", async (_req, res) => {
    let ready = false;
    try {
      ready = await python.ready();
    } catch (error) {
      console.warn("Not ready: the AI service did not answer.", error instanceof Error ? error.name : typeof error);
    }
    res.status(ready ? 200 : 503).json({ status: ready ? "ready" : "not ready" });
  });

  return router;
}

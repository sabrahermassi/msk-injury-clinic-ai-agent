import { Router } from "express";
import { streamQuestion } from "../agent/routes.js";
import { CLINIC_MAX_UPLOAD_BYTES } from "../config.js";
import { addDocumentRoutes } from "../documents/routes.js";
import { sendFailure } from "../python-errors.js";
import type { ClinicClient } from "./python-client.js";
import { PatientId } from "./schemas.js";

// /api/clinic/patients, and under /api/clinic/patients/:patient/documents the same routes as /api/documents.
export function clinicRoutes(python: ClinicClient): Router {
  const router = Router();

  router.param("patient", (_req, res, next, patient) => {
    if (PatientId.safeParse(patient).success) next();
    else res.status(404).json({ error: "Patient not found." });
  });

  router.get("/api/clinic/patients", async (_req, res) => {
    try {
      res.json({ patients: await python.patients() });
    } catch (error) {
      sendFailure(res, error, "The clinic service is not available.");
    }
  });

  router.post(
    "/api/clinic/patients/:patient/agent/stream",
    streamQuestion((req, ...sent) => python.ask(String(req.params.patient), ...sent)),
  );

  addDocumentRoutes(
    router,
    "/api/clinic/patients/:patient/documents",
    (req) => python.documents(String(req.params.patient)),
    CLINIC_MAX_UPLOAD_BYTES,
  );
  return router;
}

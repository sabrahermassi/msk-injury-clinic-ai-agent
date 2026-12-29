import { CLINIC_UPLOAD_TIMEOUT_MS, READ_TIMEOUT_MS } from "../config.js";
import { documentsClientAt, type DocumentsClient } from "../documents/python-client.js";
import { callPython } from "../python.js";
import { failed } from "../python-errors.js";
import { PatientList, type Patient } from "./schemas.js";

// The calls to the Python service for the clinic. An interface, so tests can pass a fake.
export interface ClinicClient {
  patients(): Promise<Patient[]>;
  documents(patient: string): DocumentsClient; // one patient's PDFs; Python checks the person may see them
}

export const clinicClient: ClinicClient = {
  async patients() {
    const response = await callPython("/clinic/patients", { signal: AbortSignal.timeout(READ_TIMEOUT_MS) });
    if (!response.ok) return failed(response, "/clinic/patients");
    return PatientList.parse(await response.json()).patients;
  },
  documents: (patient) => documentsClientAt(`/clinic/patients/${patient}/documents`, CLINIC_UPLOAD_TIMEOUT_MS),
};

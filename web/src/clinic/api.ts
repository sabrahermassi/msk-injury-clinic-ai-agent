// The clinic's calls: the patients this person may see, and where one patient's PDFs are.

import { callApi } from "../call-api";
import { shortDate } from "../documents/api";
import { failure } from "../server-message";

export type Patient = { id: string; name: string; born: string | null };

// Two patients can share a name, so the date of birth is shown wherever the name is.
export const patientLabel = (patient: Patient) =>
  `${patient.name}, born ${patient.born ? shortDate(patient.born) : "(date not recorded)"}`;

export async function fetchPatients(): Promise<Patient[]> {
  const response = await callApi("/api/clinic/patients");
  if (!response.ok) throw await failure(response, "Could not load your patients");
  return (await response.json()).patients;
}

export const patientDocuments = (id: string) => `/api/clinic/patients/${encodeURIComponent(id)}/documents`;

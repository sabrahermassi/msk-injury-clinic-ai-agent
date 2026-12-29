import { useEffect, useState } from "react";
import { messageFor } from "../server-message";
import { fetchPatients, type Patient } from "./api";

// A clinician's patients, asked for again when `visit` goes up. null: not loaded yet.
export default function usePatients(clinician: boolean, visit: number) {
  const [patients, setPatients] = useState<Patient[] | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0); // "Try again" adds one

  useEffect(() => {
    if (!clinician) return;
    let current = true;
    fetchPatients().then(
      (found) => {
        if (!current) return;
        setPatients(found);
        setError("");
      },
      (failure: unknown) => current && setError(messageFor(failure, "Could not load your patients. Try again in a moment.")),
    );
    return () => {
      current = false;
    };
  }, [clinician, visit, attempt]);

  function retry() {
    setError("");
    setAttempt((n) => n + 1);
  }
  return { patients, error, retry };
}

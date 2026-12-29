import { useEffect, useState, type ComponentProps } from "react";
import { messageFor } from "../server-message";
import AgentPage from "./AgentPage";
import { fetchPatients, patientLabel, type Patient } from "../clinic/api";

// The Ask page, and for a clinician the list of whose documents it asks about.
export default function AskPage({ clinician, ...page }: { clinician: boolean } & Omit<ComponentProps<typeof AgentPage>, "patient" | "picker">) {
  const [patients, setPatients] = useState<Patient[]>([]);
  const [chosen, setChosen] = useState<Patient | null>(null); // null: your own journal
  const [changed, setChanged] = useState(false);
  const [error, setError] = useState("");
  // words handed over from Search are for your own journal
  const [seenAsk, setSeenAsk] = useState(page.askFor);
  if (page.askFor !== seenAsk) {
    setSeenAsk(page.askFor);
    setChanged(false);
    setChosen(null);
  }

  const { visible } = page;
  useEffect(() => {
    if (!clinician || !visible) return; // asked on each visit: an assignment may have changed
    let current = true;
    fetchPatients().then(
      (found) => {
        if (!current) return;
        setPatients(found);
        setChosen((now) => (now && found.some((patient) => patient.id === now.id) ? now : null));
        setError("");
      },
      (failure: unknown) => current && setError(messageFor(failure, "Could not load your patients. Open this page again.")),
    );
    return () => {
      current = false;
    };
  }, [clinician, visible]);

  const picker = clinician && (
    <div className="patient-pick">
      <label>
        Asking about
        <span className="drop">
          <select
            value={chosen?.id ?? ""}
            autoFocus={changed}
            onChange={(event) => {
              setChanged(true);
              setChosen(patients.find((patient) => patient.id === event.target.value) ?? null);
            }}
          >
            <option value="">My journal</option>
            {patients.map((patient) => (
              <option key={patient.id} value={patient.id}>
                {patientLabel(patient)}
              </option>
            ))}
          </select>
        </span>
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );

  // Your journal's chat stays while you ask about a patient. The key starts an empty chat for each patient,
  // and leaving one stops its running question.
  return (
    <>
      <div hidden={!!chosen}>
        <AgentPage {...page} visible={visible && !chosen} patient={null} picker={!chosen && picker} />
      </div>
      {chosen && <AgentPage key={chosen.id} {...page} askFor={null} patient={chosen} picker={picker} />}
    </>
  );
}

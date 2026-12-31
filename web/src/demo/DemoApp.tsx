import { useEffect, useState } from "react";
import MenuIcon from "../MenuIcon";
import AgentPage from "../agent/AgentPage";
import Brand from "../Brand";
import ClinicIcon from "../clinic/ClinicIcon";
import DocumentRow, { DocumentHeading } from "../clinic/DocumentRow";
import FilesSplit from "../clinic/FilesSplit";
import YearFilter from "../clinic/YearFilter";
import { yearOf } from "../clinic/yearOf";
import MenuToggle from "../clinic/MenuToggle";
import "../clinic/PatientsPage.css";
import "../documents/UploadPage.css";
import { patientLabel } from "../clinic/api";
import PatientBar from "../clinic/PatientBar";
import usePatientDocuments from "../clinic/usePatientDocuments";
import Failed from "../journal/Failed";
import { loadRecording, type DemoPatient } from "./recording";

// A made-up doctor: the demo has no log in.
const DOCTOR = { name: "Dr. Ellis Grey", role: "Sports doctor", initials: "EG" };

// What each made-up patient is there to show, by name and birth date.
const ABOUT: Record<string, string | undefined> = {
  "Sara Sample|1994-08-12": "Years of records, with back pain that comes back. It shows whether the agent keeps dates and unconfirmed findings right.",
  "David Berg|1983-04-18": "A shoulder injury with a second operation. It shows whether the agent finds causes and the latest result.",
  "Jonas Berg|1979-05-27": "Another patient in the clinic has the same name. It shows that their records never mix.",
  "Maya Thornfield|1994-04-09": "Ten years of records in 100 PDFs. It shows whether the agent finds one fact in a long history.",
};

const PAGES = [
  { id: "patients", label: "Patient files", icon: "files" },
  { id: "agent", label: "Ask AI agent", icon: "chat-text" },
] as const;

export default function DemoApp() {
  const [page, setPage] = useState<(typeof PAGES)[number]["id"]>("agent");
  const [patients, setPatients] = useState<DemoPatient[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [chosen, setChosen] = useState("");
  const [picked, setPicked] = useState({ patient: "", year: "" }); // one patient's year means nothing for the next
  const [menuHidden, setMenuHidden] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false); // phone only: the sidebar slides in

  useEffect(() => {
    const close = (event: KeyboardEvent) => event.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, []);

  useEffect(() => {
    loadRecording().then(setPatients, () => setFailed(true));
  }, [attempt]);

  const patient = patients?.find((found) => found.id === chosen) ?? patients?.[0] ?? null;
  const records = usePatientDocuments(patient?.id, 0);

  const year = picked.patient === patient?.id ? picked.year : "";

  if (failed)
    return (
      <main className="demo-failed">
        <Failed
          message="The demo could not be loaded. Try again in a moment."
          onRetry={() => {
            setFailed(false);
            setAttempt((n) => n + 1);
          }}
        />
      </main>
    );
  if (!patients || !patient) return <p className="loading">Loading the demo…</p>;

  return (
    <div className={menuHidden ? "app clinic icon-menu menu-hidden" : "app clinic icon-menu"}>
      <header className="topbar">
        <button type="button" className="menu-button" aria-label="Menu" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>
          <MenuIcon />
        </button>
        <span className="brand-name">MSK Query AI</span>
      </header>
      <aside className={menuOpen ? "sidebar open" : "sidebar"}>
        <Brand />
        <div className="staff" title={`${DOCTOR.name}, ${DOCTOR.role}`}>
          <span className="avatar">{DOCTOR.initials}</span>
          <span>
            <b>{DOCTOR.name}</b>
            <small>{DOCTOR.role}</small>
          </span>
        </div>
        <nav aria-label="Pages">
          {PAGES.map((item) => (
            <button
              key={item.id}
              type="button"
              className="nav-item"
              title={item.label}
              aria-current={page === item.id ? "page" : undefined}
              onClick={() => {
                setPage(item.id);
                setMenuOpen(false);
              }}
            >
              <ClinicIcon name={item.icon} />
              <span className="nav-label">{item.label}</span>
            </button>
          ))}
        </nav>
      </aside>
      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}
      <MenuToggle hidden={menuHidden} onToggle={() => setMenuHidden(!menuHidden)} />
      <div className="content">
        <PatientBar
          large={page === "patients"}
          patient={patient}
          documents={records.documents}
          failed={!!records.error}
          picker={
            <div className="patient-pick">
              <label>
                <span className="drop patient-name">
                  <span aria-hidden="true">{patient.name}</span>
                  <select aria-label="Patient" value={patient.id} onChange={(event) => setChosen(event.target.value)}>
                    {patients.map((found) => (
                      <option key={found.id} value={found.id}>
                        {patientLabel(found)}
                      </option>
                    ))}
                  </select>
                </span>
              </label>
            </div>
          }
        />
        <div className="page" hidden={page !== "agent"}>
          <AgentPage
            key={patient.id}
            visible={page === "agent"}
            askFor={null}
            onSearch={() => {}}
            patient={patient}
            records={records}
            onAddDocuments={() => {}}
            welcome={{ about: ABOUT[`${patient.name}|${patient.born}`], onFiles: () => setPage("patients") }}
          />
        </div>
        {page === "patients" && (
          <div className="page">
            <main className="files-page">
              <FilesSplit key={patient.id} patientId={patient.id} documents={records.documents}>
                <div className="files">
                  <div className="files-actions">
                    <button type="button" onClick={() => setPage("agent")}>
                      Ask the AI agent
                    </button>
                  </div>
                  <section className="files-card">
                    <h2>Documents</h2>
                    <YearFilter documents={records.documents ?? []} value={year} onChange={(year) => setPicked({ patient: patient.id, year })} />
                    <DocumentHeading />
                    <ul className="doc-list">
                      {records.documents?.map((document) => (
                        <DocumentRow key={document.id} document={document} base="" readOnly hidden={!!year && yearOf(document) !== year} onChanged={() => {}} onDeleted={() => {}} />
                      ))}
                    </ul>
                  </section>
                </div>
              </FilesSplit>
            </main>
          </div>
        )}
      </div>
    </div>
  );
}

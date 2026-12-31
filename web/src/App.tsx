import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import AskPage from "./agent/AskPage";
import { patientLabel } from "./clinic/api";
import PatientBar from "./clinic/PatientBar";
import PatientsPage from "./clinic/PatientsPage";
import usePatientDocuments from "./clinic/usePatientDocuments";
import usePatients from "./clinic/usePatients";
import Failed from "./journal/Failed";
import type { Note } from "./ask-notes/api";
import JournalPage from "./journal/JournalPage";
import NewEntryPage, { type EntryKind } from "./journal/NewEntryPage";
import { useUploads } from "./documents/useUploads";
import SummaryPage from "./journal/SummaryPage";
import TodayPage from "./journal/TodayPage";
import DeletePage from "./auth/DeletePage";
import SettingsPage from "./auth/SettingsPage";
import Brand from "./Brand";
import ClinicIcon from "./clinic/ClinicIcon";
import MenuToggle from "./clinic/MenuToggle";
import Icon from "./Icon";
import MenuIcon from "./MenuIcon";
import { initials } from "./initials";

type Page = "today" | "agent" | "new" | "journal" | "summary" | "patients" | "settings" | "delete";

type NavItem = { id: Page; label: string; tag?: string; icon: React.ReactNode };

const CLINIC_PAGES: NavItem[] = [{ id: "patients", label: "Patient files", icon: <ClinicIcon name="files" /> }];

const PAGES: NavItem[] = [
  { id: "today", label: "Your progress", icon: <GridIcon /> },
  { id: "journal", label: "Search", icon: <SearchIcon /> },
  { id: "agent", label: "Ask", tag: "AI agent", icon: <ChatIcon /> },
  { id: "summary", label: "Doctor summary", icon: <ClipboardIcon /> },
];

function App({
  email,
  isClinician,
  onLogOut,
  onDeleted,
}: {
  email: string | null;
  isClinician: boolean;
  onLogOut: () => void;
  onDeleted: () => void;
}) {
  const [page, setPage] = useState<Page>("today");
  const [menuOpen, setMenuOpen] = useState(false); // phone only: the sidebar slides in
  const [menuHidden, setMenuHidden] = useState(false); // a patient's screens: the menu put away
  const menuButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setMenuOpen(false);
      menuButton.current?.focus();
    };
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [menuOpen]);

  const [journalVisit, setJournalVisit] = useState(0); // goes up each time Search is opened: it reloads
  const [summaryVisit, setSummaryVisit] = useState(0); // and for the Doctor summary
  const [newVisit, setNewVisit] = useState(0); // and for New entry

  const [patientsVisit, setPatientsVisit] = useState(0); // and for Patient files

  // One patient for the whole app. "" is your own notes. The list is asked for again on each visit: an assignment may change.
  const [askVisit, setAskVisit] = useState(0);
  const { patients, error: patientsError, retry: retryPatients } = usePatients(isClinician, patientsVisit + askVisit);
  const [patientId, setPatientId] = useState("");
  const patient = patients?.find((found) => found.id === patientId) ?? null; // no longer assigned: no longer chosen
  const [picked, setPicked] = useState(false); // the picker moves on a pick: focus follows it, not on the first load

  const [filesVersion, setFilesVersion] = useState(0); // goes up when a patient's PDFs change: the bar and records reload
  const filesChanged = useCallback(() => setFilesVersion((n) => n + 1), []);
  const [waiting, setWaiting] = useState<Record<string, number>>({}); // chosen files not yet uploaded, by patient
  const filesWaiting = useCallback((id: string, count: number) => setWaiting((all) => ({ ...all, [id]: count })), []);
  const records = usePatientDocuments(patient?.id, askVisit + patientsVisit + filesVersion);

  // A patient picked shows the patient's pages, "My notes" shows yours. The other side's page is left.
  function pickPatient(id: string) {
    setPatientId(id);
    setPicked(true);
    if (id && page !== "patients" && page !== "settings" && page !== "delete") go("agent");
    if (!id && page === "patients") go("today");
  }
  if (page === "patients" && patients !== null && !patient) setPage("today"); // no longer assigned
  const items = patient
    ? [...CLINIC_PAGES, ...PAGES.filter((item) => item.id === "agent").map((item) => ({ ...item, label: "Ask", icon: <ClinicIcon name="chat-text" /> }))]
    : PAGES;

  // Notes deleted on New entry or in Search. Kept here because Search keeps its results while it is hidden.
  const [deletedNotes, setDeletedNotes] = useState<ReadonlySet<number>>(new Set());

  // For Search: a question the agent could not answer, or "" for View all. A new object each time searches again.
  const [searchFor, setSearchFor] = useState<{ text: string } | null>(null);

  const [askFor, setAskFor] = useState<{ text: string } | null>(null); // a search handed to the agent

  const [edits, setEdits] = useState(0); // goes up with each corrected note: lists and counts reload
  const [corrected, setCorrected] = useState<Note | null>(null); // the last corrected note, for the rows Search keeps
  const noteEdited = (note: Note) => {
    setCorrected(note);
    setEdits((n) => n + 1);
  };

  const uploads = useUploads(newVisit > 0);
  const [entryKind, setEntryKind] = useState<EntryKind>("note");

  function newEntry(kind: EntryKind) {
    setEntryKind(kind);
    go("new");
  }

  function noteDeleted(noteId: number) {
    setDeletedNotes((all) => new Set(all).add(noteId));
  }

  // All pages share the window's scroll, so a page opened as far down as the one before it.
  useLayoutEffect(() => {
    window.scrollTo(0, 0);
  }, [page]);

  function go(to: Page) {
    if (to === "journal" && page !== "journal") setJournalVisit((n) => n + 1);
    if (to === "summary" && page !== "summary") setSummaryVisit((n) => n + 1);
    if (to === "new" && page !== "new") setNewVisit((n) => n + 1);
    if (to === "patients" && page !== "patients") setPatientsVisit((n) => n + 1);
    if (to === "agent" && page !== "agent") setAskVisit((n) => n + 1);
    setPage(to);
    setMenuOpen(false);
  }

  // In the sidebar for your own notes, in the bar on top for a patient. Focus follows it to the bar.
  const picker = (
    <div className="patient-pick">
      <label>
        {!patient && "Patient"}
        {/* For a patient: just the name and an arrow, with the list lying over them, unseen. */}
        <span className={patient ? "drop patient-name" : "drop"}>
          {patient && <span aria-hidden="true">{patient.name}</span>}
          <select autoFocus={picked} aria-label="Patient" value={patient?.id ?? ""} onChange={(event) => pickPatient(event.target.value)}>
            <option value="">My notes</option>
            {patients?.map((found) => (
              <option key={found.id} value={found.id}>
                {patientLabel(found)}
              </option>
            ))}
          </select>
        </span>
      </label>
      {patientsError && <Failed message={patientsError} onRetry={retryPatients} />}
      {patients?.length === 0 && <p>No patients are assigned to you yet. Ask your clinic's admin to assign one.</p>}
    </div>
  );

  return (
    <div className={patient ? (menuHidden ? "app clinic icon-menu menu-hidden" : "app clinic icon-menu") : "app"}>
      <header className="topbar">
        <button
          ref={menuButton}
          type="button"
          className="menu-button"
          aria-label="Menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          <MenuIcon />
        </button>
        <span className="brand-name">MSK Query AI</span>
      </header>

      <aside className={menuOpen ? "sidebar open" : "sidebar"}>
        <Brand />

        {patient && (
          <div className="staff">
            <span className="avatar" aria-hidden="true">
              {initials(email ?? "")}
            </span>
            <span>
              <b title={email ?? undefined}>{email}</b>
              <small>Clinician</small>
            </span>
          </div>
        )}

        {isClinician && !patient && picker}

        {!patient && (
          <button
            type="button"
            className="new-entry"
            aria-current={page === "new" ? "page" : undefined}
            onClick={() => newEntry(uploads.busy ? "pdf" : "note")}
          >
            <PlusIcon /> New entry
          </button>
        )}

        <nav aria-label="Pages">
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              className="nav-item"
              title={patient ? item.label : undefined}
              aria-current={page === item.id ? "page" : undefined}
              onClick={() => go(item.id)}
            >
              {item.icon}
              {item.id === "patients" && !!patient && !!waiting[patient.id] && (
                <span className="nav-count">
                  {waiting[patient.id]}
                  <span className="visually-hidden"> files waiting to be uploaded</span>
                </span>
              )}
              <span className="nav-label">
                {item.label}
                {item.tag && <span className="badge">{item.tag}</span>}
              </span>
            </button>
          ))}
        </nav>

        <div className="sidebar-foot">
          <button
            type="button"
            className="nav-item"
            title={patient ? "Settings" : undefined}
            aria-current={page === "settings" || page === "delete" ? "page" : undefined}
            onClick={() => go("settings")}
          >
            {patient ? <ClinicIcon name="gear" /> : <GearIcon />}
            <span className="nav-label">Settings</span>
          </button>
          <p>{patient ? "Only assigned staff see a patient's files." : "Your notes are shown only to you."}</p>
        </div>
      </aside>
      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} />}
      {patient && <MenuToggle hidden={menuHidden} onToggle={() => setMenuHidden(!menuHidden)} />}

      {/* The Agent, Search, New entry and Settings stay mounted, only hidden: switching tabs keeps the conversation,
          the search results, a draft note, half-typed PDF corrections and a failed log out's message. */}
      <div className="content">
        {patient && <PatientBar patient={patient} documents={records.documents} failed={!!records.error} picker={picker} large={page === "patients"} />}
        {page === "today" && (
          <div className="page">
            <TodayPage
              edits={edits}
              onNewEntry={() => newEntry("note")}
              onViewAll={() => {
                setSearchFor({ text: "" });
                go("journal");
              }}
            />
          </div>
        )}
        <div className="page" hidden={page !== "agent"}>
          <AskPage
            patient={patient}
            records={records}
            onAddDocuments={() => go("patients")}
            visible={page === "agent"}
            askFor={askFor}
            onSearch={(text) => {
              setSearchFor({ text });
              go("journal");
            }}
          />
        </div>
        {newVisit > 0 && (
          <div className="page" hidden={page !== "new"}>
            <NewEntryPage visit={newVisit} kind={entryKind} onKind={setEntryKind} uploads={uploads} deleted={deletedNotes} onDeleted={noteDeleted} edits={edits} onEdited={noteEdited} />
          </div>
        )}
        {patientsVisit > 0 && (
          <div className="page" hidden={page !== "patients"}>
            <PatientsPage onAsk={() => go("agent")} visit={patientsVisit} patients={patients} patient={patient} onFiles={filesChanged} onWaiting={filesWaiting} />
          </div>
        )}
        <div className="page" hidden={page !== "journal"}>
          <JournalPage visit={journalVisit} searchFor={searchFor} deleted={deletedNotes} onDeleted={noteDeleted} edits={edits} corrected={corrected} onEdited={noteEdited} onAsk={(text) => {
            setAskFor({ text });
            go("agent");
          }} />
        </div>
        <div className="page" hidden={page !== "summary"}>
          <SummaryPage visit={summaryVisit} edits={edits} />
        </div>
        <div className="page" hidden={page !== "settings"}>
          <SettingsPage email={email} onLogOut={onLogOut} onDelete={() => go("delete")} />
        </div>
        {page === "delete" && (
          <div className="page">
            <DeletePage onDeleted={onDeleted} onCancel={() => go("settings")} />
          </div>
        )}
      </div>
    </div>
  );
}

function PlusIcon() {
  return <Icon><path d="M12 5v14M5 12h14" /></Icon>;
}

function GridIcon() {
  return <Icon><path d="M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z" /></Icon>;
}

function ChatIcon() {
  return <Icon><path d="M21 12a8 8 0 0 1-11.6 7.1L3 21l1.9-6.4A8 8 0 1 1 21 12Z" /></Icon>;
}

function SearchIcon() {
  return <Icon><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></Icon>;
}

function ClipboardIcon() {
  return <Icon><rect x="6" y="4" width="12" height="17" rx="2" /><path d="M9 4V3h6v1M9 11h6M9 15h6" /></Icon>;
}

function GearIcon() {
  return <Icon><circle cx="12" cy="12" r="3" /><path d="M10.3 3h3.4l.5 2.6 1.6.9 2.5-.9 1.7 3-2 1.7v1.8l2 1.7-1.7 3-2.5-.9-1.6.9-.5 2.6h-3.4l-.5-2.6-1.6-.9-2.5.9-1.7-3 2-1.7v-1.8L4 8.6l1.7-3 2.5.9 1.6-.9z" /></Icon>;
}

export default App;

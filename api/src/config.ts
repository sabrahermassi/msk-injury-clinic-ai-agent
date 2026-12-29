// Only this computer by default: there is no HTTPS, so API_HOST=0.0.0.0 would send the session and the notes in the clear.
// A blank API_HOST counts as not set: Node treats listen(port, "") as "all interfaces".
export const HOST = process.env.API_HOST?.trim() || "127.0.0.1";
export const PORT = Number(process.env.PORT ?? 3000);

// A comma-separated setting. Empty, blank or only commas means the default, never "allow everything".
function fromSetting(value: string | undefined, fallback: string[]): string[] {
  const values = (value ?? "").split(",").map((item) => item.trim().toLowerCase()).filter(Boolean);
  return values.length > 0 ? values : fallback;
}

// Who may call this API (allowed-callers.ts). The Python service reads the same two settings, with the same defaults.
export const ALLOWED_HOSTS = fromSetting(process.env.ALLOWED_HOSTS, ["localhost", "127.0.0.1"]);
export const ALLOWED_ORIGINS = fromSetting(process.env.ALLOWED_ORIGINS, ["http://localhost:5173", "http://127.0.0.1:5173"]);

// The upload saves the file and a job; no model runs. Like a plain read.
export const DOCUMENT_UPLOAD_TIMEOUT_MS = 30_000;
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024; // the same 10 MB as Python's check
// A patient's PDFs (Python's clinic limits). A saved file sent again is read again before the answer, for up to 180 s.
export const CLINIC_MAX_UPLOAD_BYTES = 50 * 1024 * 1024;
export const CLINIC_UPLOAD_TIMEOUT_MS = 240_000;

// Each batch of summary quotes is one model call, and a second if no quote passed the check.
// A call reads 3 notes and takes a few seconds. 90 s leaves room for one slow call (up to 60 s).
export const HIGHLIGHTS_TIMEOUT_MS = 90_000;

// The ready check: Python gives up connecting to the database and to Ollama after 3 s each.
export const READY_TIMEOUT_MS = 15_000;

// How long the other calls to Python may take. Without a limit, a stuck Python service leaves the page waiting for minutes.
// Plain reads and field fixes: only the database works, and it answers in well under a second.
export const READ_TIMEOUT_MS = 30_000;
// The Search page embeds the text first: one model call may wait 60 s and is tried twice, then the search runs.
export const JOURNAL_SEARCH_TIMEOUT_MS = 130_000;
// Saving a note, and Confirm: two model calls (read the fields, then embed). This leaves room for one of them to be slow twice.
// Python may still finish after it, so the message says so.
export const SAVE_TIMEOUT_MS = 180_000;

// How many proxies are in front of this API. With none, the browser's address is the connection's own, and a
// forwarded-for header is not believed: anyone can send one.
export const TRUSTED_PROXIES = Math.max(0, Math.trunc(Number(process.env.TRUSTED_PROXIES?.trim() || 0)) || 0);

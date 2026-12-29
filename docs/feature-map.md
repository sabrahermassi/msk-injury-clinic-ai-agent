# Feature map

What the app does, in the user's words, and where each part lives. Every web route goes to the TS API (`api/src/`), which calls Python (`app/`); the [API reference](redesign/api-reference.md) has the details.

| Name | What you can do | Where on the page | Web code | Main route |
| --- | --- | --- | --- | --- |
| **Log in** | Log in with your email and password. An invite link opens Create your account, and a reset link opens Choose a new password. On a wide screen, what the app does is shown beside each form. | The first page when you are not logged in | `web/src/auth/` | `POST /api/auth/login`, `/api/auth/invite`, `/api/auth/reset` |
| **Settings** | See your email, log out here or on every device, or go to Delete my account. | The bottom of the sidebar | `web/src/auth/SettingsPage.tsx` | `POST /api/auth/logout`, `/api/auth/logout-all` |
| **Delete my account** | Delete your account and everything you saved, after your password. | A button in Settings | `web/src/auth/DeletePage.tsx` | `POST /api/account/delete` |
| **Your progress** | See your pain chart and your five latest notes; a note opens to its full text, and View all opens Search. Each page but Ask has small cards on its right; on a narrow window they sit below. | "Your progress" (the first page after log in) | `web/src/journal/TodayPage.tsx` | `GET /api/journal/timeline`, `GET /api/journal/summary`, `POST /api/journal` |
| **Ask** | Ask a question about your notes and PDFs and get an answer. Beside it: the note or PDF quote it came from, and the history of every step the agent took this visit, with its database queries. Ask it to save a note or remember a fact: nothing is saved until you confirm. See and delete what it remembers, at the bottom of the page. If a question fails, the message shows a request id you can report. Stop ends the agent's work. If the connection is lost, the words written so far stay, marked as not checked. A clinician can pick a patient under "Patient" in the menu and ask about that patient's PDFs instead. | "Ask your journal" | `web/src/agent/` | `POST /api/agent/stream`, `POST /api/clinic/patients/:patient/agent/stream` |
| **New entry** | Write a note, then correct the fields that were read from it (injury, body part, cause, pain level, date). The latest notes are below, and you can edit their fields or delete one. | "+ New entry" | `web/src/journal/NewEntryPage.tsx`, `AddNote.tsx` | `POST /api/notes` |
| **Search your journal** | See your latest entries, or find notes by text, body part, lowest pain level and dates. Without text or a lowest pain level, documents show too. Edit a note's fields or delete it from the list. | "Search your journal" in the sidebar | `web/src/journal/JournalPage.tsx`, `NoteList.tsx` | `POST /api/journal` |
| **Timeline** | See your pain level over time for one body part, as a chart or a table. | "Your progress", under "How you've been feeling" | `web/src/journal/Timeline.tsx` | `GET /api/journal/timeline` |
| **PDFs** | Upload medical PDFs and see each one wait, be read, and be saved or not saved; correct the fields that were read, and open or delete a saved PDF. | "New entry", under "Upload a PDF" | `web/src/documents/` | `POST /api/documents` |
| **Doctor summary** | Choose pain areas and get one sheet by topic, with the source of every line; remove a wrong line, and print it. | "Doctor summary" | `web/src/journal/SummaryPage.tsx` | `GET /api/journal/summary`, `POST /api/journal/summary/highlights` |
| **Patient files** | Clinicians only: pick an assigned patient under "Patient" in the menu, upload their PDFs (up to 50 MB and 500 pages each), and correct, open or delete the saved ones. | "Patient files" in the sidebar | `web/src/clinic/` | `GET /api/clinic/patients`, `/api/clinic/patients/{patient}/documents` |

- **The agent** is what answers on the Ask page. It is never called an assistant.
- **Limits:** asking, saving, uploading, summaries and logging in can each be refused for a while, and the page says when to try again (numbers in the root `README.md`).
- **The Search page** was called Journal. Search there uses no language model; a question goes to Ask.

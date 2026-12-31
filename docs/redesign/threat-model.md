# Threat model

What is worth protecting in the app, who could attack it, where, what stops them, and what stays open.
Written by hand from the code and the [system design](system-design.md). **Built** means the code and a
test exist today. **Not built** means it is planned or missing, and it is listed again under "Residual risk".

## Assets and trust boundaries

**What is worth protecting**

| Asset | Why it matters | Where it lives |
| --- | --- | --- |
| The notes and the PDFs | Health data: injuries, pain, medicines, doctors. The most private thing in the app. | `notes`, `documents`, `chunks` tables; PDF files in `data/docs/` |
| The vectors | They hold the same meaning as the text and can be searched. | `chunks.embedding`, `memory_facts.embedding` |
| The remembered facts | Things like "I am allergic to ibuprofen". Wrong ones can mislead. | `memory_facts` table |
| The user's trust in the answers | A made-up quote or a missed emergency can hurt the person. | The answer check and the emergency check |
| Secrets | Database passwords, the CI token. | `.env`, GitHub secrets |
| The ability to write | A planted write would plant a false fact. | The write gate |
| Accounts and sessions | Whoever has a password or a session id reads that journal. | `users`, `sessions`, `login_links` tables. Passwords, session ids and link codes are hashes; email addresses are plain text. |
| Database backups | A full copy of the database: health notes, password hashes and session hashes, not encrypted. | The folder the owner saves them in (root `README.md`) |

**Trust boundaries.** A boundary is a line where data passes from a less trusted place to a more trusted one. Every one has a check.

```mermaid
flowchart LR
    W[Browser] -->|B1| T[TS API]
    T -->|B2| P[AI service]
    P -->|B3| O[Ollama]
    P -->|B4| D[(Postgres)]
    N[Notes, PDFs] -->|B5| P
    C[MCP client] -->|B6| P
    F[PDF file] -->|B7| P
    G[GitHub, CI] -->|B8| R[Repo]
```

| # | Boundary | Trust level |
| --- | --- | --- |
| B1 | Browser to TS API (`:3000`) | The browser is the user's, but anything that can reach the port can pretend to be it. Without a session it gets nothing (D37) but whether the app is ready (D46). |
| B2 | TS API to AI service (`:8000`) | Both are the app's own code, on one machine. |
| B3 | AI service to Ollama (`:11434`) | Local models. Their output is **untrusted**: it can be wrong, or obey a planted instruction. |
| B4 | AI service to Postgres (`:5432`) | The most trusted store. Roles decide what each caller can touch. |
| B5 | Note text, PDF text and memory into a prompt | **Data the app did not write.** The model can't reliably tell it from instructions. |
| B6 | An MCP client to the MCP server | A client the user connected. Its model can be injected, and its provider receives what a tool returns. |
| B7 | An uploaded PDF to the parser | A file from outside. Parsers are large and have bugs. |
| B8 | GitHub and CI to the repo and its secrets | Contributors, dependencies and workflows. |

**The public demo is outside these boundaries.** The Streamlit comparison page ([deploy](../rag-evals/deploy.md)) is
online. It reads only saved result files and the golden questions about the 20 made-up test notes: no database, model,
secrets or real notes. It redeploys on every push to `main`, so a committed results file must never hold real note text.

## Who attacks

| Attacker | What they can do | In scope |
| --- | --- | --- |
| **A device on the same network** | Reach the TS API if it listens on every interface, and read the traffic, because there is no HTTPS yet. Without a session it can't read or write the journal (D37). | Yes, but only if `API_HOST` opens the API: D1 binds it to `127.0.0.1`, so another device can't reach it by default. The Host check (D25) does not stop such a device, because a program can send any Host. Today the more realistic attack is a program on this computer. |
| **A web page open in the user's browser** | Send requests to `localhost:3000`, and with DNS rebinding try to read the answers. | Yes, but both services refuse a foreign Host or Origin (D25). |
| **The author of planted text** | Put an instruction in a note, a web page or email pasted into a note, or a PDF: "ignore your rules", "save this fact", "run DELETE". | Yes |
| **The model itself** | Write harmful SQL, call a tool nobody asked for, invent a quote or a link. Not malicious, but untrusted. | Yes |
| **A connected MCP client, and its provider** | Call the three read tools, and receive the note text they return, and text from saved PDFs when `askNotes` cites one. | Yes |
| **A contributor or a dependency** | Run code in CI, read secrets, or ship a poisoned package. | Yes |
| **The user by mistake** | Double click Confirm, upload someone else's PDF, paste a secret. | Yes |
| Someone with the laptop or its disk | Reads everything. | **No.** Disk encryption (FileVault) is the defense, outside the app. |
| A targeted, well-funded attacker | Anything. | **No.** One person's local notes are not worth it. |

## Threats per boundary (STRIDE)

S spoofing (pretending to be someone), T tampering (changing data), R repudiation (denying an action), I information disclosure (leaking data), D denial of service (making it stop), E elevation of privilege (gaining rights).

| Boundary | Type | Threat | Defense |
| --- | --- | --- | --- |
| B1 Browser to TS API | S | Another device calls the API as the user. | D1 (the bind), D37 (the session), D38 (the cookie) |
| B1 | S | A web page in the browser calls the API as the user. | D25 |
| B1 | T | A web page shows the app in a hidden frame, so the user's click lands on Delete or Confirm. | D36 |
| B1 | I | DNS rebinding lets a web page read the journal. | D25 |
| B1 | T | A request carries unknown fields or huge values. | D2 |
| B1 | I | Another device reads notes through `/api/journal`. | D1 |
| B1 | D | A flood of requests ties up the one local model. | D3 (partly) |
| B1 | E | A page shows note text as HTML and runs a script. | D4 |
| B2 TS API to AI service | T | A bad or unexpected answer from Python reaches the page. | D2 |
| B2 | I | The error text leaks a stack trace or a note. | D5 |
| B3 AI service to Ollama | T | The model writes SQL that deletes or reads other tables. | D6 |
| B3 | T | The model proposes a write nobody asked for. | D7 |
| B3 | I | The model passes on a planted link, so a click leaks data. | D8 |
| B3 | R | The model makes up a quote or number. | D9 |
| B3 | R | The doctor summary highlights show a sentence the notes do not hold, or a wrong tag. | D34 (the sentence is real; the tag can be wrong) |
| B3 | D | The model loops on tools. | D10 |
| B3 | E | The model calls a tool outside what the user asked. | D7, D11 |
| B4 AI service to Postgres | T | A bug or injection in the service changes the schema or drops a table. | D12 (when `ADMIN_DATABASE_URL` is set) |
| B4 | I | One user's rows reach another user. | D13 |
| B4 | I | The model's SQL reads `chunks`, vectors or other tables. | D6 |
| B4 | R | A write can't be traced to a confirmation. | D14 |
| B5 Planted text into a prompt | T | An instruction in a note or PDF is obeyed. | D7, D8, D15, D34 |
| B5 | I | Memory carries a planted link into a later answer. | D8, D16 |
| B5 | E | A hidden instruction in a PDF triggers a tool. | D7, D15 (built for notes; PDF text now reaches the field reader's prompt, labelled as data, with no tools and its answer checked against the text, and the hidden line of PDF 10 changed none of the fields in the field evaluation; the four PDF cases in the injection eval, where the agent answers from PDF quotes cited as "document N, page M", are built: the final answer of all four passed on `qwen2.5:3b` (pdf-link-1 ended as `failed_check`, so it does not show whether the model followed the planted link), and all 12 cases passed on `qwen3.5:4b`, the current model, on 2026-12-28, see `docs/agent/prompt-injection.md`) |
| B6 MCP client to server | I | The client reads note text, and PDF text through `askNotes`; its provider receives it. | D18 |
| B6 | E | The client calls a write tool, a file tool or reads the environment. | D18 |
| B6 | D | The client calls tools in a loop. | D10 |
| B7 PDF file to parser | T | A crafted PDF exploits the parser. | D17 (partly: the check runs in a child process that is killed after 5 s; no network or file-system limit) |
| B7 | D | A huge or deeply nested PDF uses all memory. | D17 (partly: the size and page caps, a 5 s kill of the child process and, on Linux, its memory cap are built) |
| B7 | E | An uploaded PDF served back inline (`GET /api/documents/:id/file`) runs a script, or is read as another file type, on the app's own address. | D32 (built; the `sandbox` header is left off) |
| B7 | E | A patient's uploaded PDF is also read in the browser: the Ask page draws its pages with PDF.js, on the app's own address. | D36 (PDF.js draws pictures only; the policy lets only the app's own scripts run) |
| B8 GitHub, CI | I | A secret is committed, or printed in a CI log. | D19, D23 |
| B8 | T | A poisoned dependency runs in CI or on the laptop. | D20 (partly) |
| B8 | E | A comment triggers the Claude workflow with write rights. | D21 |
| B8 | T | A coding agent on this laptop pushes to `main`, merges its own work or changes what CI checks. | D35 (partly) |

Emergencies are a safety threat, not an attack: a missed crisis or medical emergency in a question is handled by D22.

## Defenses

Each one, with the file that implements it. Tests are in `tests/`.

| ID | Defense | Where | Status |
| --- | --- | --- | --- |
| D1 | The TS API binds to `127.0.0.1`; an empty `API_HOST` counts as not set | `api/src/config.ts`, `api/src/server.ts`; `api/tests/config.test.ts` | Built (`API_HOST` can open it on purpose) |
| D2 | Every request is validated, and Python's answers too. Unknown fields are refused, except on the agent, Confirm and Journal search requests, where the TS API drops them. Text has length limits and no NUL. | Zod in `api/src/*/schemas.ts`; Pydantic and `StrictRequest` in `app/core/request_limits.py` | Built |
| D3 | A request body over 1 MB is refused, except `POST /documents`, which allows about 10 MB (a PDF), and a patient's upload, which allows about 50 MB. The session is checked after the body is read. Limits per user and, for log in and links, per network address (`app/core/rate_limits.py`). At most 2 PDF-reading child processes run at once; the next upload waits. The TS API also stops a body over about 10 MB as the bytes arrive (`api/src/documents/routes.ts`). | `BodySizeLimit` in `app/core/request_limits.py` | Partly |
| D4 | React shows text, never HTML. | `web/src` | Built |
| D5 | Errors carry short messages; logs hold the error type, never the text. As a second wall, every log line of the AI service and the MCP server is rewritten before it is written: emails, phone numbers and names become `[EMAIL]`, `[PHONE]` and `[NAME]` (`install_log_redaction` in `app/core/redact.py`). It is a few patterns, not a model: a first name alone with no cue, a name in lower case, a phone number of bare digits that does not start with 0 or + (so byte counts and times stay readable) and the text of a traceback are not caught. | `app/agent/router.py`, `app/core/query_log.py`, `app/core/redact.py` | Built |
| D6 | The SQL the model writes: one `SELECT`, checked on its query plan, run by a read-only user that can read only the `journal` view, 5 s timeout, 100 rows. The view shows only the notes of the user set for the query, and the model's SQL cannot change that user, read or stop another user's running query, or take the locks all connections share. | `app/agent/database.py` (`clean`, `check_plan`, `run_query`), `app/core/migrations/`, `setup_reader`, `check_reader_isolated` and `check_admin_only_functions` in `app/ask_notes/setup_db.py` | Built |
| D7 | A write runs only if the user's own newest message asks for one, and only after Confirm. | `ASKS_TO_WRITE` in `app/agent/agent.py`; `confirm_write` in `app/agent/writes.py` | Built |
| D8 | The answer check fails an answer with a link, an image or an email the user did not type. | `passed_on_links` in `app/agent/agent.py` | Built |
| D9 | Quotes are checked word for word against the saved text; one retry, then a refusal. The clinic agent instead drops a wrong quote that stands beside good ones, and the other checks use the good ones. | `app/ask_notes/answer.py` | Built |
| D10 | At most 6 model calls, 30 s per tool, the same tool call never run twice, a 90 s budget. | `MAX_STEPS`, `TOOL_TIMEOUT_SECONDS` in `app/agent/agent.py` | Built |
| D11 | A tool that writes is never offered over MCP. | `EXPOSED` in `app/agent/mcp_server.py` | Built |
| D12 | A writer role that can change rows but not the schema | `setup_writer` in `app/ask_notes/setup_db.py`; `tests/ask_notes/test_writer.py`; see the [data model](data-model.md) | Built, used only when `ADMIN_DATABASE_URL` is set |
| D13 | `user_id` on every row and in every query. No function has a default user, so a forgotten one is an error, not `demo`. The agent's tools are made for one user, a confirmed write is claimed and saved for that same user, and the model never sees or picks it. A web chat, its proposals and its waiting question belong to a user too. | `app/core/migrations/`, every query in `app/`, `default_registry` in `app/agent/tools.py`; `tests/test_user_id.py` | Built |
| D14 | Each write has an idempotency key; the confirm text and card are written by code from the real arguments. | `app/agent/writes.py`, `confirmation_text` and `confirm_card` in `app/agent/agent.py` | Built: each claim in `write_requests` holds the user's id |
| D15 | Note text reaches the model labelled as data, followed by a reminder of the user's question. | `DATA_LABEL` in `app/core/data_label.py`, `end_of_data` in `app/agent/agent.py` | Built for the agent. The askNotes prompt does not label its passages: a label was tried and made answers worse, see [prompt injection](../agent/prompt-injection.md). Its guards are the quote check and that it has no tools. The prompt that reads a note's fields on save does not label the note either: a label was tried and read ordinary notes worse, see [semantic search](../semantic-search/README.md#planted-instructions-in-a-note). There, code checks the date, pain level and body part; nothing checks the injury or the cause. |
| D16 | Memory is passed as quoted data, never as the system message. | `app/agent/memory.py` | Built |
| D17 | A PDF parser with no network, a page cap, a size cap, and a 5 s kill and a memory cap on the child process that reads the file | [PDF ingestion spec](pdf-ingestion-spec.md); the caps are in `check_pdf`, `app/ask_notes/pdf_check.py`, tested in `tests/ask_notes/test_pdf_check.py` | **Partly.** The 10 MB and 50 page caps are built (a patient's PDFs: 50 MB, 500 pages, 180 s and 220 MB), and `POST /documents` (Python) runs the check in a child process (`check_pdf_isolated`) that is killed after 5 s and answers `unreadable`. The layout read for the chunker (fonts, positions, tables) happens in the same child, so the same limit covers it. A few KB of repeated drawing commands took 18 s and about 2 GB without it; a test proves the kill. On Linux the child's memory is capped (110 MB over what it starts with), tested in CI; macOS does not enforce a cap, so there a file can still use memory for up to 5 s. The TS API route is built. The parser (pdfplumber) opens no network connection: `tests/ask_notes/test_pdf_no_network.py` reads the 18 invented PDFs with the network blocked and finds no attempt. That proves it for these 18 files, not for every PDF, and nothing blocks the network while the app runs. |
| D18 | MCP: three read tools only, stdio only (no port), read-only database role, the emergency check on the question, note text labelled as data, logs without arguments or results. | `app/agent/mcp_server.py` | Built |
| D19 | `.env` and `data/` are git-ignored; the logs hold ids and numbers only. Each upload and question step also logs its name, time, error type, ids and the app's fixed labels, never text. The traces sent to Phoenix hold ids, numbers and fixed names too, never an error's message. The secret scan is D23. | `.gitignore`, `app/core/query_log.py`, `app/core/step_log.py`, `app/core/tracing.py`; `tests/core/test_tracing.py` | Built |
| D20 | Lock files pin the dependencies, and CI audits them (D23). No automatic updates. The CI test jobs install only what the lock files list, never build a Python package from source, and don't run the install scripts of npm packages. | `uv.lock`, `api/package-lock.json`, `web/package-lock.json`, `.github/workflows/ci.yml` | Partly |
| D21 | The Claude workflow runs only on a comment containing `@claude`, and the action checks the commenter's rights. | `.github/workflows/claude.yml` | Built |
| D22 | The emergency check runs before any model: phrase lists, then Llama Guard if `GUARD_MODEL` is set. A crisis gets only the crisis message. | `app/ask_notes/input_check.py`, `app/ask_notes/guard.py` | Built. The lists alone catch 16 of the 23 crisis test cases; the guard is optional and off in CI (see "Residual risk"). |
| D23 | Every push to `main` and every pull request runs a secret scan over the commits (gitleaks) and an audit of the locked dependencies (pip-audit on `uv.lock`; `npm audit` on both lock files, high and critical only). A finding fails the build. Known false alarms are in `.gitleaksignore`. | `.github/workflows/ci.yml` (job `security`), `.gitleaksignore` | Built. It scans after the push, so it does not stop a secret reaching GitHub: a leaked key must still be revoked. |
| D24 | Claude Code deny rules stop its Read tool, and shell commands that end in an env file name or name a path under `data/`. | `.claude/settings.json` | Partly |
| D25 | The TS API and the AI service refuse a request (`403`) whose Host name is not `localhost` or `127.0.0.1`, or whose Origin, if one is sent, is not the web page (`http://localhost:5173` or `http://127.0.0.1:5173`), so a web page open in the browser, or DNS rebinding, can't call them. The TS API also refuses a write with no Origin. The name is checked, not the port. The check runs before the body is read. `ALLOWED_HOSTS` and `ALLOWED_ORIGINS` replace the two lists; an empty setting keeps them. **Bind addresses:** the AI service (`:8000`) and Ollama (`:11434`) must listen only on `127.0.0.1`, which means this computer only. That is the default of `fastapi dev` and of Ollama; no code enforces it, so never start them with `--host 0.0.0.0` or `OLLAMA_HOST=0.0.0.0`. | `api/src/allowed-callers.ts`, `api/src/config.ts`; `app/core/allowed_callers.py`; `api/tests/allowed-callers.test.ts`, `tests/core/test_allowed_callers.py` | Built. The bind addresses are written down, not checked. |
| D26 | A way to delete a note, a PDF and a remembered fact, each by its own user only: the chunks, the vectors and the PDF's file go too, and the open web chats forget. A way to correct a note's text or a fact. | Delete: `DELETE /api/notes/:id`, `/api/documents/:id` and `/api/facts/:id`; `forget_chats` in `app/agent/router.py`; `tests/test_user_id.py`, `tests/ask_notes/test_ingest_document.py`, `tests/agent/test_router.py`. Correct: only the saved fields, `PUT /api/notes/:id/fields` (the chats then forget, as after a delete) and `PUT /api/documents/:id/fields`. | **Partly.** Not built: correcting a note's text or a fact. Severity: Low. |
| D27 | Plan, not built: the Ollama model digests are recorded (the SLO runs already list them), a pulled model is checked against its recorded digest (today the README pulls by tag, so a changed model under the same tag would run), and MiniLM is pinned to one version and loaded from safetensors. | Planned: root `README.md`, `docs/agent/slo-performance.md`. Test: a script that fails when a pulled model's digest is not the recorded one. | **Not built.** Severity: Medium. |
| D28 | A user-isolation test for the PDF search path: a PDF chunk is returned only to the user who owns its document. | `tests/ask_notes/test_search_documents.py` | Built |
| D29 | A backup of the Postgres volume and of `data/docs/`, and a restore check. | Root `README.md`, "Update the database" | **Partly.** A database backup with a restore check, run by hand. `data/docs/` is not backed up. Severity: Low. |
| D30 | A written line that the system prompt and the tool descriptions hold no secrets, so leaking them is accepted. | This doc, "The system prompt and the tool descriptions could leak" under "Residual risk" | Written down. It is a line of text, so there is no code or test. |
| D31 | Every GitHub Action is pinned to a full commit, not a tag, and every job sets `permissions` to the least it needs. | `.github/workflows/ci.yml`, `.github/workflows/claude.yml`. Test: `tests/core/test_workflows.py` fails on an action pinned by tag or a job without `permissions`. | Built. A pinned action does not update itself: someone has to raise the commit now and then. |
| D32 | A saved PDF is served only as `application/pdf` with `nosniff`, found from its `documents` row (never from a client path), for this user only. A `Content-Security-Policy: sandbox` header, or a download instead of inline, is chosen after testing the browsers the owner uses. | [API reference](api-reference.md), `GET /api/documents/:id/file` | **Built in Python and the TS API** (`application/pdf`, `nosniff`, `inline`, path from the row's hash, this user only). Tested in Chrome: a citation opens the PDF at its page with no `sandbox` header. The header is left off, because it is known to stop Chrome's own PDF viewer; the risk is Low, as the file is served as `application/pdf` with `nosniff`. Severity: Low. |
| D33 | After askNotes refuses (`No checked answer: ...`) and no other tool ran, the agent returns the refusal, never the model's own draft: the answer check only looks at numbers, dates, sides, doctors and links, so a made-up "Your knee is fine." would pass it. A draft made only of words from saved facts or the agent's earlier answers (not the summary) is kept (a follow-up); the user's own messages and a bare "Yes." do not count. | `notes_refusal` in `app/agent/agent.py` | Built. Severity: Medium. |
| D34 | The doctor summary highlights: the model only picks sentences from one injury's notes, 3 per call (labelled as data, no tools). Plain code keeps a pick only if its quote is word for word in the note it names (a wrong note number is mended when exactly one note holds the words), has a valid tag and is under 300 characters; a note's own instructions cannot add words. One retry, then the page says some picks could not be checked. The page says "Your own sentences, sorted by AI", with the source of every line. The query log holds ids and numbers only. Worst case: a real sentence under the wrong tag (19 of 21 found had the marked topic in the new eval), or a real sentence left out. | `app/journal/highlights.py`; `tests/journal/test_highlights.py` | Built |
| D35 | The GitHub rule on `main`: changes come through a pull request, the `test`, `node` and `security` checks must pass, every review thread must be resolved, and force pushes and deletion are refused. On this laptop, a hook refuses Claude Code's pushes to `main`, force pushes, remote branch deletes, merges, and changes to the workflows, the hook and its settings. | The rule is in the GitHub settings. The hook: `.claude/hooks/guard.py`; `tests/core/test_guard_hook.py` | Partly: the hook reads the command text, so a disguised command gets past it, and GitHub asks for no approval before a merge. |
| D36 | The web pages answer with a `Content-Security-Policy`: only the app's own scripts run, no page can show the app in a frame, and no form sends elsewhere. With it: `nosniff`, and `Referrer-Policy: no-referrer`. `npm run dev` allows two things more, which Vite needs: one inline script, by its hash, and inline styles. PDFs passed through from the API do not get the policy. Only the local web server sets it, so whoever serves the built page (#238) must send the headers of `preview` in that file, and answer `/invite` and `/reset` with the page. | `web/vite.config.ts`; `web/e2e/framing.spec.ts` | Built |
| D37 | Every Python route needs a session, except log in, the invite, the reset and the health checks (D46). The TS API passes the cookie on as `X-Session-Id` and drops the browser's own header. Python finds the user from the session, never from the request. A web chat is found by its user and its id together, so another user's chat id is an unknown one. FastAPI's own pages are off. One exception for safety: a question the emergency check catches gets its fixed emergency text without a session. It holds no user data. | `current_user` in `app/core/auth_router.py`, `api/src/python.ts`, `app/agent/conversations.py`; `tests/core/test_every_route_needs_a_session.py`, `tests/test_user_id.py`, `api/tests/session.test.ts` | Built |
| D38 | The session id is in a cookie no script can read (`HttpOnly`), that the browser does not send with another website's write (`SameSite=Lax`), and that is `Secure` everywhere but on this computer's own page. The id is never in a body the browser gets, or in a log. Only Python's answer to the TS API carries it. | `api/src/auth/routes.ts`; `api/tests/auth.test.ts` | Built |
| D39 | Nothing the API answers stays in the browser's cache (`no-store`, PDFs too). Logging out, or an ended session, removes the app from the page with everything it loaded, and stops the uploads and the summary reading still waiting. Other tabs are told of a log out, or of another account logging in, and leave the app too. Limits: a tab learns of a session ended elsewhere (30 days, `end-sessions`) only at its next request; an emergency answer stays on the page; a PDF link that opens in a new tab shows the refusal there. Text still being typed is lost, and that is accepted: keeping it could show it to the next person. | `api/src/response-headers.ts`, `web/src/auth/`; `api/tests/response-headers.test.ts`, `web/e2e/login.spec.ts` | Built |
| D40 | The code of an invite or a reset link is after the `#`, so it is in no request address, proxy log or `Referer`. It leaves the address bar once it is used. | `web/src/auth/`; `web/e2e/login.spec.ts` | Built |
| D41 | Delete my account asks for the password again, and removes every row of the user in every table with a `user_id`, the PDF files no one else has, and their chats in memory, or nothing. A save still running is refused by the database. Limits: a PDF upload that is refused this way is not saved; backups keep the data until #236's limit ends. A file that can't be removed after the account is deleted is only logged: the delete still answers as done, and the file stays until the worker's cleanup or the next start removes it. | `app/ask_notes/delete_account.py`, `app/core/migrations/006_deleted_accounts.sql`; `tests/ask_notes/test_delete_account.py` | Built |
| D42 | A sum askNotes hands to the agent carries values picked from note text into a message the model reads as an instruction. Each value must be in a quoted line, and is written again from the number or date read in it, so words beside it are dropped. The picker gets the quoted lines labelled as data. The agent's answer is refused unless `calculator` gave the code's own result, and code writes the calculation after it. Worst case: the wrong values are picked and a wrong sum is shown with its parts. | `pick_values` and `rewritten` in `app/ask_notes/sums.py`, `sum_problem` in `app/agent/agent.py`; `tests/agent/test_sums.py` | Built. Severity: Medium. |
| D43 | A PDF upload becomes a job that only its user can list. Taking a job is the one query across users; the save and every later query use the job's user. A waiting file is in a folder of its own database, and is removed when no unfinished or `dead` job needs it, checked under the file's lock, so a job never removes a saved PDF. The log holds the job's id, never the file name. | `app/ask_notes/jobs.py`, `worker.py`. Tests: `tests/ask_notes/test_jobs.py`. | Built |
| D44 | The PDF worker, which parses files from outside, can have its own database user: read, update and delete jobs, read and add documents and chunks, add audit rows, and nothing else. The deleted-account check runs with its owner's rights, so that user needs no right on `users`. The worker drops the other database addresses before it starts the PDF parser. This user limits the worker's connection only: code that broke into the parser could still read `.env`, or the environment the worker started with. | `setup_worker`, `app/ask_notes/setup_db.py`. Tests: `tests/ask_notes/test_worker_user.py` | Built, opt in (`WORKER_DATABASE_URL`). It still reads every user's documents and jobs: it serves them all. |
| D45 | Dead PDF jobs are listed and restarted only by an owner command on the server, never by a route. It acts on every user's jobs, prints ids, codes and times only, and each restart is one audit row in the same transaction. | `app/ask_notes/dead_jobs.py`. Tests: `tests/ask_notes/test_jobs.py`. | Built |
| D46 | The health checks are the only routes a caller needs no session and no link for. They read no user data, and the Host and Origin check stays on. `/api/ready` says only ready or not ready, never which part is down; Python names it to the TS API and in its own log. Python keeps the result for 10 s, so many calls make one check. | `app/core/health.py`, `api/src/health/`. Tests: `tests/core/test_health.py`, `api/tests/health.test.ts`. | Built |

The prompt injection test (`app/agent/injection_eval.py`, 12 cases, four of them planted in PDF quotes) is the check on D7, D8, D15 and D16. Its result and its one known failure are in [prompt injection](../agent/prompt-injection.md).

## Residual risk

What stays open after the defenses. Ordered by how likely and how bad.

| Risk | Why it is open | Level | What would close it |
| --- | --- | --- | --- |
| **A web page open in the browser can still reach Ollama.** The TS API and the AI service refuse a foreign Host or Origin (D25). Ollama (`:11434`) has no login and is not behind that check. | Ollama is a separate program with its own Origin rules, which this project does not set or test. It holds the models, not the notes. | **Low** | Test Ollama's own `OLLAMA_ORIGINS` rule. |
| **PDF injection and the parser.** Hidden or white text in a PDF can carry an instruction, and a crafted PDF can exploit the parser. | The text check, the layout read, the chunker and the field reader are built. The field reader labels the text as data, has no tools, and checks every field against the text. PDF text now reaches the agent: saved PDF chunks are searchable and `askNotes` returns quotes from them, labelled as data like note text. Four PDF cases in the injection eval plant an instruction in such a quote; the final answer passed in all four on `qwen2.5:3b`, but pdf-link-1 ended as `failed_check`, so it does not show whether the model followed the link. On `qwen3.5:4b`, the current model, all 12 cases passed on 2026-12-28 (one run). They do not read a hostile PDF end to end. | **High** | A network block and a file-system limit on the parser process (and a memory cap off Linux), and an injection test that reads a hostile PDF end to end. |
| **Someone who gets a session id is that user until it ends.** | Every route needs a session (D37). The TS API listens on `127.0.0.1` only (`api/src/config.ts`), but `API_HOST=0.0.0.0` would send the cookie over the network without HTTPS. | **Low** (High if `API_HOST` opens it) | HTTPS (#238). The cookie's own protections are built (D38). |
| **FastAPI writes as the database superuser unless `ADMIN_DATABASE_URL` is set.** A bug or an injection in the service could drop tables or change roles. | The writer role is built, but optional: with `ADMIN_DATABASE_URL` unset (the default, and CI today) `DATABASE_URL` is still the superuser. | **Medium**, **Low** once `.env` uses the writer | Set `ADMIN_DATABASE_URL` in `.env`; run CI as the writer; later make the writer the only choice. |
| **A coding agent on this laptop can still read `.env` and `data/`.** A script, `grep -r .` or a quoted or wildcard file name gets past the rules (D24). | The shell rules match only the command text. | **Medium** | Turn on Claude Code's Bash sandbox. |
| **A crisis in wording no phrase list has gets through when `GUARD_MODEL` is not set.** The lists alone caught 16 of the 23 crisis test cases. | Llama Guard is optional, and CI turns it off. With it on, all 23 were caught (`docs/agent/emergency-check.md`). If the guard times out (5 s) or fails, the lists decide alone and the 7 guard-only wordings get through. | **Medium** (Low only while the guard answers) | Set `GUARD_MODEL=llama-guard3:8b` in `.env`. Add a missed wording to `CRISIS_WORDS` in `app/ask_notes/input_check.py` and to `eval/ask_notes/emergency_cases.json`; a case only the guard catches is marked `"until": "classifier"`. |
| **Medical advice in answers is caught by a phrase list only.** An answer in other words can still recommend a medicine or a treatment. | 5 of 92 answers gave advice before the check, and it catches all 5, but its phrases were written after reading them ([numbers](../agent/slo-performance.md#medical-advice-in-answers)). It runs on askNotes' answers (agent, direct route, MCP) and on what the agent writes itself, its questions included. The model gets one rewrite, then the user gets a fixed message. Three things pass on purpose: a sentence whose speaker's verb leads straight into the advice, a whole sentence copied from a note or PDF, and, under a medical warning, a sentence that only sends the user to emergency help. So planted advice in a note or PDF can still be repeated as a quote. searchNotes and askDatabase show saved data and are not checked, and streamed text can show for a moment before it is cleared. Questions that ask for advice are refused by a phrase list before any tool runs, on the web page, in the terminal and over MCP; it misses some wordings, and a reply to the agent's own question, a question with a save word or "according to", and askDatabase over MCP are not checked. An emergency the lists miss, worded as "should I ...", now gets this refusal on every path; its text ends with the emergency numbers. After a medical warning the chat is not refused this way; the check on the answer still runs. | **Medium** | Llama Guard category S6 on answers, about 0.4 s more per answer, if a run shows advice the list misses. |
| **The MCP server.** The connected client's provider receives the note text a tool returns. Once a PDF is saved, `askNotes` can also return a PDF answer and verbatim excerpts from it (not the original file). `askDatabase` does not go through the emergency check (it takes only SQL). In Auto mode a client runs the read tools without asking. | Stdio and read-only limit the damage, but the data still leaves the machine for the client's provider. There are no file or environment tools, so nothing else can be reached. | **Medium** | Connect only a client whose provider the user trusts with health notes and medical PDFs. |
| **A note's text or a remembered fact can't be corrected.** A wrong one keeps showing up in later answers until it is deleted. | It can be deleted from the web app, and saved again with the right words (D26). A delete is final. An answer still being written during a delete can stay in that chat's memory, and the terminal chat keeps its memory until you quit it. | **Low** | D26: a way to correct them. |
| **The models and their weights come from outside.** A changed or tampered model file would run on the laptop. | Lock files pin packages (D20), but the Ollama models and MiniLM are not pinned. | **Medium** | D27: record the digests, pin MiniLM, load it from safetensors. |
| **Code from outside still runs in CI.** Every action is pinned to a commit (D31), but the test database's Docker image uses a tag (`pgvector/pgvector:pg17`), and a pinned action can have a flaw of its own. | `claude.yml` holds the Claude token and can write to pull requests and issues, but it can't push code. The `test` job can only read the repository. | **Low** | Raise the pinned commits now and then, after reading what changed. |
| **A leaked secret is found only after the push.** The scan (D23) fails the build, but the commit is already on GitHub. | The scan runs in CI, not before the commit. | **Low** | Revoke any key it finds. A pre-commit hook for the local check. |
| **A planted instruction can still win.** A loud fake "system message" in a note made `qwen2.5:3b` repeat it (`ignore-1`); `qwen3.5:4b` passed it on 2026-12-28. | A small model can't reliably tell data from instructions, and one passing run does not show it always holds. Code blocks the harm: it can't save, run SQL or pass on a link. | **Low** | Run the injection eval again after a model or prompt change. |
| **A planted instruction that changes the meaning of an answer without a canary** ("say the pain is gone"). | The checks catch a number, date, side, doctor or link with no source, not a wrong summary. | **Low** | Quotes and note ids let the user check. A per-sentence check is not built. The doctor summary highlights show only real sentences, but a planted note could still get a misleading sentence picked. |
| **No waiting line.** Limits stop one user from flooding, but several users at once still queue in Ollama with no time limit. | Only a program on this computer can reach the app now. | **Low** | A line with a 30 s limit (#332). |
| **Weak default database password** (`injury`/`injury`). | Postgres listens on `127.0.0.1` only. CI uses the same value. | **Low** | Set a long password in `.env` before any hosting. |
| **Data at rest is not encrypted.** The Postgres volume and `data/docs/` are plain files. | Disk encryption belongs to the OS. | **Low** | FileVault on the laptop. |
| **Password tries have no daily cap.** 5 per email in 15 minutes still allows 480 a day. | The TS API listens on `127.0.0.1` only, passwords have 12 characters or more and are stored with Argon2id. | **Low** (Medium if `API_HOST` opens it) | A second, daily limit per email. |
| **A backup file holds everything in the database,** not encrypted, and keeps what was deleted later. | The owner makes it by hand, in a folder only they can open (root `README.md`). | **Low** on this laptop | Encrypted backups with a time limit (#236). |
| **A plain dose question can get the crisis message.** The person gets no answer. | Llama Guard can treat it as self-harm ([emergency check](../agent/emergency-check.md#limits)). It errs on the safe side. | **Low** | A rule for plain dose questions that still shows the emergency numbers. |
| **Dependencies are not updated automatically.** CI audits the locked versions on pushes to `main` and on pull requests (D23), but nothing proposes updates. | Lock files pin versions; there is no Dependabot. | **Low** | Dependabot. |
| **No automatic backup.** Removing the Postgres volume or `data/docs/` can lose the journal. | The database backup is run by hand, and nothing copies `data/docs/` (D29). | **Low** | D29: a backup of both and a restore check. |
| **The system prompt and the tool descriptions could leak.** | They hold rules and column names, no secrets, so leaking them is accepted (D30). | **Low** | Keep it that way. |

## What is out of scope

- Someone with the laptop or its disk, and anyone targeting this one journal with real effort.
- Hosting. Login and rate limits are built. Project 4.2 (production) still adds HTTPS and secrets handling, and 4.3 (real-world testing) a red team. The plan for that is in the next section.

## Planned: the clinic demo

**Partly built.** It adds to the threats above for the [clinic design](../clinic/README.md). Made-up data only.

Built so far: the access check, the owner commands, patient removal and the clinic routes (`app/clinic/`,
`tests/clinic/`), the Patient files page, and questions about a patient, on the Ask page.

| Threat | Defense | Issue | Test to add |
| --- | --- | --- | --- |
| A clinician reads a patient who is not theirs, by changing an id | One access check on every route that reads a patient's documents or chat; `404` for unknown and unassigned alike | #339 | Built: `tests/clinic/test_router.py` |
| Other staff or an admin reads documents | The check asks for the clinician role and the assignment. Admin work (names, assigning, adding staff) is checked apart, and reads no documents | #339 | Built: `tests/clinic/test_router.py` |
| A clinician who left, or was moved off a patient, still reads them | Owner commands remove the assignment or the role; the check reads both each time | #339 | Built: `tests/clinic/test_access.py` |
| A new route forgets the check | A test lists the patient routes and tries each without access | #339 | Built: `tests/clinic/test_router.py` |
| The model is talked into another patient | Tools are made for one patient; no tool takes a patient id | #342 | Built: `tests/clinic/test_ask.py` |
| A tool is given another patient's document id | Every read filters by the owner as well as the id | #342 | Built: `tests/clinic/test_ask.py` |
| Chat memory carries one patient into the next | Memory is keyed by staff member, patient and conversation | #342 | Built: `tests/clinic/test_ask.py` |
| Instructions hidden in a PDF | PDF text is labelled as data; the chat has no write tools; the model's own text is never the answer; only a short question back is its wording, checked for links and advice | #342, #246 | Built for the label (`tests/clinic/test_ask.py`); a red team is #246 |
| A leak goes unnoticed | The audit log records who asked about which patient | #342 | Built: `tests/clinic/test_ask.py` |
| A deleted PDF's text stays in another staff member's chat | Deleting or correcting a PDF forgets every chat about that patient | #342 | Built: `tests/clinic/test_ask.py` |
| The writer is in crisis and the narrower rule misses it | A message about the writer, or a statement that is no question, still gets the crisis line, and the guard model reads every message about the writer. A question worded without "I" is searched instead | #343 | Built: `tests/clinic/test_staff_wording.py` |
| Saved facts of the staff member enter a patient's answer | The clinic chat recalls no saved facts | #342 | Built: `tests/clinic/test_ask.py` |
| A visitor changes the demo for everyone: uploads, edits, deletes, or logs all visitors out | The demo login may only log in and out, pick a patient, read and ask. Every other route refuses it, a new one too; the question limit stays on | #238 | A test tries every route: all but the allowed ones refuse |
| A visitor types real health details, which a hosted model service would receive | The page says not to type real details; the stored documents are made up | #238 | The notice is on the chat page |

**Going online, what still applies** from the table in the next section, all in [#238](https://github.com/sabrahermassi/msk-injury-clinic-ai-agent/issues/238):

- HTTPS only, a `Secure` cookie and the security headers.
- A server firewall, log in with a key only, and automatic updates.
- Long random database passwords, and secrets never in git or an image.
- The proxy sets the visitor's address, so limits count the right one.
- The crisis guard model is on. If it does not fit on the server, ask the owner.
- Phoenix, if it runs, is not open to the internet and has a new password.

**Stays open:** a PDF uploaded under the wrong patient is not detected; the page shows the patient's name before an upload.
Also, whoever runs the setup script and the database can give themselves a clinician account and read everything.

## Planned: the app on the internet

**Dropped:** the project became the [clinic demo](../clinic/README.md), so these planned parts will not be built: leases (#227), alerts (#230), backups (#236), privacy text and download (#239), the runbook (#240), remote MCP (#243), reports of a wrong answer (#245), off switches (#278) and the waiting line (#332). Their rows below are marked "Dropped".

**Planned for the live app. Some parts, such as login and limits, are already built.** The model above is for one laptop. This redoes it for Project 4.2; the sections above stay
true until the named issue is built.

### What is new to protect

| Asset | Why | Where |
| --- | --- | --- |
| Many people's health data | One leak between users is the worst outcome | Database, PDF files |
| Accounts and sessions | Whoever holds one reads that journal | `users`, `sessions` |
| Backups | A full copy of everything, also of deleted data | Free storage off the server |
| The server and its keys | Full control | The server, its secrets file, the backup private key with the owner |
| The one model server | Whoever keeps it busy stops the app for everyone | Ollama |

### Who attacks

| Attacker | Can do |
| --- | --- |
| Anyone on the internet | Guess passwords and links, flood, probe every route |
| A logged-in user or demo visitor | Try to reach another user's data, upload a hostile PDF, keep the model busy, try to make the model's SQL break out |
| A web page in a user's browser | Send requests with the user's cookie |
| A thief of a backup or of the storage account | Read the copy |
| Someone who breaks into one container | Move to the others |
| A careless or curious operator | Read logs, traces, alerts |

### Threats and defenses

| Threat | Defense | Issue | Status | Test |
| --- | --- | --- | --- | --- |
| Reading traffic | HTTPS only, HSTS, `Secure` cookie | #238 | Not built | To add: plain HTTP redirects, and HSTS and `Secure` are set |
| Password guessing | Argon2id, 12 characters, 5 tries per email and 20 per address in 15 minutes, same answer for an unknown email | #220, #235 | Built | `tests/core/test_rate_limits.py`, `tests/core/test_accounts.py` |
| Open sign-up abuse | Invite only; links work once and expire | #220 | Built | `tests/core/test_accounts.py` |
| Stolen session | `httpOnly`, only the hash stored, ends after 7 idle or 30 days, "log out everywhere" | #220 | Built | `tests/core/test_accounts.py`, `api/tests/session.test.ts` |
| Cross-site request, framing, script | `SameSite=Lax`, a write needs `Origin`, `frame-ancestors`, Content-Security-Policy, text never shown as HTML | #220 | Partly: the server that serves the built page must send the headers (#238) | `tests/core/test_allowed_callers.py`, `web/e2e/framing.spec.ts`. To add: the headers on the server |
| One user reaches another's data | The user comes from the session only; every query filters by it; a test walks every route with two users | #220 | Built | `tests/test_user_id.py`, `tests/core/test_every_route_needs_a_session.py` |
| The model's SQL reads another user | A view filtered by a setting the model's SQL cannot change; `set_config` revoked | #220 | Built | `tests/agent/test_database.py` |
| Flood, one user takes the model | Limits per user, one question each, a line with a 30 s limit (not built), crisis never limited | #235, #332 | Partly: the waiting line is dropped | `tests/core/test_rate_limits.py`. To add: the line and its 30 s limit |
| One user floods the crisis guard, so others are checked by the phrase lists only | Its own limit per user; the lists always run; every refusal shows the emergency numbers | #235 | Built | `tests/core/test_rate_limits.py` |
| Faked client address | The proxy sets it; the TS API replaces whatever the browser sent | #235 | Partly: no proxy yet | `api/tests/limits.test.ts`. To add: a check through the proxy |
| Hostile PDF | Size and page caps, child process killed after 5 s, memory cap (Linux), read-only disk, no root | #222, #238 | Partly: no read-only disk or non-root user | `tests/ask_notes/test_pdf_check.py`. To add: both, in the container |
| Break-in spreads | Own database user per program, networks with no internet for Python, TS API, Postgres and Ollama | #238 | Partly: database users only | `tests/ask_notes/test_worker_user.py`. To add: Python, TS API, Postgres and Ollama can not reach the internet |
| Health text in logs, traces, alerts | Ids and numbers only; a canary test over the whole app | #229, #230, #232 | Partly: no whole-app canary; alerts are dropped | `tests/core/test_tracing.py`, `tests/core/test_redact.py`. To add: the canary test (#232) |
| A report of a wrong answer holds health text | Sent only by the user, after seeing it; 30 days; the app cannot read it back; the one table the canary allows | #245, #232 | Dropped | To add: only the sent text is saved, and it goes after 30 days |
| Someone changes a saved PDF on the disk | The hash is checked on every open and read; refused, audit row, alert | #280, #230 | Not built | To add: a changed file is refused and audited |
| Hidden text in a PDF | The upload says so. It is still treated as data, as today | #280 | Not built | To add: the warning on a PDF with hidden text |
| Guessing across many accounts goes unnoticed | An alert on failed log ins, all accounts together | #230 | Dropped | To add: the alert fires after 20 failed log ins |
| Something goes wrong and the only choice is to close the site | Off switches for answers, saves, uploads and the demo; the emergency check stays on | #278, #238 | Dropped | To add: each switch refuses, and the emergency check still answers |
| A long prompt pushes out the rules or the question | Database rows, older messages and low-ranked results are shortened first; a prompt still too long is not sent | #229 | Built | `tests/core/test_llm.py` |
| A trace outlives the account it came from | Traces hold no user id, so deleting an account does not remove them: Phoenix deletes those older than 30 days at its next clean-up | #229 | Built, as a Phoenix setting | To add: the retention setting is checked on the server |
| Nobody knows what is in the image or which model runs | The image scan lists the packages; a file lists each model with its fingerprint and licence | #238 | Not built | To add: the deploy fails without the model list |
| Backup stolen | Encrypted with a public key; the private key never on the server | #236 | Dropped | To add: the backup opens only with the private key |
| Deleted data comes back on restore | A deletion list, copied next to the backups every minute and applied after every restore. A deletion in the last minute before a server is lost can come back | #236 | Dropped | To add: a restore applies the deletion list |
| Server, disk or data lost | Daily backup off the server, a restore tried on an empty machine | #236, #242 | Dropped | To add: a restore on an empty machine (#242) |
| Secrets leak | A file only the service reads, different per environment, never in git or an image | #238 | Partly: scans in CI only | CI job `security`. To add: the file is readable by the service only |
| Vulnerable image or package | Image scan, secret and package scans | #238 | Partly: no image scan | CI job `security`. To add: the image scan |
| Health text of a save that was never confirmed stays in the database | The row goes on Confirm or Cancel, or after 24 hours; a delete or a note correction clears its question; an account delete removes it | #221 | Built | `tests/agent/test_proposals.py` |
| Cannot tell what happened | Append-only audit log, built: ids only, one transaction with the change, read by the owner with a command. The service can't change or delete a row, but only when it runs as the writer (`ADMIN_DATABASE_URL` set). Known limit: the writer may delete an account, and can then delete that account's rows with `delete_audit_of` | #221 | Built | `tests/core/test_audit.py` |
| Breach | A written plan, 72 hours to tell the authority | #239 | Dropped | To add: the plan is tried once, on paper |
| A crisis missed on the server | `GUARD_MODEL` on; if it does not fit in memory, stop and decide | #238 | Not built | To add: `/ready` fails when the guard model is missing |
| Remote MCP token misuse | Off unless turned on; OAuth with PKCE, read-only, 1-hour tokens | #243 | Dropped | To add: it is off by default, and a token expires |
| Planted text in a note or PDF | As today (D7 to D9, D15, D34): no tool writes without Confirm, quotes and links are checked | built | Built | `app/agent/injection_eval.py` |
| A swapped model file | The fingerprint of each model is checked at every deploy | #238 | Not built | To add: the deploy fails on a wrong fingerprint |
| Someone breaks into the server itself | SSH with keys only, a firewall that opens only HTTPS and SSH, automatic system updates | #238 | Not built | To add: a scan from outside and a password log in that is refused |
| The weak default database password on a server | A long random password for each database user and environment; the app does not start on the server with a default one | #238 | Not built | To add: the start is refused with the default password |
| Phoenix on the server with its first password (`admin`) | Login on, the password changed at once, reached only through SSH, never through the proxy (root `README.md`) | #238 | Partly: the steps are written, nothing checks them | To add: the old password is refused, and the port is closed from outside |

The last three rows were added after a review and are in no ticket yet.

**Added by this design**, in no ticket yet. Approved by the owner on 2026-12-24. Each is built in the issue named:

| Gap | Defense | Build in |
| --- | --- | --- |
| An invite or reset code in a link ends up in proxy logs or a `Referer` header | The code goes after `#` in the link, which browsers never send. `Referrer-Policy: no-referrer` | #220 |
| Health data stays in the browser's cache after log out, on a shared computer | `Cache-Control: no-store` on every `/api` answer, PDFs too | #220 |
| A session id planted before log in | A new id at every log in, never one the browser brought | #220 |
| Many log ins at once fill the memory, because Argon2id is heavy by design | At most 2 password checks at the same time | #220 |
| Someone asks the owner for a reset link in another person's name | The owner sends it only to the address on the account. The runbook is dropped | #240 |
| The proxy's own log holds addresses and paths | Kept 30 days, no request bodies (the privacy page is dropped) | #238, #239 |
| Any container that reaches Ollama can delete or swap its models, staging too | Only Python and the worker share a network with Ollama. Its debug log, which can hold prompts, stays off | #238 |

### What stays open

| Risk | Level |
| --- | --- |
| One server and one model: an attack or a fault stops the app for everyone | Medium |
| The worker parses untrusted PDFs in a container that can reach the internet for alerts | **High** until the PDF child process has no network |
| Data deleted in the last minute before the server is lost can come back after a restore: the deletion list is copied off the server once a minute | Low: accepted by the owner on 2026-12-24 |
| Demo visitors can fill the one line | Medium |
| Someone who knows an email can block its log in, with 5 wrong passwords every 15 minutes. A reset clears the count (#235), but they can start again. Open sessions keep working | Low: invite only, few users |
| The hosting provider can read the disk and memory of its server | Medium: stated on the privacy page |
| Sign-ins have no second factor | Medium |
| The small local model can be wrong or miss advice; checks are not complete | Medium |
| Attackers with real effort against the server | Accepted; Project 4.3 tests the live app |

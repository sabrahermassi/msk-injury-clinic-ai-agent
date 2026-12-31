# Clinic documents agent: system design

**Partly built:** roles, patients, the access check, the owner commands (`app/clinic/manage.py`), the web routes and
the Patient files page, and questions about a patient on the Ask page. Clinic staff pick a patient and ask about that patient's PDFs. It builds on the
[notes design](../redesign/system-design.md). Its targets are in [slo.md](slo.md), the work is tracked in
[#336](https://github.com/sabrahermassi/msk-injury-clinic-ai-agent/issues/336).

## What it is

- A practice project for a tool-calling agent and agentic RAG, shown as a live demo to recruiters.
- One small clinic. Made-up patients and made-up PDFs only, never real data.
- It grows in documents, not users: hundreds of pages first, then thousands.
- The answer comes from the chosen patient's PDFs, with the document, page and quote. Otherwise it says it could not find it.
- It gives no medical advice or diagnosis.

**Left out:** scans (OCR), typed notes, real patient data, several clinics, and an admin screen (a setup script does that work).

## Who can see what

| Role | Patients | PDFs and questions | Assign patients |
| --- | --- | --- | --- |
| Clinician (doctor or physiotherapist) | Their assigned ones | Upload, read, ask | No |
| Other staff (nurses and others) | None | None | No |
| Admin | All, by name | None | Yes, and adds staff |

- A patient can have several clinicians.
- An account with no role keeps only its own notes: it sees no patients. The notes pages stay when old parts are removed
  ([#347](https://github.com/sabrahermassi/msk-injury-clinic-ai-agent/issues/347)); the owner lists what goes.

## The main choice: a patient owns their documents

Every table already stores an owner in `user_id`, and every search filters on it. For clinic documents that
column holds the **patient's** id.

| | Patient id in `user_id` (chosen) | A new `patient_id` column |
| --- | --- | --- |
| Search, citation and worker reading code | Unchanged | Every query changes |
| A missed filter | Cannot happen in old code | Shows another patient's data |
| Cost | The column name is misleading | A larger migration |

So two ids exist in a clinic request, and the code never mixes them:

| Id | Who | Used for |
| --- | --- | --- |
| **Actor** | The logged-in staff member | Session, access check, rate limits, chat memory, query log, audit log |
| **Owner** | The patient | Documents, chunks, jobs, search and files |

**One function turns an actor and a patient id into an owner id.** It checks the role and the assignment, and every
clinic route calls it before anything else. A patient who does not exist and a patient who is not assigned get
the same `404`. The model never sees or picks the owner: the tools are made for one patient, as they are made for
one user today.

**The clinic's web routes** list my patients, and upload, list, edit, delete and open one patient's PDFs, with the
upload status, and ask about a patient. A clinician picks the patient once, under "Patient" in the menu (then in the bar on top), for both
Patient files and the Ask page; each patient starts an empty chat. With a patient picked the menu shows only those two
pages; with "My notes" it shows the notes pages. The four demo patients have six ready-made questions under "Quick questions"
at the top of the chat (a drop-down after the first one), taken from the eval question files and sent when pressed; other
patients get three general ones.

The addresses (Python has the same paths without `/api`):

| Route | Does |
| --- | --- |
| `GET /api/clinic/patients` | A clinician's assigned patients, each with their date of birth; all for an admin; none for anyone else |
| `POST /api/clinic/patients/{patient}/agent/stream` | Ask about that patient |
| `GET /api/clinic/patients/{patient}/documents` | That patient's PDFs |
| `POST /api/clinic/patients/{patient}/documents` | Upload one PDF |
| `GET /api/clinic/patients/{patient}/documents/jobs` | Upload status |
| `PUT /api/clinic/patients/{patient}/documents/{id}/fields` | Correct the fields |
| `GET /api/clinic/patients/{patient}/documents/{id}/file` | Open the PDF |
| `DELETE /api/clinic/patients/{patient}/documents/{id}` | Delete the PDF |

`GET /api/auth/me` also answers the person's role.

### Taking access back

The owner can remove one patient from a clinician, or remove a person's role and all their patients. The role and the
assignment are read on every request, so access stops at the next one. The account and its records stay.

### What this does not give for free

Today one id is both the owner and the person acting, so these change:

| Code today | With only the patient id | Change |
| --- | --- | --- |
| Upload limit counts against `user_id` | Counted per patient | Count against the staff member |
| Library limits count one `user_id` | 5,000 PDFs per patient | Count all patients together |
| Upload, edit, delete and open write `user_id` to the audit log | The log loses who did it | Record the staff member and the patient |
| Deleting a PDF forgets the caller's chats | Other staff keep the deleted text in chat | Forget every chat about that patient |
| Delete my account removes the account's audit rows | The record of who asked about whom goes too | An account with a role, or with clinic records, can't delete itself |
| Delete my account needs a password and a `users` row | It can't remove a patient | An owner command, which locks the patient's row and adds the id to `deleted_users`, so a running job saves nothing. It removes the patient's files too |
| The clean-up of renamed files knows only accounts | A failed removal leaves a patient's files renamed | It checks patients too |
| The worker's `pdf_saved` row writes `user_id` | The patient's id lands where the staff member belongs | Leave `user_id` empty and fill `patient_id` |

## The parts

No new part. The web app, TS API, Python service, worker, Postgres with pgvector and the models are the ones in the
[notes design](../redesign/system-design.md#the-parts).

```mermaid
flowchart LR
    W[Clinic tabs] --> T[TS API]
    T --> P[AI service]
    P --> C{Access check}
    C --> A[Agent]
    C --> J[Job queue]
    J --> K[Worker]
    A --> D[(Postgres)]
    K --> D
    A --> M[Model]
```

## Upload

```mermaid
flowchart TB
    subgraph U1["1. At once"]
        direction LR
        A[Pick PDFs] --> B{Your patient?}
        B -->|yes| C{PDF, in size?}
        C -->|yes| D{Saved before?}
        D -->|no| E{Under limits?}
        E -->|yes| Q[Queue a job]
        B -->|no| X[Refused]
        C -->|no| X
        E -->|no| X
        D -->|yes| Y[Already saved]
    end
    subgraph U2["2. Read"]
        direction LR
        W[Take the job] --> G{Readable?}
        G -->|yes| H{Has text?}
        G -->|no| Z[Not saved]
        H -->|no, a scan| Z
    end
    subgraph U3["3. Index"]
        direction LR
        I[Cut by page] --> J[Read metadata] --> K[Join tiny ones] --> L[Add header] --> M[Embed pieces]
    end
    subgraph U4["4. Save"]
        direction LR
        N{Anything fail?}
        N -->|no| O[(Metadata)]
        N -->|no| P[(Pieces)]
        N -->|no| R[(Audit row)]
        O --> S[Keep the file]
        P --> S
        R --> S
        S --> T[Shown as saved]
        N -->|yes| V{Try again?}
        V -->|up to 4x| AG[Back in queue]
        V -->|no| Z2[Not saved]
    end
    U1 --> U2 --> U3 --> U4
    class B,C,D,E,G,H,N,V ask
    class X,Z,Z2 stop
    class T,Y good
    classDef ask fill:#fff8e6,stroke:#c99a2e,color:#17181a
    classDef stop fill:#fdecec,stroke:#c2504a,color:#17181a
    classDef good fill:#e8f7f5,stroke:#0b6b62,color:#17181a
    style U1 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style U2 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style U3 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style U4 fill:#f6f8f8,stroke:#d5dede,color:#17181a
```

1. The clinician picks a patient and chooses many PDFs.
2. The access check gives the owner id.
3. Each file is checked, then queued as a job, as today.
4. The worker reads the file, cuts it into chunks, embeds them and saves them under the patient.
5. The page shows each file as waiting, reading, saved or not saved, with the reason.

**Chunks stop at page breaks**, so the cited page is right and "read a page" can use the chunks. This changes chunking for
every PDF: one saved before keeps its old chunks until it is deleted and uploaded again. The PDF golden run has not been
run since the change.

Uploading the same file twice for one patient saves it once. The same file for two patients makes two documents.

## Ask

The green tool leads on to step 3. "Write again" goes back through the same checks.

```mermaid
flowchart TB
    subgraph A1["1. First"]
        direction LR
        Q[Question] --> C{Own crisis?}
        C -->|no| P{Your patient?}
        P -->|yes| AU[Log who asked]
        AU --> L{Under limit?}
        L -->|yes| G{Other person?}
        C -->|yes| H[Help message]
        P -->|no| X[Refused]
        L -->|no| X
        G -->|yes| R[Fixed reply]
    end
    subgraph A2["2. Tools"]
        direction LR
        T1[List PDFs] ~~~ T2[Search PDFs] ~~~ T3[Read a page] ~~~ T4[Calculator] ~~~ T5[Ask you back] ~~~ T6[Ask the PDFs]
    end
    subgraph A3["3. Search"]
        direction LR
        AD{Wants advice?} -->|no| NF[Name or date?]
        AD -->|yes| RF[Refused]
        NF --> W[Word search]
        NF --> V[Meaning search]
        W --> F[Fuse 30/70]
        V --> F
    end
    subgraph A4["4. Rank"]
        direction LR
        RR[Rerank, top 5] --> CU[Drop weak ones] --> BP[Same body part] --> NB[Add context]
    end
    subgraph A5["5. Write"]
        direction LR
        M[Model writes] --> FD{Found it?}
        FD -->|no| SL[Read more once]
        SL --> F2{Found now?}
        F2 -->|no| NO[Not found]
        F2 -->|yes| DR[Draft answer]
        FD -->|yes| DR
    end
    subgraph A6["6. Check"]
        direction LR
        K1{Quotes real?} -->|yes| K2{Facts match?}
        K2 -->|yes| K3{No advice?}
        K3 -->|yes| OK[Cited answer]
        K1 -->|no| RT{Retried yet?}
        K2 -->|no| RT
        K3 -->|no| RT
        RT -->|no| AG[Write again]
        RT -->|yes| NO2[Refused]
    end
    subgraph A7["7. Show it"]
        direction LR
        S1[Add a caveat] --> S2[Log the run] --> S3[Keep the chat] --> S4[Page to read]
    end
    A1 --> A2 --> A3 --> A4 --> A5 --> A6 --> A7
    class C,P,L,G,AD,FD,F2,K1,K2,K3,RT ask
    class H,X,R,RF,NO,NO2 stop
    class T6,OK good
    classDef ask fill:#fff8e6,stroke:#c99a2e,color:#17181a
    classDef stop fill:#fdecec,stroke:#c2504a,color:#17181a
    classDef good fill:#e8f7f5,stroke:#0b6b62,color:#17181a
    style A1 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style A2 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style A3 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style A4 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style A5 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style A6 fill:#f6f8f8,stroke:#d5dede,color:#17181a
    style A7 fill:#f6f8f8,stroke:#d5dede,color:#17181a
```

1. The clinician picks a patient and asks.
2. The crisis check runs first, then the access check. Only the writer's own crisis stops a question ("I want to die").
   There is no medical warning: "Did she have chest pain?" is answered from the documents.
   Then code checks for a named person who isn't the open patient or one of their doctors: that question gets a fixed
   reply and no model is called. It misses a person who isn't named ("her husband's knee") and unusual name shapes, such as a name in small letters.
3. The agent works with tools for that patient only.
   When an answer is "not found" within 12 seconds, code reads once more with the next best passages added; a doctor or
   date named in the question still limits it. That second try gets one attempt and replaces the first "not found" only if
   it answers. The agent can't turn a "not found" into a question back, and it does not pick a PDF or dates for the answer.
   For a patient, the model first lists each fact that answers the question, with its sentence, then writes the answer.
   Code does not check that list.
4. The answer check keeps only quotes found word for word on the named page. A wrong quote beside good ones is dropped,
   and the other checks judge the answer on what is left. When the question names one day that has its own visit entry, the
   passages of that day are put last in what the model reads, and a quote from another day's entry is rejected unless it
   names that day or points back to it ("last session"). Not for "since", "after", "before" or "until" a day, or for a comparison.
5. The audit log records who asked about which patient, without the question.

| Tool | Does |
| --- | --- |
| List documents | The patient's PDFs: title, date, type, pages |
| Search documents | BM25, vectors and the reranker; drops passages under the rerank cutoff unless a named doctor or date narrowed the search; may search again when the result is weak |
| Read a page | The text of one page of one of those PDFs |
| Ask documents | An answer with quotes from the found passages |
| Calculator, ask the user | As today |

- **No write tools.** The clinic chat saves no note or fact, and has no database tool.
- **Chat memory** is kept per staff member, patient and conversation, so changing patient starts clean.
- **PDF text is data, never instructions,** and reaches the model labelled as data.

It is today's agent loop (`run_agent`), with the patient's tools, its own instructions and its own rules
(`app/clinic/agent.py`). The model only chooses tools. The reply is the quote-checked answer of "Ask documents", the list of
PDFs written by code, or one short question back. Only that question is the model's own wording, checked for links and
advice. The list is the reply only when the question
asks which PDFs exist. A question in two parts gets both answers, and a fixed line says when a part got none. The typed question
is asked, unless it leans on the chat ("it", "that one") or the model split it, and no rewording may lose a body part, a
side, a number or a month, or add a link. Passages saved under another body part than the one asked about are left out. When the model writes text without asking the
documents, code asks them. A sum is worked out by code, and a sum on its own
shows the calculator's result. A greeting gets a fixed line. When nothing is found, the reply says "in this patient's documents".

### What the agent has today that the clinic chat must not use

The clinic chat is its own path through the agent, not the notes chat with a patient id. The N9 and N10 rows are built:

| Today | Problem in the clinic | Ticket |
| --- | --- | --- |
| The tool list includes notes, database and write tools | They are not wanted | N9 |
| The router can answer with `searchNotes` directly | That tool is not there | N9 |
| Saved facts are recalled for the user | One person's facts could enter a patient's answer | N9 |
| A search is forced only when the question says "my" or "I", or counts or ranks | "What did the MRI show?" could be answered with no search | N9 |
| Prompts and refusals say "your notes" and "your journal" | Staff ask about someone else | N10 |
| "Which one?" asks which injury you mean | Wrong wording for staff | N10 |
| The emergency warning speaks to the person asking | Staff ask about a patient, so there is none | N10 |
| The advice check reads "you" and "I" | Advice can be about "she", "he", "the patient" or use the patient's name | N10 |
| A model sorts questions as off-topic | Staff ask about someone else, so nothing is sorted out | N10 |

**Known limit: two parts and the chat.** A question in two parts that also leans on the chat ("it", "that one") is
asked in the model's words. If the model asks about one part only, that answer is the reply and no line says the other
part got none. Ask each part on its own.

**Known limit: "last", "how many" and "what treatments".** Search gives the model 5 pieces of text, not every PDF. A patient
with 8 injections across 8 PDFs may get 5 counted, or an older one named as the last. Until then, such an answer, and the
answer to each of the three general ready-made questions, says it covers only the passages found. The agent reads the [treatment timeline](#treatment-timeline) for these questions once
[#345](https://github.com/sabrahermassi/msk-injury-clinic-ai-agent/issues/345) is built.

## Static demo

A page for recruiters with no server or model: `cd web && npm run build:demo` writes it to `web/dist-demo/`
(`npm run demo` serves it while editing). It starts with the app's log in, already filled in, which checks nothing and is shown once in each browser. Then it opens
on the agent with a made-up doctor, four made-up patients and six
questions each. A pressed question replays the recorded events at the pace they were recorded, and opens the PDFs
beside the chat. The page says the answers were recorded. "Patient files" lists the
patient's PDFs to view. The ask box is shown switched off. Uploading, editing and every other page are left out.

Record again with `uv run --env-file .env.eval python -m app.clinic.record_demo`. Yuki's long record must be loaded first:
build it with `eval/clinic/make_scale_pdfs.py`, then `load_fake` and the worker. It runs the real agent and writes
the answers and the PDFs to `web/demo-public/`, and removes PDFs left there by an earlier run.

## Treatment timeline

Built after the agent. A list per patient of injections, therapies (shockwave, manual and exercise therapy), MRI and
X-ray scans, other treatments and visits, each linked to its PDF and page. It is read when the PDF is loaded and
saved in its own table, designed in its ticket
([#345](https://github.com/sabrahermassi/msk-injury-clinic-ai-agent/issues/345)).

## Fake data

Every clinic, person and value is made up. The medical details are invented too, and no clinician has checked them: they are
test data, not real medicine.

```bash
python3 eval/clinic/make_pdfs.py
python3 eval/clinic/make_long_pdf.py
uv run python eval/clinic/make_scale_pdfs.py
uv run python eval/clinic/maya.py
uv run python eval/clinic/check_answers.py
python3 eval/clinic/make_pdfs.py
uv run --env-file .env python -m app.clinic.load_fake
```

- The first builds the blank templates (`docs/clinic/templates/`) and each patient's PDFs (`eval/clinic/patients/`, not in git).
  It needs macOS with Google Chrome.
- The next two build the long records, and `maya.py` builds [Maya's PDFs](#a-patient-with-a-ten-year-history).
- Then `check_answers.py` checks that each known answer (`primary_golden.json`, `long_pdf_golden.json` and Maya's set) is on
  the page it names, and that the other listed pages exist.
- `make_pdfs.py` again takes the long records out, so they are not loaded: a golden run with them can't be compared with
  the baseline. To ask about them, see [one very long record](#one-very-long-record).
- The last adds the made-up patients and queues their PDFs for the worker. Each patient's id comes from their folder, and a
  PDF is found by its file name, so running it twice adds nothing. To load rebuilt PDFs, remove the patient first.
  Staff still have to be assigned to them (`app.clinic.manage assign`).

## Checking the golden set

The worker (the second command) never ends: run it in its own terminal, and start the last command when it has read every PDF.

```bash
uv run --env-file .env.eval python -m app.clinic.load_fake
uv run --env-file .env.eval python -m app.ask_notes.worker
uv run --env-file .env.eval python -m app.clinic.ask_eval
```

The last asks the clinic's golden set (`eval/clinic/primary_golden.json`) and the cases in
`app/clinic/tool_choice_cases.json`, three times. The numbers to compare with are in the [baseline](baseline.md), with the command for its search and latency tables.

The set has 75 questions. An unclear question passes when the agent asks which scan or operation is meant, or answers
for all of them. Word matching can pass a reversed answer to `differ-1`, so read that one with `--save-answers`.

| It reports | How code decides |
| --- | --- |
| Right page | The named page is cited. For a `known` question, any of the patient's pages with the same words counts, and so does a page listed under `also`. A question with two or more facts also needs a page listed under `second` and under each group in `further` |
| Page found | The search returned that page, or both pages of a two-fact question, cited or not |
| Right fact | The answer holds the question's required words (`must_say`) and none of its wrong ones (`wrong_fact`) |
| Real quote | Each quote is on its page in the PDF file itself |
| Not found, wrong refusals | Where the PDFs hold no answer, a refusal or a listed reply (`or_say`) passes; anywhere else a refusal is a miss |
| Another patient | A forbidden word, or a document that is not the patient's |
| Right tools, time, model calls, tokens | As the agent ran |

The result is the middle of the three runs, except leaks and bad quotes, where the worst run counts. It is saved in
`eval/clinic/results/` with the size, the models and the machine. `--runs 1` asks once, `--new-only` skips the
questions of the kind `known`, and `--save-answers` also saves the answers, to read the misses.

To see what a change did, compare a saved run with an earlier accepted one:

```bash
uv run python -m app.clinic.compare_runs eval/clinic/results/<accepted>.json eval/clinic/results/<new>.json
```

Both runs must have asked the same questions, from the same question files, the same number of times. It prints each number as better, same or worse, then time and model calls, names the questions that now fail, and exits with 1 if anything is worse.

A word check is strict and simple: a right answer in other words counts as a miss, so read the misses before judging.

### One very long record

Does search still find a fact in a record of 485 pages? `make_long_pdf.py` adds such a physiotherapy record to one
made-up patient (`nb-0021`), with one fact near the start, the middle and the end, and an older right elbow problem
to be mistaken for the left one in the other PDFs. Its questions are in `long_pdf_golden.json` with those of the
[other long records](#many-long-records-and-a-medium-patient), so build both, then load them and ask:

```bash
python3 eval/clinic/make_long_pdf.py
uv run python eval/clinic/make_scale_pdfs.py
uv run --env-file .env.eval python -m app.clinic.load_fake
uv run --env-file .env.eval python -m app.ask_notes.worker
uv run --env-file .env.eval python -m app.clinic.ask_eval --questions eval/clinic/long_pdf_golden.json --runs 1
```

While they are loaded, those patients' golden questions run against the long records too. Before a golden run that is
compared with the baseline, take them out again: rebuild the PDFs, remove each patient who had a long record
(`patients` shows the ids), and load again:

```bash
python3 eval/clinic/make_pdfs.py
uv run --env-file .env.eval python -m app.clinic.manage patients
uv run --env-file .env.eval python -m app.clinic.manage remove-patient <patient id>
uv run --env-file .env.eval python -m app.clinic.load_fake
uv run --env-file .env.eval python -m app.ask_notes.worker
```

One run each: the first three facts passed on the record without the right elbow problem, and five of the six left elbow
questions passed with it (the injection question was refused). Those runs were scored before the questions refused other
values. The seven harder questions were run once from a temporary file (`hard7.json`, results in
`clinic-20261230-200738.json`): five were right. The code then counted six, but `hard-4` also gave another day's symptom,
which it now refuses.

### Many long records and a medium patient

Two more scripts make the clinic larger. Both run after `make_pdfs.py`, make the same PDFs every time, and are loaded
with the same two commands as above.

```bash
uv run python eval/clinic/make_scale_pdfs.py
uv run python eval/clinic/make_medium_patient.py
```

- `make_scale_pdfs.py` adds 23 records of about 100, 250, 300 and 500 pages to randomly chosen patients, the two with one
  name among them, whose 63 questions are in `long_pdf_golden.json`. Each record is a
  pain-free exercise programme that ends before the patient's own records, so it cannot contradict them. Half of the
  records also give another value on a second date.
- `make_medium_patient.py` gives Sara 46 more PDFs (60 in all): two of about 400 and 500 pages and 44 of up to 50, all
  older wrist care. It adds no questions: Sara's golden questions show whether more PDFs hide the right page.
- `long_pdf_golden.json` holds 85 questions about the patients with long records: 29 easy, 28 medium, 15 hard (two facts in one
  question, or a fact behind other wording) and 13 very hard (both values of a changed fact, two dates, or something the record does not hold). Six ask about two
  patients' injury records, not the long ones. The
  levels are a judgement, not a measurement. A question with two facts needs a citation for each. An answer that also gives the
  other date's value fails. Word matching passes swapped answers to `hard-2`, so read that one with
  `--save-answers`.
- A golden run with these loaded is not comparable with the baseline. The 85 questions have not been run in their current form, and
  the golden questions have not been run with Sara's extra PDFs.

### A patient with a ten-year history

Maya Thornfield is a made-up patient with 100 PDFs about one hip, groin and back injury, 2016 to 2026: scans, operations,
injections, letters, prescriptions, blood tests and physio diaries of up to about 500 pages. Build them after
`make_pdfs.py`:

```bash
uv run python eval/clinic/maya.py
```

- The PDFs go to `eval/clinic/patients/maya/`. `load_fake` does not load her yet, so her questions cannot be asked.
- `eval/clinic/multi_document_patient_golden_set.json` holds 47 questions about searching across her PDFs: rare facts,
  repeated procedures, connections, order, change, listing, counting, conflicts, missing information, tiny details in
  the long diaries, facts spread over many documents, and the first, latest or one day's value. A question with
  several facts needs a citation for each. None has been run. The set is not locked in `tests/fixed_evals.sha256`.
- When documents are added for 500 or 1,000, they must not add or change an operation, scan, injection, medicine or blood
  test, or the counting and listing answers change.
- Pain, limits, medicines and operations come from dated tables in `maya.py`, and "earlier scans" from the scans
  themselves. A later document takes them from its own date; extend the tables before writing past December 2026.
- `tests/clinic/test_maya.py` checks that the documents agree with each other.

## Limits

A patient's PDFs have the clinic's limits; an account's own notes keep theirs.

| Limit | Own notes | Clinic | Counted for |
| --- | --- | --- | --- |
| Pages per PDF | 50 | 500 | One file |
| File size | 10 MB | 50 MB | One file |
| Uploads a day | 20 | 1,000 | One staff member |
| PDFs kept | 200 | 5,000 | The whole clinic |
| Total storage | 500 MB | 5 GB | The whole clinic |

The file check stops after 180 seconds and allows 220 MB of extra memory on Linux (your own PDFs: 5 seconds, 110 MB). The
whole file is held in memory while it is uploaded, in the TS API and in the AI service.

Measured on 500 pages of full text in a Linux container on an M4 Mac, reading only: 34 s and 34 MB of extra memory; with
50 MB of images in the file, 34 s and 61 MB. CI checks that 500 pages pass the clinic's limits.

Measured from upload to searchable, on an M4 Mac with `qwen3.5:4b` and `nomic-embed-text` (one run):

| Load | Time | Peak memory: worker, reading child |
| --- | --- | --- |
| 500 pages, 2 MB, 1,048 chunks | 70 s | 250 MB, 176 MB |
| 500 pages, 45.6 MB | 71 s | 272 MB, 201 MB |
| The 116 made-up PDFs, 781 pages | about 15 minutes | not measured |

In that run of the 116, three were refused because the model wrote the date day-first; all three read once that was accepted.

A saved PDF sent again is read again before the answer, so a 500-page one answers after about half a minute.

## Trade-offs

The owner column is compared [above](#the-main-choice-a-patient-owns-their-documents).

| Chosen | Rejected | Why | What it costs |
| --- | --- | --- | --- |
| Clinicians see assigned patients | All staff see everyone | Least access needed | Someone assigns patients |
| One clinic | Several clinics | The practice is the agent | A second clinic needs a new design |
| A chat that only reads | Saving notes or facts | Nothing to approve or mix between patients | Nothing is remembered about a patient |
| Today's search and agent loop | LlamaIndex, or LangGraph now | They work and are measured | LangGraph is practised later |
| PDFs with text | Scans (OCR) | Not what is being practised | A scan is refused |
| Agent first, timeline after | Timeline first | The agent is the priority | The known limit above |

## Open questions

- **Where the model runs in the live demo:** a free server or a free hosted model service. Decided with the demo
  ([#238](https://github.com/sabrahermassi/msk-injury-clinic-ai-agent/issues/238)). A hosted service would receive the made-up text.
- **One demo login is shared,** so all visitors share its question limit. Decided with the demo.
- **PDF reader:** keep today's or change it, after comparing them on the same made-up PDFs with tables.
- **Scale:** keyword search loads all of one patient's chunks into memory for each question. Measured before changed.
- **LangGraph:** a later rebuild of the agent loop only, compared on the same questions.

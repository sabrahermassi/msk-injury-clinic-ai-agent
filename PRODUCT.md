# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Two kinds of account. The clinic side is partly built: clinicians can manage a patient's PDFs and ask about them ([design](docs/clinic/README.md)).

- **Clinic staff (the main product).** A doctor or physiotherapist picks one of their patients, loads that patient's medical PDFs and asks about them. Nurses and other staff see no clinical documents. An admin assigns patients and reads no documents.
- **Your own notes (built).** A person tracking their own muscle and sports injuries with short notes and PDFs.

The clinic is made up: recruiters try it as a demo, and no real patient data is ever used.

## Product Purpose

MSK Query AI is an AI agent for clinicians over patients' medical PDFs; it also keeps your own notes. The main job is asking a question and getting an answer that can be trusted: every claim comes from the chosen person's saved PDFs or notes, with its source. When they don't say, the agent says it could not find that.

## Positioning

Answers carry citations checked word for word against the saved documents, the agent refuses instead of guessing, one patient's data never appears for another, and nothing is saved or changed without the user's approval.

## Operating Context

- Built: one patient list for the app, Patient files (upload and manage their PDFs) and asking about the patient on the Ask page. Planned: treatment timeline. The patient in view is always shown.
- Pages for your own notes: Your progress, New entry, Search, Ask, Doctor summary.
- New entry saves a note or a medical PDF; the fields read from it can be corrected.
- The doctor summary is printed or saved as PDF for a visit.
- Settings: your email, log out and delete your account.
- The app runs on local models and Postgres on the owner's machine. A static demo with recorded answers is built; it is not hosted yet, and the live demo is planned.

## Capabilities and Constraints

- The product is an "agent", never an "assistant".
- No medical advice, diagnosis or judging of lab values. An emergency check runs before any model.
- Notes and PDFs are treated as health data. A user sees only their own notes, a clinician only their assigned patients.
- Only free tools: no paid hosting or services.
- Open: where the model runs in the live demo.

## Brand Commitments

- Name: MSK Query AI.
- Copy is plain and calm, and a refusal says why and what to try next.

## Evidence on Hand

- Made-up notes for demos and evals. Real notes are never used in design work, screenshots or git.
- Measured agent results: `docs/agent/slo-performance.md`.
- No testimonials, customers or pricing exist; don't invent any.

## Product Principles

1. A source for every claim, or say it was not found.
2. Safety before cleverness.
3. The user confirms every change.
4. Never show a control with nothing behind it.

## Accessibility & Inclusion

WCAG 2.2 AA, with one exception the owner chose: field and button outlines are pale.

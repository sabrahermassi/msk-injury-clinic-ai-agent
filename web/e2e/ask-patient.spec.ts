import { expect, test } from "@playwright/test";
import { answerToday, openAsk } from "./first-page.ts";

// The API is answered here with made-up data: no Python, no database, no model.
const SARA = `pt_${"a".repeat(24)}`;
const QUOTE = "Mild disc bulges without clear nerve root compression.";
const ANSWER = "Mild disc bulges, with no clear nerve root compression.";
const events = [
  { type: "tool", tool: "askDocuments", arguments: { question: "MRI" }, result: "made up", status: "ran", seconds: 0.1 },
  {
    type: "done",
    answer: ANSWER,
    stop_reason: "answered",
    model_calls: 1,
    seconds: 0.2,
    pending: null,
    citations: [{ document_id: 3, chunk_id: 1, page: 2, section_title: null, title: "mri.pdf", doc_date: "2022-06-20", quote: QUOTE }],
  },
];

test("a clinician asks about a patient, and changing back starts empty", async ({ page }) => {
  const unexpected: string[] = [];
  await page.route("**/api/**", (route) => {
    unexpected.push(route.request().url());
    return route.abort();
  });
  await answerToday(page);
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role: "clinician" } }));
  await page.route("**/api/clinic/patients", (route) => route.fulfill({ json: { patients: [{ id: SARA, name: "Sara Example", born: "1988-02-03" }] } }));
  await page.route(`**/api/clinic/patients/${SARA}/agent/stream`, (route) =>
    route.fulfill({ contentType: "text/event-stream", body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("") }),
  );

  await openAsk(page);
  await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
  await expect(page.getByRole("heading", { name: "Ask about Sara Example, born Feb 3, 1988" })).toBeVisible();
  await page.getByRole("button", { name: /^Diagnosis/ }).click();
  // written, not sent
  await expect(page.getByPlaceholder("Ask a question").filter({ visible: true })).toHaveValue("What has been diagnosed?");
  await expect(page.locator(".answer")).toHaveCount(0);
  await page.getByPlaceholder("Ask a question").filter({ visible: true }).fill("What did the MRI conclude?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();

  await expect(page.locator(".answer").getByText(ANSWER)).toBeVisible();
  await expect(page.getByText("Not a medical professional.").filter({ visible: true })).toBeVisible();
  await expect(page.getByRole("list", { name: "What the agent did" })).toContainText("Read the documents");
  await expect(page.getByRole("link", { name: "Open PDF" })).toHaveAttribute("href", `/api/clinic/patients/${SARA}/documents/3/file#page=2`);

  await page.route(`**/api/clinic/patients/${SARA}/documents**`, (route) =>
    route.fulfill({ json: route.request().url().endsWith("/jobs") ? { jobs: [] } : { documents: [] } }),
  );
  await page.getByRole("button", { name: "Patient files" }).click();
  await expect(page.getByRole("heading", { name: "Documents for Sara Example, born Feb 3, 1988" })).toBeVisible();
  await page.getByRole("button", { name: "Ask AI agent" }).click();

  await page.getByLabel("Patient", { exact: true }).selectOption("");
  await expect(page.getByRole("heading", { name: /^Ask ?AI agent$/ })).toBeVisible();
  await expect(page.locator(".answer")).toHaveCount(0);
  expect(unexpected).toEqual([]);
});

test("your notes chat stays while you ask about a patient, and a failed patient list says so", async ({ page }) => {
  await answerToday(page);
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role: "clinician" } }));
  await page.route("**/api/clinic/patients", (route) => route.fulfill({ json: { patients: [{ id: SARA, name: "Sara Example", born: "1988-02-03" }] } }));
  await page.route("**/api/agent/stream", (route) =>
    route.fulfill({ contentType: "text/event-stream", body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("") }),
  );

  await openAsk(page);
  await page.getByPlaceholder("Ask a question").filter({ visible: true }).fill("My own question?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.locator(".answer").getByText(ANSWER)).toBeVisible();
  await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
  await expect(page.locator(".answer:visible")).toHaveCount(0);
  await page.getByLabel("Patient", { exact: true }).selectOption("");
  await expect(page.locator(".answer").getByText(ANSWER)).toBeVisible();

  await page.route("**/api/clinic/patients", (route) => route.fulfill({ status: 502, json: { error: "made up" } }));
  await page.getByRole("button", { name: "Your progress" }).click();
  await page.getByRole("navigation", { name: "Pages" }).getByRole("button", { name: /^Ask/ }).click();
  await expect(page.getByRole("alert").filter({ hasText: "patients" })).toBeVisible();
});

test("changing from one patient to another starts an empty chat with a new conversation", async ({ page }) => {
  const JONAS = `pt_${"b".repeat(24)}`;
  const conversations: string[] = [];
  await answerToday(page);
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role: "clinician" } }));
  await page.route("**/api/clinic/patients", (route) =>
    route.fulfill({
      json: {
        patients: [
          { id: SARA, name: "Sara Example", born: "1988-02-03" },
          { id: JONAS, name: "Jonas Example", born: null },
        ],
      },
    }),
  );
  await page.route("**/api/clinic/patients/*/agent/stream", (route) => {
    conversations.push(route.request().postDataJSON().conversation_id);
    return route.fulfill({ contentType: "text/event-stream", body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("") });
  });
  const ask = async () => {
    await page.getByPlaceholder("Ask a question").filter({ visible: true }).fill("What did the MRI conclude?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.locator(".answer:visible").getByText(ANSWER)).toBeVisible();
  };

  await openAsk(page);
  await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
  await ask();
  await page.getByLabel("Patient", { exact: true }).selectOption(JONAS);
  await expect(page.locator(".answer:visible")).toHaveCount(0);
  await ask();
  expect(new Set(conversations).size).toBe(2);
});

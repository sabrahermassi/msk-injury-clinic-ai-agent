import { expect, test, type Page } from "@playwright/test";
import { pdf } from "./pdf.ts";

// The static demo, on its own server, with a small made-up recording instead of the real one.
const QUESTION = "What did the lumbar MRI conclude?";
const done = {
  type: "done", answer: "Mild disc bulges.", stop_reason: "answered", model_calls: 1, seconds: 3, pending: null,
  citations: [{ document_id: 3, chunk_id: 1, page: 1, section_title: null, title: "mri.pdf", doc_date: "2022-06-20", quote: "Mild disc bulges." }],
};
const patient = {
  id: "sara", name: "Sara Sample", born: "1994-08-12",
  documents: [{ id: 3, title: "mri.pdf", doc_date: "2022-06-20", page_count: 1 }],
  answers: { [QUESTION]: [{ at: 0.1, event: done }] },
};

async function enter(page: Page) {
  await page.goto("http://127.0.0.1:5198/");
  await page.getByRole("button", { name: "Log in" }).click();
}

test("the demo's log in is filled in, locked and shown once", async ({ page }) => {
  await page.route("**/demo/recording.json", (route) => route.fulfill({ json: { patients: [patient] } }));
  await page.goto("http://127.0.0.1:5198/");
  await expect(page.getByLabel("Email")).toHaveAttribute("readonly", "");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("heading", { name: /^Ask about Sara Sample/ })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: /^Ask about Sara Sample/ })).toBeVisible();
  await page.getByRole("button", { name: "Log out" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Log in" })).toBeVisible();
});

test("the newest step stays in view while the agent works", async ({ page }) => {
  const pages = Array.from({ length: 30 }, (_, n) => ({ kind: "pdf", document_id: 3, page: n + 1, title: "mri.pdf", date: "2022-06-20" }));
  const events = [{ at: 0.1, event: { type: "model_call", n: 1, seconds: 0.1, tools: ["askDocuments"] } }, { at: 0.6, event: { type: "found", items: pages } }, { at: 60, event: done }];
  const long = { ...patient, answers: { [QUESTION]: events } };
  await page.route("**/demo/recording.json", (route) => route.fulfill({ json: { patients: [long] } }));
  await enter(page);
  await page.getByRole("button", { name: QUESTION }).click();
  const thread = page.locator(".thread:visible");
  await expect.poll(() => thread.evaluate((box) => box.scrollHeight - box.clientHeight)).toBeGreaterThan(200);
  await expect.poll(() => thread.evaluate((box) => box.scrollHeight - box.scrollTop - box.clientHeight)).toBeLessThan(40);
});

test("the demo opens on the questions, replays an answer and never calls a server", async ({ page }) => {
  const calls: string[] = [];
  await page.route("**/api/**", (route) => {
    calls.push(route.request().url());
    return route.abort();
  });
  const other = { ...patient, id: "david", name: "David Berg", born: "1983-04-18" };
  await page.route("**/demo/recording.json", (route) => route.fulfill({ json: { patients: [patient, other] } }));
  await page.route("**/demo/files/3.pdf", (route) => route.fulfill({ contentType: "application/pdf", body: pdf(["Mild disc bulges."]) }));
  await enter(page);

  await page.getByRole("combobox", { name: "Patient", exact: true }).selectOption("david");
  await expect(page.getByRole("heading", { name: "Ask about David Berg" })).toBeVisible();
  await page.getByRole("combobox", { name: "Patient", exact: true }).selectOption("sara");
  await expect(page.getByRole("heading", { name: /^Ask about Sara Sample/ })).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Patient records" })).toHaveCount(0);
  await expect(page.getByRole("searchbox")).toBeDisabled(); // shown, but the answers are recorded
  await page.getByRole("button", { name: QUESTION }).click();
  await expect(page.locator(".answer").getByText("Mild disc bulges.")).toBeVisible();
  await expect(page.getByRole("img", { name: "mri.pdf, page 1" })).toBeVisible();
  await page.getByLabel("More").click();
  await expect(page.getByRole("link", { name: "Download" })).toHaveAttribute("href", "/demo/files/3.pdf");
  await page.getByLabel("More").click();
  await page.getByRole("combobox", { name: "Zoom" }).selectOption("1.5");
  await expect(page.getByRole("combobox", { name: "Zoom" })).toHaveValue("1.5");
  await page.getByRole("button", { name: "Patient files", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Documents" })).toBeVisible();
  await page.getByRole("button", { name: /^View / }).first().click();
  await expect(page.getByRole("complementary", { name: "Patient records" }).getByRole("button", { name: "Close the document" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add PDFs" })).toHaveCount(0);
  await page.getByRole("button", { name: "More about mri" }).click();
  await expect(page.getByRole("button", { name: "Edit details" })).toHaveCount(0);
  await page.getByRole("button", { name: "Ask AI agent" }).click();
  await expect(page.locator(".answer").getByText("Mild disc bulges.")).toBeVisible();
  await page.getByRole("button", { name: "Hide the menu" }).click();
  await expect(page.getByRole("navigation", { name: "Pages" })).toBeHidden();
  await page.getByRole("button", { name: "Show the menu" }).click();
  await expect(page.getByRole("navigation", { name: "Pages" })).toBeVisible();
  expect(calls).toEqual([]);
});

test("on a phone the menu opens, and a second question ends the first", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const slow = { ...patient, answers: { [QUESTION]: [{ at: 60, event: done }], "What was Sara's HbA1c?": [{ at: 0.1, event: done }] } };
  await page.route("**/demo/recording.json", (route) => route.fulfill({ json: { patients: [slow] } }));
  await enter(page);
  await page.getByRole("button", { name: QUESTION }).click();
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await page.getByRole("combobox", { name: "Quick questions" }).selectOption("What was Sara's HbA1c?");
  await expect(page.getByText("Stopped.")).toBeVisible();
  await expect(page.locator(".answer").getByText("Mild disc bulges.")).toBeVisible();
  await page.getByRole("button", { name: "Menu" }).click();
  await page.getByRole("button", { name: "Patient files", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Documents" })).toBeVisible();
});


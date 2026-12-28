import { expect, test, type Page } from "@playwright/test";
import { answerToday } from "./first-page.ts";

// The API is answered here with made-up data: no Python, no database, no worker.
type State = "waiting" | "running" | "done" | "failed";
const job = (id: number, title: string, state: State, message: string | null = null, tries = 0) =>
  ({ id, title, state, message, tries, chunks: state === "done" ? 4 : null, blank_pages: [] });

async function openUpload(page: Page, jobs: () => object[]) {
  await page.route("**/api/**", (route) => route.abort());
  await answerToday(page);
  await page.route("**/api/documents", (route) =>
    route.request().method() === "GET"
      ? route.fulfill({ json: { documents: [] } })
      : route.fulfill({ status: 202, json: { job_id: 1 } }),
  );
  await page.route("**/api/documents/jobs", (route) => route.fulfill({ json: { jobs: jobs() } }));
  await page.goto("/");
  await page.getByRole("button", { name: "New entry" }).click();
  await page.getByRole("button", { name: "Upload a PDF" }).click();
}

const choose = (page: Page) =>
  page.locator(".file-input").setInputFiles({ name: "made-up.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF") });

test("an upload shows Waiting, then Reading, then Saved", async ({ page }) => {
  let state: State = "waiting";
  let queued = false;
  await openUpload(page, () => (queued ? [job(1, "made-up.pdf", state)] : []));
  page.on("request", (request) => (queued ||= request.method() === "POST"));
  await choose(page);

  const row = page.locator(".upload-status li");
  await expect(row).toContainText("Waiting");
  state = "running";
  await expect(row).toContainText("Reading");
  state = "done";
  await expect(row).toContainText("4 sections made searchable.");
  await expect(row).toHaveCount(1);
});

test("jobs are shown again after a reload, and a refused one says why", async ({ page }) => {
  await openUpload(page, () => [job(2, "scan.pdf", "failed", "Made-up reason."), job(1, "made-up.pdf", "running")]);
  await expect(page.locator(".upload-status li")).toHaveText([/scan\.pdfNot savedMade-up reason\./, /made-up\.pdfReading/]);
});

test("a job waiting to try again says so, and is asked about until it is saved", async ({ page }) => {
  let state: State = "waiting";
  await openUpload(page, () => [job(1, "made-up.pdf", state, null, 1)]);
  const row = page.locator(".upload-status li");
  await expect(row).toHaveText("made-up.pdfWaiting to try again");
  state = "done";
  await expect(row).toContainText("4 sections made searchable.");
});

test("a watched job that is no longer listed is not called refused", async ({ page }) => {
  let listed = true;
  await openUpload(page, () => (listed ? [job(1, "made-up.pdf", "waiting")] : []));
  const row = page.locator(".upload-status li");
  await expect(row).toContainText("Waiting");
  listed = false;
  await expect(row).toContainText("Check your documents");
  await expect(row).toContainText("Look in your saved documents before uploading it again.");
});

test("a job already done at the first check refreshes the saved documents", async ({ page }) => {
  let asks = 0;
  page.on("request", (request) => (asks += Number(request.method() === "GET" && request.url().endsWith("/api/documents"))));
  await openUpload(page, () => [job(1, "made-up.pdf", "done")]);
  await expect(page.locator(".upload-status li")).toContainText("Saved");
  await expect.poll(() => asks).toBeGreaterThan(1);
});

test("a failed first check of the uploads is said", async ({ page }) => {
  await openUpload(page, () => []);
  await page.route("**/api/documents/jobs", (route) => route.abort());
  await page.reload();
  await page.getByRole("button", { name: "New entry" }).click();
  await page.getByRole("button", { name: "Upload a PDF" }).click();
  await expect(page.getByRole("alert")).toContainText("Could not check on your uploads.");
});

import { expect, test, type Page } from "@playwright/test";
import { answerToday } from "./first-page.ts";

// The API is answered here with made-up data: no Python, no database, no worker.
// One name for two people, as in the made-up clinic.
const patients = [
  { id: "p-a", name: "Example Patient", born: "1979-05-27" },
  { id: "p-b", name: "Example Patient", born: "1996-11-09" },
];

async function open(page: Page, role: string | null, assigned = patients) {
  await page.route("**/api/**", (route) => route.abort());
  await answerToday(page);
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role } }));
  await page.route("**/api/clinic/patients", (route) => route.fulfill({ json: { patients: assigned } }));
  for (const { id } of patients) {
    await page.route(`**/api/clinic/patients/${id}/documents`, (route) =>
      route.request().method() === "GET"
        ? route.fulfill({ json: { documents: [] } })
        : route.fulfill({ status: 202, json: { job_id: 1 } }),
    );
    await page.route(`**/api/clinic/patients/${id}/documents/jobs`, (route) => route.fulfill({ json: { jobs: [] } }));
  }
  await page.goto("/");
}

const pick = (page: Page, id: string) => page.getByRole("combobox", { name: "Patient" }).selectOption(id);

for (const role of [null, "staff", "admin"]) {
  test(`an account with the role ${role} sees no patient files`, async ({ page }) => {
    await open(page, role);
    await expect(page.getByRole("button", { name: "Ask your journal" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Patient files" })).toHaveCount(0);
  });
}

test("a clinician sees patient files and the journal pages", async ({ page }) => {
  await open(page, "clinician");
  await expect(page.getByRole("button", { name: "Ask your journal" })).toBeVisible();
  await page.getByRole("button", { name: "Patient files" }).click();
  await pick(page, "p-a");
  await expect(page.getByRole("heading", { name: "Documents for Example Patient, born May 27, 1979" })).toBeVisible();
  await expect(page.getByText("For Example Patient, born May 27, 1979 · up to")).toBeVisible();
  await expect(page.locator("option", { hasText: "born Nov 9, 1996" })).toHaveCount(1);
  await expect(page.getByText("up to 50 MB and 500 pages each")).toBeVisible();
});

test("a clinician with no patient is told what to do", async ({ page }) => {
  await open(page, "clinician", []);
  await page.getByRole("button", { name: "Patient files" }).click();
  await expect(page.getByText("No patients are assigned to you yet.")).toBeVisible();
});

test("a patient list that fails to load can be asked for again", async ({ page }) => {
  await open(page, "clinician");
  let broken = true;
  await page.route("**/api/clinic/patients", (route) =>
    broken ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: { patients } }),
  );
  await page.getByRole("button", { name: "Patient files" }).click();
  await expect(page.getByRole("alert")).toContainText("Could not load your patients");
  broken = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("combobox", { name: "Patient" })).toBeVisible();
});

test("opening, correcting and deleting a PDF use the chosen patient's address", async ({ page }) => {
  await open(page, "clinician");
  const base = "/api/clinic/patients/p-a/documents";
  const saved = {
    id: 7, title: "made-up.pdf", page_count: 2, doc_date: null, doctor: null, clinic: null,
    diagnosis: null, medications: null, follow_ups: null, body_part: null, doc_type: null,
  };
  const changes: string[] = [];
  await page.route(`**${base}`, (route) => route.fulfill({ json: { documents: [saved] } }));
  await page.route(`**${base}/7**`, (route) => {
    changes.push(`${route.request().method()} ${new URL(route.request().url()).pathname}`);
    return route.fulfill({ json: { ...saved, doctor: "Dr. Made-up" } });
  });
  await page.getByRole("button", { name: "Patient files" }).click();
  await pick(page, "p-a");
  await expect(page.getByRole("link", { name: "Open PDF" })).toHaveAttribute("href", `${base}/7/file`);
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByLabel("Doctor").fill("Dr. Made-up");
  await page.getByRole("button", { name: "Save fixes" }).click();
  await expect(page.getByRole("definition").filter({ hasText: "Dr. Made-up" })).toBeVisible();
  await page.getByRole("button", { name: "Delete this PDF" }).click();
  await page.getByRole("button", { name: "Yes, delete" }).click();
  await expect(page.getByText("No documents yet.")).toBeVisible();
  expect(changes).toEqual([`PUT ${base}/7/fields`, `DELETE ${base}/7`]);
});

test("a delete refused because access was removed keeps the PDF on the page", async ({ page }) => {
  await open(page, "clinician");
  const base = "/api/clinic/patients/p-a/documents";
  const saved = {
    id: 7, title: "made-up.pdf", page_count: 2, doc_date: null, doctor: null, clinic: null,
    diagnosis: null, medications: null, follow_ups: null, body_part: null, doc_type: null,
  };
  await page.route(`**${base}`, (route) => route.fulfill({ json: { documents: [saved] } }));
  await page.route(`**${base}/7`, (route) => route.fulfill({ status: 404, json: { error: "Patient not found.", code: "no_patient" } }));
  await page.getByRole("button", { name: "Patient files" }).click();
  await pick(page, "p-a");
  await page.getByRole("button", { name: "Delete this PDF" }).click();
  await page.getByRole("button", { name: "Yes, delete" }).click();
  await expect(page.getByRole("alert")).toContainText("nothing was deleted");
  await expect(page.getByRole("heading", { name: "made-up.pdf" })).toBeVisible();
});

test("switching patient leaves each upload with its own patient", async ({ page }) => {
  await open(page, "clinician");
  const posted: string[] = [];
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  // The first file is held, so the switch happens while the second still waits to be sent.
  await page.route("**/api/clinic/patients/p-a/documents", async (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: { documents: [] } });
    posted.push(route.request().url());
    if (posted.length === 1) await held;
    return route.fulfill({ status: 202, json: { job_id: posted.length } });
  });
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes("/p-b/")) posted.push(request.url());
  });
  await page.getByRole("button", { name: "Patient files" }).click();
  await pick(page, "p-a");
  const file = (name: string) => ({ name, mimeType: "application/pdf", buffer: Buffer.from("%PDF") });
  await page.locator(".file-input").setInputFiles([file("one.pdf"), file("two.pdf")]);
  await pick(page, "p-b");
  await expect(page.locator(".upload-status:visible")).toHaveCount(0);
  release();
  await expect.poll(() => posted.length).toBe(2);
  expect(posted.every((url) => url.includes("/p-a/"))).toBe(true);
});

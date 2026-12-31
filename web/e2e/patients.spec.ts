import { writeFileSync } from "node:fs";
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
// A pick opens Ask; the files are one click further.
async function pickFiles(page: Page, id: string) {
  await pick(page, id);
  await page.getByRole("button", { name: "Patient files" }).click();
  await page.getByRole("button", { name: "Add PDFs" }).click();
}

for (const role of [null, "staff", "admin"]) {
  test(`an account with the role ${role} sees no patient files`, async ({ page }) => {
    await open(page, role);
    await expect(page.getByRole("navigation", { name: "Pages" }).getByRole("button", { name: /^Ask/ })).toBeVisible();
    await expect(page.getByRole("button", { name: "Patient files" })).toHaveCount(0);
  });
}

test("a clinician sees patient files and the notes pages", async ({ page }) => {
  await open(page, "clinician");
  await expect(page.getByRole("navigation", { name: "Pages" }).getByRole("button", { name: /^Ask/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Patient files" })).toHaveCount(0); // your notes: their pages only
  await pickFiles(page, "p-a");
  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();
  await expect(page.locator("option", { hasText: "born Nov 9, 1996" })).toHaveCount(1);
  await expect(page.getByText("up to 50 MB and 500 pages")).toBeVisible();
  await expect(page.getByRole("button", { name: "Ask AI agent" })).toBeVisible();
  for (const name of ["New entry", "Your progress", "Search", "Doctor summary"]) {
    await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0);
  }
  await pick(page, "");
  await expect(page.getByRole("button", { name: "Your progress" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("button", { name: "Patient files" })).toHaveCount(0);
});

test("a clinician with no patient is told what to do", async ({ page }) => {
  await open(page, "clinician", []);
  await expect(page.getByText("No patients are assigned to you yet.")).toBeVisible();
});

test("a patient list that fails to load can be asked for again", async ({ page }) => {
  await open(page, "clinician");
  let broken = true;
  await page.route("**/api/clinic/patients", (route) =>
    broken ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: { patients } }),
  );
  await page.getByRole("navigation", { name: "Pages" }).getByRole("button", { name: /^Ask/ }).click();
  await expect(page.getByRole("alert")).toContainText("Could not load your patients");
  broken = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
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
    const method = route.request().method();
    if (method !== "GET") changes.push(`${method} ${new URL(route.request().url()).pathname}`); // Ask reads the file
    return route.fulfill({ json: { ...saved, doctor: "Dr. Made-up" } });
  });
  await pickFiles(page, "p-a");
  const asked = page.waitForRequest((request) => new URL(request.url()).pathname === `${base}/7/file`); // this patient's PDF
  await page.getByRole("button", { name: /^View / }).click();
  await asked;
  await page.getByRole("button", { name: "Close the document" }).click();
  await page.getByRole("button", { name: "More about Made up" }).click();
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByLabel("Doctor").fill("Dr. Made-up");
  await page.getByRole("button", { name: "More about Made up" }).click(); // closed and opened: what was typed stays
  await expect(page.getByLabel("Doctor")).toBeHidden();
  await page.getByRole("button", { name: "More about Made up" }).click();
  await expect(page.getByLabel("Doctor")).toHaveValue("Dr. Made-up");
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
  await pickFiles(page, "p-a");
  await page.getByRole("button", { name: "More about Made up" }).click();
  await page.getByRole("button", { name: "Delete this PDF" }).click();
  await page.getByRole("button", { name: "Yes, delete" }).click();
  await expect(page.getByRole("alert")).toContainText("nothing was deleted");
  await expect(page.getByRole("heading", { name: "Made up" })).toBeVisible();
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
  await pickFiles(page, "p-a");
  const file = (name: string) => ({ name, mimeType: "application/pdf", buffer: Buffer.from("%PDF") });
  await page.locator(".file-input").setInputFiles([file("one.pdf"), file("two.pdf")]);
  expect(posted).toEqual([]); // chosen files wait for Start upload
  await page.getByRole("button", { name: "Start upload" }).click();
  await pick(page, "p-b");
  await expect(page.locator(".upload-status:visible")).toHaveCount(0);
  release();
  await expect.poll(() => posted.length).toBe(2);
  expect(posted.every((url) => url.includes("/p-a/"))).toBe(true);
});

test("the bar on top counts the patient's PDFs, also after a delete", async ({ page }) => {
  await open(page, "clinician");
  const doc = (id: number, title: string, page_count: number) => ({
    id, title, page_count, doc_date: "2026-04-02", doctor: null, clinic: null, diagnosis: null, medications: null, follow_ups: null,
    body_part: "Knee", doc_type: "letter",
  });
  let documents = [doc(1, "old.pdf", 2), doc(2, "new.pdf", 3)];
  await page.route("**/api/clinic/patients/p-a/documents", (route) => route.fulfill({ json: { documents } }));
  await page.route("**/api/clinic/patients/p-a/documents/1", (route) => {
    documents = documents.slice(1);
    return route.fulfill({ json: {} });
  });
  await pickFiles(page, "p-a");
  const bar = page.locator(".patient-bar");
  await expect(bar).toContainText("Documents2Pages5");
  const card = page.locator(".doc-card:visible").first();
  await card.getByRole("button", { name: /^More about/ }).click();
  await card.getByRole("button", { name: "Edit details" }).click();
  await expect(card.getByRole("textbox", { name: "Body region" })).toBeVisible();
  await card.getByRole("button", { name: "Delete this PDF" }).click();
  await page.getByRole("button", { name: "Yes, delete" }).click();
  await expect(bar).toContainText("Documents1Pages3");
});

test("a file that is not a PDF is left out, and a chosen one can be taken out again", async ({ page }) => {
  await open(page, "clinician");
  await pickFiles(page, "p-a");
  const file = (name: string, mimeType: string) => ({ name, mimeType, buffer: Buffer.from("%PDF") });
  await page.locator(".file-input").setInputFiles([file("one.pdf", "application/pdf"), file("notes.txt", "text/plain")]);
  await expect(page.getByRole("alert")).toContainText("it is not a PDF");
  await page.getByRole("button", { name: "Remove one.pdf" }).click();
  await expect(page.getByRole("button", { name: "Start upload" })).toHaveCount(0);
});

test("a PDF dropped on the files screen waits there to be uploaded", async ({ page }) => {
  await open(page, "clinician");
  await pickFiles(page, "p-a");
  const data = await page.evaluateHandle(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(["%PDF"], "dropped.pdf", { type: "application/pdf" }));
    return transfer;
  });
  await page.getByRole("heading", { name: "Add documents" }).dispatchEvent("drop", { dataTransfer: data });
  await expect(page.getByRole("button", { name: "Remove dropped.pdf" })).toBeVisible();
});

test("a picked patient opens on Ask, and chosen files are counted on the menu until uploaded", async ({ page }) => {
  await open(page, "clinician");
  await pick(page, "p-a");
  await expect(page.getByRole("heading", { name: /^Ask about Example Patient/ })).toBeVisible();
  await page.getByRole("button", { name: "Add documents" }).click(); // none yet
  await page.locator(".file-input").setInputFiles({ name: "one.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF") });
  await page.getByRole("button", { name: /^Ask AI agent/ }).click();
  await expect(page.locator(".nav-count")).toContainText("1 files waiting to be uploaded");
  await expect(page.getByRole("button", { name: /^Diagnosis/ })).toHaveCount(0);
});

test("records that fail to load can be asked for again", async ({ page }) => {
  await open(page, "clinician");
  let broken = true;
  await page.route("**/api/clinic/patients/p-a/documents", (route) =>
    broken ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: { documents: [] } }),
  );
  await pick(page, "p-a");
  const records = page.getByRole("complementary", { name: "Patient records" });
  await expect(records.getByRole("alert")).toBeVisible();
  broken = false;
  await records.getByRole("button", { name: "Try again" }).click();
  await expect(records.getByText("No documents yet.")).toBeVisible();
});

test("two PDFs that only look alike both wait, and the count stays on its menu row on a phone", async ({ page }, testInfo) => {
  await open(page, "clinician");
  await pickFiles(page, "p-a");
  // one file picked twice: the same name, size and time
  const twin = testInfo.outputPath("report.pdf");
  writeFileSync(twin, "%PDF");
  await page.locator(".file-input").setInputFiles(twin);
  await page.locator(".file-input").setInputFiles(twin);
  await expect(page.getByRole("button", { name: "Remove report.pdf" })).toHaveCount(2);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  const row = (await page.getByRole("button", { name: /Patient files$/ }).boundingBox())!;
  const count = (await page.locator(".nav-count").boundingBox())!;
  expect(count.y).toBeGreaterThanOrEqual(row.y);
  expect(count.y + count.height).toBeLessThanOrEqual(row.y + row.height);
});

test("a PDF is listed under a readable name, and its row opens what was read from it", async ({ page }) => {
  await open(page, "clinician");
  const saved = {
    id: 7, title: "2023-01-18-mri-right-knee.pdf", page_count: 1, doc_date: "2023-01-18", doctor: null, clinic: null,
    diagnosis: "made-up sprain", medications: null, follow_ups: null, body_part: "Knee", doc_type: "report",
  };
  await page.route("**/api/clinic/patients/p-a/documents", (route) => route.fulfill({ json: { documents: [saved] } }));
  await pickFiles(page, "p-a");
  await expect(page.getByRole("heading", { name: "MRI right knee" })).toBeVisible();
  await expect(page.getByText("made-up sprain")).toBeHidden();
  await page.getByRole("listitem").getByText("1 page", { exact: true }).click();
  await expect(page.getByText("made-up sprain")).toBeVisible();
  await expect(page.getByText(saved.title)).toBeVisible();
});

test("deleting the last PDF of the picked year brings the whole list back", async ({ page }) => {
  await open(page, "clinician");
  const made = (id: number, doc_date: string | null) => ({
    id, title: `made-up-${id}.pdf`, page_count: 1, doc_date, doctor: null, clinic: null,
    diagnosis: null, medications: null, follow_ups: null, body_part: null, doc_type: null,
  });
  const base = "/api/clinic/patients/p-a/documents";
  await page.route(`**${base}`, (route) => route.fulfill({ json: { documents: [made(1, "2022-03-02"), made(2, "2023-04-05"), made(3, null)] } }));
  await page.route(`**${base}/1`, (route) => route.fulfill({ status: 204 }));
  await pickFiles(page, "p-a");
  const year = page.getByRole("combobox", { name: "Year" });
  await expect(year.locator("option")).toHaveText(["All years", "2023", "2022", "No date"]);
  await year.selectOption("2022");
  await page.getByRole("button", { name: /^More about/ }).click();
  await page.getByRole("button", { name: "Delete this PDF" }).click();
  await page.getByRole("button", { name: "Yes, delete" }).click();
  await expect(page.getByRole("heading", { name: "Made up 2" })).toBeVisible();
  await expect(year).toHaveValue("");
});

test("the keyboard focus follows the PDF window, and Escape closes its menu before the window", async ({ page }) => {
  await open(page, "clinician");
  const saved = {
    id: 7, title: "made-up.pdf", page_count: 1, doc_date: null, doctor: null, clinic: null,
    diagnosis: null, medications: null, follow_ups: null, body_part: null, doc_type: null,
  };
  await page.route("**/api/clinic/patients/p-a/documents", (route) => route.fulfill({ json: { documents: [saved] } }));
  await pickFiles(page, "p-a");
  const view = page.getByRole("button", { name: /^View / });
  const window = page.getByRole("complementary", { name: "Patient records" });
  const download = page.getByRole("link", { name: "Download" });

  await view.click();
  await expect(window).toBeFocused();
  await window.getByLabel("More").click();
  await page.keyboard.press("Escape");
  await expect(download).toBeHidden();
  await expect(window).toBeVisible();
  await window.getByLabel("More").click();
  await window.getByRole("heading", { name: "Patient records" }).click();
  await expect(download).toBeHidden();
  await window.press("Escape");
  await expect(window).toHaveCount(0);
  await expect(view).toBeFocused();

  // over the whole screen, Tab must not reach what is hidden behind it
  await page.setViewportSize({ width: 800, height: 700 });
  await view.click();
  await expect(window).toBeFocused();
  const inside = () => window.evaluate((box) => box.contains(document.activeElement));
  for (const key of ["Shift+Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Tab"]) {
    await page.keyboard.press(key);
    expect(await inside()).toBe(true);
  }
});

test("the list's top row counts the files, a long list of regions is cut short, and the bar names the longest PDF", async ({ page }) => {
  await open(page, "clinician");
  const file = { doc_date: "2024-01-05", doctor: null, status: "ready", created_at: "2024-01-05T00:00:00Z" };
  const documents = [
    { ...file, id: 1, title: "a.pdf", page_count: 1, body_part: "hip, knee, neck, ankle, wrist" },
  ];
  await page.route("**/api/clinic/patients/p-a/documents", (route) => route.fulfill({ json: { documents } }));
  await pick(page, "p-a");
  await page.getByRole("button", { name: "Patient files" }).click();
  await expect(page.locator(".list-count")).toHaveText("1");
  await expect(page.locator(".patient-bar")).toContainText("Longest PDF1 page");
  await expect(page.locator(".doc-row .region")).toHaveText(["hip", "knee", "neck", "+2"]);
  await page.getByRole("button", { name: "More about A" }).click();
  await expect(page.getByRole("button", { name: "More about A" })).toHaveAttribute("aria-expanded", "true");
});

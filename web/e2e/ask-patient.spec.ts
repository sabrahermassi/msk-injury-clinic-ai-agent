import { readdirSync, readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { DEMO_QUESTIONS } from "../src/clinic/demoQuestions.ts";
import { answerToday, openAsk } from "./first-page.ts";
import { pdf, scannedPdf } from "./pdf.ts";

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

  await page.route(`**/api/clinic/patients/${SARA}/documents`, (route) => route.fulfill({ json: { documents: [{ id: 3, title: "mri.pdf", doc_date: "2022-06-20", page_count: 2 }] } }));
  await page.route(`**/api/clinic/patients/${SARA}/documents/3/file`, (route) => route.fulfill({ contentType: "application/pdf", body: pdf(["First page.", QUOTE]) }));

  await openAsk(page);
  await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
  await expect(page.getByRole("heading", { name: "Ask about Sara Example" })).toBeVisible();
  await page.getByRole("button", { name: /^Diagnosis/ }).click();
  // written, not sent
  await expect(page.getByPlaceholder("Ask a question").filter({ visible: true })).toHaveValue("What has been diagnosed?");
  await expect(page.locator(".answer")).toHaveCount(0);
  await page.getByPlaceholder("Ask a question").filter({ visible: true }).fill("What did the MRI conclude?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();

  await expect(page.locator(".answer").getByText(ANSWER)).toBeVisible();
  await expect(page.getByText("Not a medical professional.").filter({ visible: true })).toBeVisible();
  // the steps are in the chat, open, with the agent's answer
  await expect(page.getByRole("region", { name: "Agent steps" }).getByRole("list", { name: "What the agent did" })).toContainText("Read the documents");
  // the records jump to the quoted page, drawn from the file, with the quote marked on it
  await expect(page.getByRole("img", { name: "mri.pdf, page 2" })).toBeInViewport();
  await expect(page.locator(".record-mark")).not.toHaveCount(0);
  await page.getByLabel("More").click();
  await expect(page.getByRole("link", { name: "Download" })).toHaveAttribute("download", "mri.pdf");
  await expect(page.getByRole("link", { name: "Open PDF" })).toHaveAttribute("href", `/api/clinic/patients/${SARA}/documents/3/file#page=2`);

  await page.route(`**/api/clinic/patients/${SARA}/documents**`, (route) =>
    route.fulfill({ json: route.request().url().endsWith("/jobs") ? { jobs: [] } : { documents: [] } }),
  );
  await page.getByRole("button", { name: "Patient files" }).click();
  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();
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

for (const [name, onPage, check] of [
  ["a quote low on its page is scrolled into view", QUOTE, ".record-mark"],
  ["a quote that is not on the page is shown above it", "Something else.", ".record-quote"],
] as const) {
  test(name, async ({ page }) => {
    await answerToday(page);
    await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role: "clinician" } }));
    await page.route("**/api/clinic/patients", (route) => route.fulfill({ json: { patients: [{ id: SARA, name: "Sara Example", born: "1988-02-03" }] } }));
    await page.route(`**/api/clinic/patients/${SARA}/agent/stream`, (route) =>
      route.fulfill({ contentType: "text/event-stream", body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("") }),
    );
    await page.route(`**/api/clinic/patients/${SARA}/documents`, (route) => route.fulfill({ json: { documents: [{ id: 3, title: "mri.pdf", doc_date: "2022-06-20", page_count: 2 }] } }));
    await page.route(`**/api/clinic/patients/${SARA}/documents/3/file`, (route) => route.fulfill({ contentType: "application/pdf", body: pdf(["First page.", onPage], 60) }));
    await openAsk(page);
    await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
    await page.getByPlaceholder("Ask a question").filter({ visible: true }).fill("What did the MRI conclude?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.locator(check).first()).toBeInViewport();
  });
}

// Sara, her PDF, and one answer for each question in turn, citing the given quotes.
async function askSara(page: Page, file: Buffer, pageCount: number, answers: { page: number; quote: string }[][]) {
  await answerToday(page);
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role: "clinician" } }));
  await page.route("**/api/clinic/patients", (route) => route.fulfill({ json: { patients: [{ id: SARA, name: "Sara Example", born: "1988-02-03" }] } }));
  let asked = 0;
  await page.route(`**/api/clinic/patients/${SARA}/agent/stream`, (route) => {
    const citations = answers[asked++].map((cited, i) => ({ document_id: 3, chunk_id: i + 1, section_title: null, title: "mri.pdf", doc_date: "2022-06-20", ...cited }));
    const done = { ...events[1], citations };
    return route.fulfill({ contentType: "text/event-stream", body: `data: ${JSON.stringify(done)}\n\n` });
  });
  await page.route(`**/api/clinic/patients/${SARA}/documents`, (route) => route.fulfill({ json: { documents: [{ id: 3, title: "mri.pdf", doc_date: "2022-06-20", page_count: pageCount }] } }));
  await page.route(`**/api/clinic/patients/${SARA}/documents/3/file`, (route) => route.fulfill({ contentType: "application/pdf", body: file }));
  await openAsk(page);
  await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
}

async function ask(page: Page, question: string) {
  await page.getByPlaceholder("Ask a question").filter({ visible: true }).fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
}

test("a source under an earlier answer shows that answer's page", async ({ page }) => {
  await askSara(page, pdf(["First words.", "Second words."]), 2, [[{ page: 1, quote: "First words." }], [{ page: 2, quote: "Second words." }]]);
  await ask(page, "One?");
  await expect(page.locator("#record-3-1 .record-mark")).not.toHaveCount(0);
  await ask(page, "Two?");
  await expect(page.locator("#record-3-2 .record-mark")).not.toHaveCount(0);
  await expect(page.locator("#record-3-1 .record-mark")).not.toBeInViewport();
  await page.locator("button.use", { hasText: "First words." }).click();
  await expect(page.locator("#record-3-1 .record-mark")).toBeInViewport();
  await expect(page.locator("#record-3-2 .record-mark")).toHaveCount(0);
});

test("Patient files opens its own window on a PDF while the agent's one is still on the page", async ({ page }) => {
  await askSara(page, pdf(["First words.", "Second words."]), 2, [[{ page: 1, quote: "First words." }]]);
  await ask(page, "One?");
  await expect(page.locator(".record-mark")).not.toHaveCount(0);
  await page.route(`**/api/clinic/patients/${SARA}/documents/jobs`, (route) => route.fulfill({ json: { jobs: [] } }));
  await page.getByRole("button", { name: "Patient files" }).click();
  await page.getByRole("button", { name: /^View / }).click();
  const files = page.getByRole("complementary", { name: "Patient records" }).filter({ visible: true });
  await files.getByRole("button", { name: "Next page" }).click();
  await expect(files.getByRole("img", { name: "mri.pdf, page 2" })).toBeInViewport();
});

test("a second quote on the same page is scrolled into view", async ({ page }) => {
  const lines = [{ text: "Words at the top.", y: 800 }, { text: "Words at the bottom.", y: 40 }];
  await askSara(page, pdf([lines]), 1, [[{ page: 1, quote: "Words at the top." }, { page: 1, quote: "Words at the bottom." }]]);
  await ask(page, "Both?");
  await expect(page.locator(".record-mark")).toBeInViewport();
  await page.getByRole("button", { name: "Zoom in" }).click(); // far enough apart not to fit together
  await page.getByRole("button", { name: "Zoom in" }).click();
  await page.locator("button.use", { hasText: "Words at the bottom." }).click();
  // the new mark, not the one still on screen from before
  await expect.poll(() => page.locator(".record-mark").first().evaluate((mark: HTMLElement) => parseFloat(mark.style.top)).catch(() => 0)).toBeGreaterThan(80);
  await expect(page.locator(".record-mark")).toBeInViewport();
});

test("a scanned page is drawn", async ({ page }) => {
  await askSara(page, scannedPdf(), 1, []);
  const middle = () =>
    page.locator("#record-3-1 canvas").evaluate((canvas: HTMLCanvasElement) => canvas.getContext("2d")!.getImageData(canvas.width / 2, canvas.height / 2, 1, 1).data.join(" "));
  await expect.poll(middle).toBe("0 0 0 255"); // black and drawn: an untouched canvas is see-through
});

for (const [added, date] of [["a later", "2024-01-01"], ["an older", "2020-01-01"]]) {
  test(`${added} document added to the list keeps the page in view`, async ({ page }) => {
    await askSara(page, pdf(["First words.", "Second words.", "Third words."]), 3, [[{ page: 1, quote: "First words." }]]);
    await ask(page, "One?");
    await expect(page.locator(".record-mark")).not.toHaveCount(0);
    const records = page.getByRole("region", { name: "Pages of the records" });
    // how far below the top of the view the last page starts
    const where = async () => (await page.locator("#record-3-3").boundingBox())!.y - (await records.boundingBox())!.y;
    await records.evaluate((box) => (box.scrollTop = box.scrollHeight));
    const place = await where();
    await page.route(`**/api/clinic/patients/${SARA}/documents`, (route) =>
      route.fulfill({
        json: {
          documents: [
            { id: 3, title: "mri.pdf", doc_date: "2022-06-20", page_count: 3 },
            { id: 4, title: "added.pdf", doc_date: date, page_count: 1 },
          ],
        },
      }),
    );
    await page.route(`**/api/clinic/patients/${SARA}/documents/jobs`, (route) => route.fulfill({ json: { jobs: [] } }));
    await page.getByRole("button", { name: "Patient files" }).click();
    await page.getByRole("button", { name: "Ask AI agent" }).click();
    await expect(page.locator("#record-4-1")).toBeAttached();
    await expect.poll(async () => Math.abs((await where()) - place)).toBeLessThan(2);
  });
}

test("zooming and making the records bigger keep the page in view", async ({ page }) => {
  await askSara(page, pdf(Array.from({ length: 20 }, (_, i) => `Words of page ${i + 1}.`)), 20, []);
  const records = page.getByRole("region", { name: "Pages of the records" });
  await page.getByLabel("Page number").fill("10");
  await page.getByLabel("Page number").press("Enter");
  // how much of page 10 is above the top of the view, as a part of the page
  const where = async () => {
    const sheet = (await page.locator("#record-3-10").boundingBox())!;
    return ((await records.boundingBox())!.y - sheet.y) / sheet.height;
  };
  const before = await where();
  for (const name of ["Zoom in", "Zoom out", "Zoom out", "Make the records bigger", "Make the records smaller"]) {
    const width = (await page.locator("#record-3-10").boundingBox())!.width;
    await page.getByRole("button", { name }).click();
    await expect.poll(async () => (await page.locator("#record-3-10").boundingBox())!.width).not.toBe(width);
    await expect.poll(async () => Math.abs((await where()) - before), name).toBeLessThan(0.02);
  }
});

test("a finished answer starts the chat at its question", async ({ page }) => {
  await askSara(page, pdf(["First page."]), 1, []);
  const done = { ...events[1], citations: [], answer: Array.from({ length: 40 }, () => ANSWER).join("\n\n") };
  await page.route(`**/api/clinic/patients/${SARA}/agent/stream`, (route) => route.fulfill({ contentType: "text/event-stream", body: `data: ${JSON.stringify(done)}\n\n` }));
  // how far below the top of the chat the latest question is
  const below = () =>
    page.locator(".thread:visible").evaluate((box) => [...box.querySelectorAll(".question")].at(-1)!.getBoundingClientRect().top - box.getBoundingClientRect().top);
  await ask(page, "One?");
  await expect(page.locator(".answer")).toHaveCount(1);
  await ask(page, "Two?");
  await expect(page.locator(".answer")).toHaveCount(2);
  await expect.poll(below).toBeGreaterThanOrEqual(0);
  await expect.poll(below).toBeLessThan(40);
});

test("a demo patient's question is asked as soon as it is pressed", async ({ page }) => {
  await answerToday(page);
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role: "clinician" } }));
  await page.route("**/api/clinic/patients", (route) => route.fulfill({ json: { patients: [{ id: SARA, name: "Sara Sample", born: "1994-08-12" }] } }));
  await page.route(`**/api/clinic/patients/${SARA}/documents`, (route) => route.fulfill({ json: { documents: [{ id: 3, title: "mri.pdf", doc_date: "2022-06-20", page_count: 2 }] } }));
  await page.route(`**/api/clinic/patients/${SARA}/documents/3/file`, (route) => route.fulfill({ contentType: "application/pdf", body: pdf(["First page.", QUOTE]) }));
  const asked: string[] = [];
  await page.route(`**/api/clinic/patients/${SARA}/agent/stream`, (route) => {
    asked.push(route.request().postDataJSON().question);
    return route.fulfill({ contentType: "text/event-stream", body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("") });
  });
  await openAsk(page);
  await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
  await expect(page.getByRole("button", { name: /^Diagnosis/ })).toHaveCount(0);
  const question = page.getByRole("button", { name: "What did the lumbar MRI conclude?" });
  const box = page.getByPlaceholder("Ask a question").filter({ visible: true });
  expect((await question.boundingBox())!.y).toBeLessThan((await box.boundingBox())!.y); // above the box
  await box.fill("my own words");
  await question.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".answer").getByText(ANSWER)).toBeVisible();
  await expect(box).toHaveValue("my own words");
  const suggested = page.getByRole("combobox", { name: "Quick questions" });
  await expect(suggested).toBeFocused(); // the buttons become one drop-down, which takes the focus
  expect(asked).toEqual(["What did the lumbar MRI conclude?"]);
  await suggested.selectOption("What was Sara's HbA1c?"); // the others stay, after the answer
  await expect.poll(() => asked.at(-1)).toBe("What was Sara's HbA1c?");
  await page.setViewportSize({ width: 1440, height: 600 });
  await expect.poll(() => page.locator(".thread:visible").evaluate((box) => box.clientHeight)).toBeGreaterThan(180);
});

test("every demo question is one the evals ask", () => {
  const folder = new URL("../../eval/clinic/", import.meta.url);
  const evals = readdirSync(folder)
    .filter((name) => name.includes("golden") && name.endsWith(".json"))
    .map((name) => readFileSync(new URL(name, folder), "utf8"))
    .join("");
  expect(Object.values(DEMO_QUESTIONS).flatMap((questions) => questions!).filter((question) => !evals.includes(JSON.stringify(question)))).toEqual([]);
});

test("a patient with a demo patient's name and another birth date gets the general questions", async ({ page }) => {
  await answerToday(page);
  await page.route("**/api/auth/me", (route) => route.fulfill({ json: { email: "name@example.com", role: "clinician" } }));
  await page.route("**/api/clinic/patients", (route) => route.fulfill({ json: { patients: [{ id: SARA, name: "Jonas Berg", born: "1996-11-09" }] } }));
  await page.route(`**/api/clinic/patients/${SARA}/documents`, (route) => route.fulfill({ json: { documents: [{ id: 3, title: "mri.pdf", doc_date: "2022-06-20", page_count: 1 }] } }));
  await page.route(`**/api/clinic/patients/${SARA}/documents/3/file`, (route) => route.fulfill({ contentType: "application/pdf", body: pdf(["First page."]) }));
  await openAsk(page);
  await page.getByLabel("Patient", { exact: true }).selectOption(SARA);
  await expect(page.getByRole("button", { name: /^Diagnosis/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /knee reconstruction/ })).toHaveCount(0);
});

test("a page just off screen is drawn before it is scrolled to, and a far one is not", async ({ page }) => {
  await askSara(page, pdf(Array.from({ length: 20 }, (_, i) => `Words of page ${i + 1}.`)), 20, []);
  for (const width of [1440, 900]) {
    await page.setViewportSize({ width, height: 800 });
    await expect(page.locator("#record-3-2 canvas")).toBeAttached();
    await expect(page.locator("#record-3-2 canvas")).not.toBeInViewport();
    await expect(page.locator("#record-3-20 canvas")).toHaveCount(0);
  }
});

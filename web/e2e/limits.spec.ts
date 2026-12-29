import { expect, test, type Page } from "@playwright/test";
import { answerToday, openAsk } from "./first-page.ts";

// Over a limit, each page says which one and when to try again. Made-up answers: no Python, no database.
const MESSAGE = "Limit reached: 20 questions in 5 minutes. Try again in 3 minutes. If this is an emergency, call 112 in Europe or 911 in the US.";
const refusal = { status: 429, json: { error: MESSAGE, code: "rate_limited" } };

async function refuse(page: Page, path: string) {
  await page.route("**/api/**", (route) => route.abort());
  await answerToday(page);
  await page.route(path, (route) => route.fulfill(refusal));
}

test("a question over the limit shows the message", async ({ page }) => {
  await refuse(page, "**/api/agent/stream");
  await openAsk(page);
  await page.getByPlaceholder("Ask a question").filter({ visible: true }).fill("How is my knee?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(MESSAGE);
});

test("a log in over the limit shows the message", async ({ page }) => {
  await page.route("**/api/**", (route) => route.abort());
  await page.route("**/api/auth/me", (route) => route.fulfill({ status: 401, json: { error: "Log in.", code: "no_session" } }));
  await page.route("**/api/auth/login", (route) => route.fulfill(refusal));
  await page.goto("/");
  await page.getByLabel("Email").fill("name@example.com");
  await page.getByLabel("Password", { exact: true }).fill("made-up password");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("alert")).toHaveText(MESSAGE);
});

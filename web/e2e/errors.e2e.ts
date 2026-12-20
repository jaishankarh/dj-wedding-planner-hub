import { expect, test } from "./fixtures";
import type { Page } from "@playwright/test";

// Client error reports (#149) at phone width (playwright.config.ts): an uncaught error or an
// unhandled rejection anywhere is reported to /api/client-errors with its message, path, browser,
// OS and stack, never the query string or fragment, and shows "Something went wrong" with a
// reference and a Reload button.

async function reported(page: Page, cause: () => Promise<unknown>) {
  const [request] = await Promise.all([page.waitForRequest("**/api/client-errors"), cause()]);
  const response = await request.response();
  return { body: request.postDataJSON() as Record<string, unknown>, status: response?.status(), headers: request.headers() };
}

test("an uncaught error is reported and shows the reference screen", async ({ page }) => {
  await page.goto("/status?email=priya.testwani@seed.invalid#t=abc");
  await expect(page.getByTestId("api-health")).toContainText("OK"); // an API call, whose ID the reference names
  const { body, status, headers } = await reported(page, () =>
    page.evaluate(() => setTimeout(() => { throw new TypeError("Cannot read household"); })),
  );

  expect(status).toBe(204);
  expect(body).toMatchObject({
    kind: "error", app: "web", screen: "status", path: "/status", release: process.env.E2E_RELEASE,
    error_type: "TypeError", message: "Cannot read household", browser: expect.stringMatching(/^Chrome \d+$/),
  });
  expect(JSON.stringify(body)).not.toMatch(/seed\.invalid|t=abc/);
  await expect(page.getByRole("heading", { name: "Something went wrong" })).toBeVisible();
  const reference = (await page.getByTestId("reference").textContent()) ?? "";
  expect(reference).toMatch(/^[0-9a-f]{8}$/);
  expect(String(body.request_id).slice(0, 8)).toBe(reference);
  expect(headers["x-request-id"]).toBe(body.request_id);
  expect(await page.evaluate<number>("document.documentElement.scrollWidth")).toBeLessThanOrEqual(390);

  await page.getByRole("button", { name: "Reload" }).click();
  await expect(page.getByRole("heading", { name: "Wedding Planner Hub" })).toBeVisible();
});

test("an unhandled rejection on the sign-in screen is reported and shows the reference screen", async ({ page }) => {
  await page.goto("/sign-in");
  await page.getByLabel("Your email").fill("priya.testwani@seed.invalid");
  const { body, status } = await reported(page, () =>
    page.evaluate(() => setTimeout(() => void Promise.reject(new RangeError("out of range")))),
  );

  expect(status).toBe(204);
  expect(body).toMatchObject({ kind: "unhandled_rejection", screen: "sign-in", path: "/sign-in", error_type: "RangeError", message: "out of range" });
  expect(JSON.stringify(body)).not.toMatch(/seed\.invalid/); // what was typed is never sent
  await expect(page.getByRole("heading", { name: "Something went wrong" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Reload" })).toBeVisible();
});

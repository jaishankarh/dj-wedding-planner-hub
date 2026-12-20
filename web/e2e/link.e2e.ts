import { expect, test } from "@playwright/test";
import { issueLink } from "./helpers";

// Magic Links (Spec 0.2, #155; ADR-030): the token is in the fragment and reaches the API only in X-Link-Token.

test("a Household Link opens its landing, and the token goes only in the header", async ({ page }) => {
  const token = issueLink("household-001");
  const apiCalls: { url: string; header: string | null }[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/")) apiCalls.push({ url: r.url(), header: r.headers()["x-link-token"] ?? null });
  });

  await page.goto(`/h#${token}`);

  await expect(page.getByRole("heading", { name: "Your family's invitation link works" })).toBeVisible();
  const link = apiCalls.filter((c) => c.url.endsWith("/api/link"));
  expect(link.length).toBeGreaterThan(0); // React's StrictMode runs the effect twice in dev
  expect(link.every((c) => c.header === token)).toBe(true);
  expect(apiCalls.every((c) => !c.url.includes(token))).toBe(true);
});

test("a Guest Link says it is the Guest's own", async ({ page }) => {
  await page.goto(`/g#${issueLink("household-002", "guest-002-1")}`);

  await expect(page.getByRole("heading", { name: "Your personal invitation link works" })).toBeVisible();
});

test("a replaced link shows the friendly answer", async ({ page }) => {
  const old = issueLink("household-003");
  issueLink("household-003");

  await page.goto(`/h#${old}`);

  await expect(page.getByRole("heading", { name: "This link doesn't work" })).toBeVisible();
});

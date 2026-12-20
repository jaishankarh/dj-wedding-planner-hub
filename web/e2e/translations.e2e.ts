import { expect, test } from "@playwright/test";
import { signInAsSeed } from "./helpers";

// Spec 4.2 (#167): an Admin corrects a Kannada string on the translation edit screen; Guests get it
// at once; a dropped placeholder is refused; putting back the machine translation leaves the dev
// database as it was.

test("an Admin corrects a Kannada string, Guests see it, and it can be put back", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  await page.goto("/translations");
  await page.getByLabel("Search").fill("Save answers");
  await page.getByRole("button", { name: /Save answers/ }).click();

  const kannada = page.getByLabel("Kannada (ಕನ್ನಡ)", { exact: true });
  await kannada.fill("ಉತ್ತರಗಳನ್ನು ಉಳಿಸಿ");
  await page.getByRole("button", { name: "Save Kannada", exact: true }).click();
  await expect(page.getByText("Saved. Guests now see this wording.")).toBeVisible();
  const bundle = await (await page.request.get("/api/translations/kn", { headers: { "Cache-Control": "no-cache" } })).json();
  expect(bundle["rsvp.save"]).toBe("ಉತ್ತರಗಳನ್ನು ಉಳಿಸಿ");
  // History is never deleted, so earlier runs against the same dev database add entries: newest first.
  await expect(page.getByText(/Arvind Seedwell corrected Kannada/).first()).toBeVisible();

  await page.getByRole("button", { name: "Put back the machine translation (Kannada)", exact: true }).click();
  await expect(kannada).toHaveValue("[ಕ] Save answers");
});

test("a correction that drops a placeholder is refused and names it", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  await page.goto("/translations");
  await page.getByRole("button", { name: /Namaste, \{guest_name\}!/ }).click();
  await page.getByLabel("Tamil (தமிழ்)", { exact: true }).fill("வணக்கம்!");
  await page.getByRole("button", { name: "Save Tamil", exact: true }).click();

  await expect(page.getByRole("alert")).toHaveText("Not saved: keep every placeholder exactly as in the English: {guest_name}.");
});

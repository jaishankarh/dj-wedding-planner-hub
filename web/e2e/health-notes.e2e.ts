import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";
import { KNOWN_SEED_HOUSEHOLD_ID } from "./routes";

test("the Super Admin enters a Health Note after the consent step, sees only that it was saved, then withdraws it", async ({ page }) => {
  await signIn(page, `/households/${KNOWN_SEED_HOUSEHOLD_ID}`);

  await page.getByRole("button", { name: "Add or replace Health Note for Priya Testwani" }).click();
  await expect(page.getByRole("heading", { name: "Health Note consent" })).toBeVisible();
  await expect(page.getByLabel("Note", { exact: true })).toHaveCount(0);
  await page.getByLabel("I read this and they agreed").check();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Diabetic").check();
  await page.getByRole("button", { name: "Save Health Note" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Health Note saved" })).toBeVisible();

  await page.getByRole("button", { name: "Withdraw any Health Note for Priya Testwani" }).click();
  await page.getByRole("button", { name: "Yes, withdraw" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Any Health Note for Priya Testwani has been withdrawn." })).toBeVisible();
});

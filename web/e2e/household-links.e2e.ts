import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

// Staff link management (Spec 4.3, #205): a link is shown once, opens the Household's home, and stops at once.

test("an Admin gets a Household Link, it opens, and stopping it stops it at once", async ({ page, context }) => {
  await signIn(page, "/households");
  await page.getByRole("button", { name: "Add a Household" }).click();
  await page.getByLabel("Household name").fill(`Link family ${Date.now()}`);
  await page.getByLabel("Guests (one name per line)").fill("Lata Link");
  await page.getByRole("button", { name: "Save Household" }).click();

  await page.getByRole("button", { name: "Get link: Household Link" }).click();
  const address = await page.getByLabel("Link for Household Link").inputValue();
  const guestPage = await context.newPage();
  await guestPage.goto(`/h?lang=en#${address.split("#")[1]}`);
  // A new family sees the Privacy Notice first (Spec 4.1, #207).
  await guestPage.getByRole("button", { name: "I agree" }).click();
  await expect(guestPage.getByRole("heading", { name: "Your Household" })).toBeVisible();

  await page.getByRole("button", { name: "Stop this link: Household Link" }).click();
  await page.getByRole("button", { name: "Yes, stop this link" }).click();
  await expect(page.getByRole("button", { name: "Get link: Household Link" })).toBeVisible();
  await guestPage.reload();
  await expect(guestPage.getByRole("heading", { name: "This link doesn't work" })).toBeVisible();
});

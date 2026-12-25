import { expect, test } from "./fixtures";
import { signIn, signInAsSeed } from "./helpers";

// Spec 4.5 (#191). The Super Admin sends to one Inviter's proposals only, so the run touches few
// Households (the dev database is shared by every test). `coordinator-1` doesn't hold Bulk Send. The dev
// Sending Account is the wedding domain over the fake sender.

const INVITER_3 = "ff5e96b8-87dc-51be-8835-b958a769b5ba";

test("a Bulk Send holder previews, sends and finds the Bulk Run", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Bulk send" }).click();
  await expect(page).toHaveURL("/bulk-send");

  await page.getByLabel("Inviter").selectOption(INVITER_3);
  await page.getByLabel("Send again to Households already sent").check();
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByTestId("preview-total")).toContainText("to");
  await expect(page.getByTestId("sample")).toContainText("(their family's private link)");
  await expect(page.getByTestId("preview-links")).toContainText("with the Household Link");
  await page.getByRole("button", { name: "Continue to send" }).click();
  await expect(page.getByLabel("Keep the app ready for the next 6 hours")).toBeChecked();
  await page.getByLabel("Keep the app ready for the next 6 hours").uncheck();
  await page.getByRole("button", { name: /^Send \d+ emails?$/ }).click();

  await expect(page).toHaveURL(/\/bulk-send\/runs\/[0-9a-f-]{36}$/);
  await expect(page.getByTestId("counts")).toContainText("Handed over");
  await expect(page.getByTestId("run-household").first()).toBeVisible();
  await page.getByRole("link", { name: /Bulk Runs/ }).click();
  await expect(page.getByTestId("bulk-run").first()).toContainText("Including those already sent");
});

// Spec #383 (#385): the seeded Household whose members have their own email (seed_data.member_email_household).
test("a Household's history says which member an Invitation was for", async ({ page }) => {
  await signIn(page);
  await page.goto("/households/d4a24af0-0875-56ee-a621-516462e7743b");
  await expect(page.getByTestId("dispatch").filter({ hasText: "their Guest Link" }).first()).toBeVisible();
});

test("without Bulk Send there is no link and the screen says so", async ({ page }) => {
  await signInAsSeed(page, "coordinator-1");
  await expect(page.getByRole("link", { name: "Bulk send" })).toHaveCount(0);
  await page.goto("/bulk-send");
  await expect(page.getByText(/don't have permission/i)).toBeVisible();
});

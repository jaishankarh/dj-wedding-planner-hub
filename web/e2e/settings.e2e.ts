import { expect, test } from "@playwright/test";
import { signIn, signInAsSeed } from "./helpers";

test("the Super Admin changes the Household Size Cap, sees it in the history, and staff see the new number", async ({ page, browser }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL("/settings");

  const cap = page.getByLabel("Household Size Cap");
  await cap.fill("12");
  await page.getByRole("button", { name: "Save Size Cap" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved.");
  await expect(page.getByTestId("settings-change").first()).toContainText("Household Size Cap");
  await expect(page.getByTestId("settings-change").first()).toContainText("→ 12");

  const coordinator = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(coordinator, "coordinator-1", "/my-access");
  await expect(coordinator.getByTestId("rule-size-cap")).toHaveText("12 Guests");
  await coordinator.goto("/settings");
  await expect(coordinator.getByText(/You don't have permission to do this/)).toBeVisible();

  await cap.fill("8"); // back to the default, so the test can run again
  await page.getByRole("button", { name: "Save Size Cap" }).click();
  await expect(page.getByTestId("settings-change").first()).toContainText("12 → 8");
});

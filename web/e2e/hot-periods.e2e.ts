import { expect, test } from "./fixtures";
import { signInAsSeed } from "./helpers";
import { hotPeriodTime } from "./routes";

// Spec 4.5 (#185). admin-1 holds Manage Hot Periods by Role; coordinator-1 does not. The dev API's fake
// scheduler takes every call, so a Hot Period is always "in place" here.

test("an Admin adds a Hot Period, switches it off and on, changes it and deletes it", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  await page.getByRole("link", { name: "Hot Periods" }).click();
  await expect(page).toHaveURL("/hot-periods");

  const name = `Bulk send ${Date.now() % 100000}`;
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Starts").fill(hotPeriodTime(3, 18));
  await page.getByLabel("Ends").fill(hotPeriodTime(3, 23));
  await page.getByRole("button", { name: "Add Hot Period" }).click();

  const card = page.getByTestId("hot-period").filter({ hasText: name });
  await expect(card.getByTestId("state")).toHaveText("Upcoming");
  await expect(card.getByTestId("schedule")).toContainText("Schedule in place");

  await card.getByRole("button", { name: `Switch off ${name}` }).click();
  await expect(card.getByTestId("state")).toHaveText("Switched off");
  await expect(card.getByTestId("schedule")).toContainText("No schedule while switched off");
  await card.getByRole("button", { name: `Switch on ${name}` }).click();
  await expect(card.getByTestId("schedule")).toContainText("Schedule in place");

  await card.getByRole("button", { name: `Edit ${name}` }).click();
  await page.getByLabel("Name").fill(`${name} later`);
  await page.getByRole("button", { name: "Save changes" }).click();
  const renamed = page.getByTestId("hot-period").filter({ hasText: `${name} later` });
  await expect(renamed).toBeVisible();

  await renamed.getByRole("button", { name: `Delete ${name} later` }).click();
  await renamed.getByRole("button", { name: `Yes, delete ${name} later` }).click();
  await expect(page.getByTestId("hot-period").filter({ hasText: `${name} later` })).toHaveCount(0);
});

test("a Coordinator has no Hot Periods link, and a stale link says they don't have permission", async ({ page }) => {
  await signInAsSeed(page, "coordinator-1");
  await expect(page.getByRole("link", { name: "Hot Periods" })).toHaveCount(0);
  await page.goto("/hot-periods");
  await expect(page.getByRole("alert")).toContainText("You don't have permission");
});

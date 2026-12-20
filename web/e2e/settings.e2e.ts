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

test("the Super Admin moves the Teen band with a live preview, and staff see the new bands", async ({ page, browser }) => {
  await signIn(page, "/settings");
  const teen = page.getByLabel("Teen from");
  await teen.fill("12");
  await expect(page.getByTestId("band-child")).toHaveText("Child: 5 to 11");
  await page.getByRole("button", { name: "Save Age Groups" }).click();
  await expect(page.getByTestId("settings-change").first()).toContainText("Teen from (age): 13 → 12");

  const inviter = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(inviter, "inviter-2", "/my-access");
  await expect(inviter.getByTestId("rule-bands")).toHaveText("Infant under 5 · Child 5–11 · Teen 12–17 · Adult 18+");

  await teen.fill("13"); // back to the default, so the test can run again
  await page.getByRole("button", { name: "Save Age Groups" }).click();
  await expect(page.getByTestId("settings-change").first()).toContainText("12 → 13");
});

test("the Super Admin gives an Inviter their own Quota, they see it on My access, and it falls back when cleared", async ({ page, browser }) => {
  await signIn(page, "/settings");
  await page.getByLabel("Search by name").fill("Rohan");
  const rohan = page.getByTestId("proposer").filter({ hasText: "Rohan Makebelieve" });
  await expect(page.getByTestId("proposer")).toHaveCount(1);
  if (await rohan.getByRole("button", { name: /Use the Role default/ }).isVisible()) await rohan.getByRole("button", { name: /Use the Role default/ }).click(); // an earlier run
  await expect(rohan).toContainText("· Inviter default");
  await expect(page.getByTestId("worst-case")).toContainText("Guests");

  await rohan.getByRole("button", { name: "Set Quota for Rohan Makebelieve" }).click();
  await rohan.getByLabel("Own Quota for Rohan Makebelieve").fill("7");
  await rohan.getByRole("button", { name: "Save Quota" }).click();
  await expect(page.getByRole("status")).toHaveText("Rohan Makebelieve's Quota is now 7.");
  await expect(rohan).toContainText("7 · their own");

  const inviter = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(inviter, "inviter-3", "/my-access");
  await expect(inviter.getByTestId("my-quota")).toContainText("7 Households");
  await expect(inviter.getByTestId("my-quota")).toContainText("set for you by the Super Admin");

  await rohan.getByRole("button", { name: "Use the Role default for Rohan Makebelieve" }).click();
  await expect(rohan).toContainText("· Inviter default");
  await inviter.reload();
  await expect(inviter.getByTestId("my-quota")).toContainText("your Role's Default Quota");
});

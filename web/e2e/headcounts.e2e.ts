import { expect, test } from "./fixtures";
import { signIn, signInAsSeed } from "./helpers";

// Spec 6c.1 (#300). admin-1 holds Manage Headcounts (Admin default); inviter-1 does not.

test("an Admin adds a Headcount Item to a Ceremony, reads its proposal, renames and removes it", async ({ page }) => {
  await signInAsSeed(page, "admin-1", "/ceremonies");
  await page.getByRole("link", { name: "Reception Reception & Party" }).click();
  await page.getByRole("link", { name: "Vendors and Headcounts" }).click();
  await expect(page.getByTestId("headcount-item").filter({ hasText: "Reception dinner" })).toBeVisible();

  const name = `Welcome drinks ${Date.now() % 100000}`;
  await page.getByRole("button", { name: "Add an Item" }).click();
  await page.getByLabel("Name").fill(name);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByTestId("headcount-item").filter({ hasText: name }).click();

  await expect(page.getByTestId("expected")).toContainText(/\d/);
  await expect(page.getByTestId("ai")).toContainText("Stand-in suggestion");
  await expect(page.getByTestId("explanation")).toContainText(/unanswered|has answered/);
  await expect(page.getByTestId("maximum")).toContainText(/\d/);
  await expect(page.getByRole("table", { name: "Plates" })).toContainText("Infants (no plate)");

  await page.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Name").fill(`${name} renamed`);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: `${name} renamed` })).toBeVisible();

  await page.getByRole("button", { name: "Remove" }).click();
  await page.getByRole("button", { name: "Yes, remove it" }).click();
  await expect(page.getByRole("heading", { name: "Vendors and Headcounts" })).toBeVisible();
  await expect(page.getByTestId("headcount-item").filter({ hasText: name })).toHaveCount(0);
});

test("an Admin finalizes a Headcount and changes it with a note; the Super Admin overrides it and lifts", async ({ page, browser }) => {
  const reception = "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts";
  await signInAsSeed(page, "admin-1", reception);
  const name = `Welcome gifts ${Date.now() % 100000}`; // its own Item: a finalized one can't be removed
  await page.getByRole("button", { name: "Add an Item" }).click();
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Kind").selectOption("return_gifts");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByTestId("headcount-item").filter({ hasText: name }).click();

  const card = page.getByTestId("headcount");
  await page.getByRole("button", { name: "Set the number" }).click();
  await page.getByLabel("Headcount", { exact: true }).fill("40");
  await page.getByRole("button", { name: "Finalize" }).click();
  await expect(card).toContainText("Finalized by");
  await expect(page.getByRole("button", { name: "Remove" })).toHaveCount(0);

  await page.getByRole("button", { name: "Change", exact: true }).click();
  await page.getByLabel("Headcount", { exact: true }).fill("44");
  await page.getByLabel("Why it changed").fill("A margin for cousins");
  await page.getByRole("button", { name: "Save change" }).click();
  await expect(page.getByTestId("headcount-change").first()).toContainText("40 → 44");
  await expect(page.getByTestId("headcount-change").first()).toContainText("A margin for cousins");

  const item = page.url();
  const bossContext = await browser.newContext();
  const boss = await bossContext.newPage();
  await signIn(boss);
  await boss.goto(item);
  await boss.getByRole("button", { name: "Override" }).click();
  await boss.getByLabel("Headcount", { exact: true }).fill("50");
  await boss.getByRole("button", { name: "Save override" }).click();
  await expect(boss.getByTestId("override-marker")).toBeVisible();

  await page.reload();
  await expect(card.getByTestId("override-marker")).toContainText("Set by the Super Admin");
  await expect(card).toContainText("50");
  await expect(page.getByRole("button", { name: "Change", exact: true })).toHaveCount(0);

  await boss.getByRole("button", { name: "Lift override" }).click();
  await expect(boss.getByTestId("override-marker")).toHaveCount(0);
  await bossContext.close();
  await page.reload();
  await expect(page.getByRole("button", { name: "Change", exact: true })).toBeVisible();
});

test("an Admin reads the rates behind Expected and saves them", async ({ page }) => {
  await signInAsSeed(page, "admin-1", "/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts");
  await page.getByRole("link", { name: "Rates behind Expected" }).click();
  await expect(page.getByLabel("Local, no answer yet (%)")).toHaveValue("60");
  await page.getByRole("button", { name: "Save rates" }).click();
  await expect(page.getByRole("status")).toContainText("Saved");
});

test("only the Super Admin sees the AI fallback switch, which starts off", async ({ page }) => {
  await signIn(page);
  await page.goto("/settings/headcounts");
  const box = page.getByRole("checkbox", { name: /outside India/ });
  await expect(box).toBeEnabled();
  await expect(box).not.toBeChecked();
});

test("an Inviter sees no Vendors and Headcounts, and a stale link says they don't have permission", async ({ page }) => {
  await signInAsSeed(page, "inviter-1", "/ceremonies");
  await page.getByRole("link", { name: "Reception Reception & Party" }).click();
  await expect(page.getByTestId("schedule")).toBeVisible();
  await expect(page.getByRole("link", { name: "Vendors and Headcounts" })).toHaveCount(0);

  await page.goto("/ceremonies/5385969d-f414-5baf-bea4-931117d0f5d9/headcounts");
  await expect(page.getByText(/You don't have permission to do this/)).toBeVisible();
});

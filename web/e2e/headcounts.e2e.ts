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

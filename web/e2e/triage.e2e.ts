import { expect, test } from "./fixtures";
import { signInAsSeed } from "./helpers";

// Spec 5.3 (#287): an Admin works through the Triage Inbox with the seeded Replies. Resolving and
// marking Unread again leaves the seed as it was.
test("an Admin opens an Unmatched reply from the Triage Inbox, resolves it and marks it Unread again", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  await page.getByRole("link", { name: "Triage Inbox" }).click();
  await expect(page).toHaveURL("/triage");

  await page.getByRole("button", { name: /^Unmatched/ }).click();
  await page.getByRole("link", { name: /Please send address/ }).click();
  await expect(page.getByRole("region", { name: "Household" })).toContainText("Unmatched");
  await expect(page.getByRole("region", { name: "Reply" })).toContainText("address of the hall");

  await page.getByRole("button", { name: "Mark Resolved" }).click();
  await expect(page.getByText(/Resolved by Arvind Seedwell/)).toBeVisible();
  await page.getByRole("button", { name: "Mark Unread" }).click();
  await expect(page.getByRole("button", { name: "Mark Resolved" })).toBeVisible();
});

test("a matched reply opens its Household for an Admin", async ({ page }) => {
  await signInAsSeed(page, "admin-1", "/triage");
  await page.getByRole("link", { name: /Testwani/ }).first().click();
  await page.getByRole("link", { name: "Open Household" }).click();
  await expect(page).toHaveURL(/\/households\//);
});

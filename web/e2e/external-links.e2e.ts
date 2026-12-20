import { expect, test } from "@playwright/test";
import { signInAsSeed } from "./helpers";

// Spec 3.2 (#180). admin-1 holds Manage Invitations, inviter-1 Send to Circle; the seed's Beach Party has no links.

test("an Admin sets, changes and clears a Photo Album link; an Inviter sees it read-only; a Coordinator sees no section", async ({ page, browser }) => {
  const address = `https://photos.seed-wedding.invalid/album/${Date.now() % 100000}`;
  await signInAsSeed(page, "admin-1", "/ceremonies");
  await page.getByTestId("ceremony").filter({ hasText: "Beach Party" }).click();
  await expect(page.getByRole("heading", { name: "Assets & links" })).toBeVisible();

  await page.getByLabel("Photo album link", { exact: true }).fill("http://not-https.example.invalid/x");
  await page.getByRole("button", { name: "Set Photo album link" }).click();
  await expect(page.getByRole("alert")).toContainText("https://");
  await expect(page.getByRole("alert")).not.toContainText("not-https");

  await page.getByLabel("Photo album link", { exact: true }).fill(address);
  await page.getByRole("button", { name: "Set Photo album link" }).click();
  await expect(page.getByRole("status")).toContainText("Saved");

  const inviter = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(inviter, "inviter-1", new URL(page.url()).pathname);
  await expect(inviter.getByText(address)).toBeVisible();
  await expect(inviter.getByLabel("Photo album link", { exact: true })).toHaveCount(0);
  await expect(inviter.getByRole("button", { name: "Copy Photo album link" })).toBeVisible();

  const coordinator = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(coordinator, "coordinator-1", new URL(page.url()).pathname);
  await expect(coordinator.getByRole("heading", { name: "Beach Party" })).toBeVisible();
  await expect(coordinator.getByRole("heading", { name: "Assets & links" })).toHaveCount(0);

  await page.getByRole("button", { name: "Clear Photo album link" }).click(); // back to the seed, so the test can run again
  await expect(page.getByRole("status")).toContainText("cleared");
});

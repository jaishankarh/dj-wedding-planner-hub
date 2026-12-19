import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("the Super Admin opens ID Proofs access, gives it for chosen hotels and revokes it", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "ID Proofs access" }).click();
  await expect(page).toHaveURL("/id-proofs");
  await expect(page.getByTestId("directory-person").first()).toBeVisible();

  await page.getByLabel("Person").selectOption({ label: "Rohan Makebelieve (Inviter)" });
  await page.getByLabel("Chosen hotels").check();
  await page.getByLabel("Hotel identifiers (comma separated)").fill("hotel-a, hotel-b");
  await page.getByRole("button", { name: "Give access" }).click();
  await expect(page.getByRole("status")).toContainText("Gave View ID Proofs to Rohan Makebelieve");
  await expect(page.getByTestId("id-proof-holder").filter({ hasText: "Rohan Makebelieve" })).toContainText("Hotels: hotel-a, hotel-b");

  await page.getByRole("button", { name: "Revoke Rohan Makebelieve" }).click();
  await page.getByRole("button", { name: "Confirm revoke" }).click();
  await expect(page.getByRole("status")).toContainText("Took View ID Proofs away from Rohan Makebelieve");
  await expect(page.getByTestId("id-proof-holder").filter({ hasText: "Rohan Makebelieve" })).toHaveCount(0);
});

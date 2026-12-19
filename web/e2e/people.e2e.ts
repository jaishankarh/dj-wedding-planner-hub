import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("the Super Admin adds an Admin from the People screen and the Admin appears in the list", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "People" }).click();
  await expect(page).toHaveURL("/people");

  const email = `new.admin.${Date.now()}@example.test`;
  await page.getByLabel("Name").fill("Priya Newhire");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Add person" }).click();

  await expect(page.getByRole("status")).toContainText("Priya Newhire was added as an Admin");
  await expect(page.getByTestId("person").filter({ hasText: email })).toContainText("Admin");

  await page.getByLabel("Name").fill("Someone Else");
  await page.getByLabel("Email").fill(email.toUpperCase());
  await page.getByRole("button", { name: "Add person" }).click();
  await expect(page.getByRole("alert")).toContainText("already has that email");
});

test("the Super Admin grants a Permission with a note, sees it in the history, then revokes it", async ({ page }) => {
  await signIn(page);
  await page.goto("/people");

  await page.getByLabel("Search people").fill("rohan");
  await page.getByRole("button", { name: "Rohan Makebelieve Inviter" }).click();
  await page.getByLabel("Give a Permission").selectOption("view_health_notes");
  await page.getByLabel("Note (optional)").fill("Family doctor");
  await page.getByRole("button", { name: "Grant", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Granted View health notes");
  await expect(page.getByLabel("What Rohan Makebelieve holds")).toContainText("Family doctor");

  await page.getByRole("tab", { name: "Who holds what" }).click();
  await expect(page.getByTestId("holder-group").filter({ hasText: "View health notes" })).toContainText("Rohan Makebelieve");

  await page.getByRole("tab", { name: "People" }).click();
  await page.getByLabel("Search people").fill("rohan");
  await page.getByRole("button", { name: "Rohan Makebelieve Inviter" }).click();
  await page.getByRole("button", { name: "Revoke View health notes" }).click();
  await page.getByRole("button", { name: "Confirm revoke" }).click();
  await expect(page.getByRole("status")).toContainText("Revoked View health notes");

  await page.getByRole("tab", { name: "History" }).click();
  await expect(page.getByTestId("history-event").first()).toContainText("Revoked View health notes");
});

test("the Super Admin adds an Inviter under an Admin, changes their Role and deactivates them", async ({ page }) => {
  await signIn(page, "/people");
  const email = `new.inviter.${Date.now()}@example.test`;
  await page.getByLabel("Name").fill("Ishaan Newinviter");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Role").selectOption("inviter");
  await page.getByRole("button", { name: "Add person" }).click();
  await expect(page.getByRole("alert")).toContainText("needs an active Admin");

  await page.getByLabel("Reporting Admin").selectOption({ label: "Arvind Seedwell" });
  await page.getByRole("button", { name: "Add person" }).click();
  const row = page.getByTestId("person").filter({ hasText: email });
  await expect(row).toContainText("Reports to Arvind Seedwell");

  await row.getByRole("button", { name: "Edit Ishaan Newinviter" }).click();
  await row.getByLabel("Role").selectOption("coordinator");
  await row.getByRole("button", { name: "Save" }).click();
  await expect(row).toContainText("Coordinator");

  await row.getByRole("button", { name: "Deactivate Ishaan Newinviter" }).click();
  await expect(row).toContainText("Deactivated");
  await row.getByRole("button", { name: "Reactivate Ishaan Newinviter" }).click();
  await expect(row).not.toContainText("Deactivated");
});

import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("the Super Admin adds an Admin from the People screen and the Admin appears in the list", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "People" }).click();
  await expect(page).toHaveURL("/people");

  const email = `new.admin.${Date.now()}@example.test`;
  await page.getByLabel("Name").fill("Priya Newhire");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Add Admin" }).click();

  await expect(page.getByRole("status")).toContainText("Priya Newhire was added as an Admin");
  await expect(page.getByTestId("person").filter({ hasText: email })).toContainText("Admin");

  await page.getByLabel("Name").fill("Someone Else");
  await page.getByLabel("Email").fill(email.toUpperCase());
  await page.getByRole("button", { name: "Add Admin" }).click();
  await expect(page.getByRole("alert")).toContainText("already has that email");
});

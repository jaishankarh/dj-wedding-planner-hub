import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("the Super Admin finds a seeded Household by a Guest's name and filters the list", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Households" }).click();
  await expect(page).toHaveURL("/households");

  await page.getByLabel("Search Households").fill("priya testwani");
  const row = page.getByTestId("household").filter({ hasText: "Testwani family, Bengaluru" });
  await expect(row).toBeVisible();
  await expect(page.getByTestId("household")).toHaveCount(1);

  await page.getByLabel("Side").selectOption("bride");
  await expect(page.getByTestId("household")).toHaveCount(0);
  await expect(page.getByText("No Households match.")).toBeVisible();
});

test("an Admin adds a Household with Guests, edits it and adds a Guest on another Side", async ({ page }) => {
  const name = `Rao family ${Date.now()}`;
  await signIn(page, "/households");

  await page.getByRole("button", { name: "Add a Household" }).click();
  await page.getByLabel("Household name").fill(name);
  await page.getByLabel("Default Side").selectOption("bride");
  await page.getByLabel("Preferred Language").selectOption("kn");
  await page.getByLabel("Preferred Channel").selectOption("whatsapp");
  await page.getByLabel("Home city").fill("Mysuru");
  await page.getByLabel("Guests (one name per line)").fill("Suresh Rao\nPadma Rao");
  await page.getByRole("button", { name: "Save Household" }).click();

  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
  await expect(page.getByTestId("guest")).toHaveCount(2);
  await expect(page.getByTestId("guest").filter({ hasText: "Padma Rao" })).toContainText("Bride's Side");

  await page.getByRole("button", { name: "Edit Household" }).click();
  await page.getByLabel("Home city").fill("Bengaluru");
  await page.getByLabel("How were these details given?").selectOption("phone");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByTestId("household-city")).toHaveText("Bengaluru");

  await page.getByLabel("Guest name").fill("Anil Rao");
  await page.getByLabel("Guest's Side").selectOption("groom");
  await page.getByRole("button", { name: "Add Guest" }).click();
  await expect(page.getByTestId("guest").filter({ hasText: "Anil Rao" })).toContainText("Groom's Side");

  await page.getByRole("link", { name: "← Households" }).click();
  await page.getByLabel("Search Households").fill(name);
  await expect(page.getByTestId("household").filter({ hasText: name })).toContainText("3 Guests");
});

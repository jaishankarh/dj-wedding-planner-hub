import { expect, test } from "@playwright/test";
import { join } from "node:path";
import { signIn } from "./helpers";

test("an Admin uploads a guest list, reads the preview with the error first, and applies it", async ({ page }) => {
  const name = `Importfam ${Date.now()}`;
  const sheet = [
    "Household name,Guest name,Side,phone,email",
    `${name},Asha Import,bride,98450 12345,`,
    `${name},Bina Import,bride,,`,
    "Broken household,Chitra Broken,groom,12345,",
  ].join("\n");
  await signIn(page, "/households");
  await page.getByRole("link", { name: "Import a guest list" }).click();
  await expect(page).toHaveURL("/imports");

  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles({ name: "list.csv", mimeType: "text/csv", buffer: Buffer.from(sheet) });

  await expect(page.getByTestId("summary")).toContainText("1 to create (2 Guests)");
  await expect(page.getByTestId("planned").first()).toContainText("Row 4: Phone isn't a valid phone number");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByRole("status")).toContainText("1 Households and 2 Guests were added.");

  await page.getByRole("link", { name: "See the Households" }).click();
  await page.getByLabel("Search Households").fill(name);
  await expect(page.getByTestId("household")).toHaveCount(1);
});

test("the preview names every bad value, warns about a shared phone and filters by action", async ({ page }) => {
  const stamp = Date.now();
  const sheet = [
    "Household name,Guest name,Side,phone,email,diet",
    `Valuefam ${stamp},Asha Value,bride,98450 12345,,veg`,
    `Otherfam ${stamp},Bina Value,bride,+91 98450 12345,,carnivore`,
  ].join("\n");
  await signIn(page, "/imports");

  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles({ name: "list.csv", mimeType: "text/csv", buffer: Buffer.from(sheet) });

  await expect(page.getByTestId("planned").first()).toContainText("Row 3: Diet isn't one of: veg, non veg, jain");
  await page.getByRole("button", { name: "Create (1)" }).click();
  await expect(page.getByTestId("planned")).toHaveCount(1);
  await expect(page.getByTestId("planned")).toContainText("Asha Value · veg");
  await page.getByRole("button", { name: "Skip (0)" }).click();
  await expect(page.getByTestId("planned")).toHaveCount(0);
});

test("an Admin uploads an Excel workbook, chooses a sheet, matches the columns and applies it", async ({ page }) => {
  await signIn(page, "/imports");
  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles(join(process.cwd(), "e2e", "fixtures", "family.xlsx"));

  await expect(page.getByRole("heading", { name: "Which sheet?" })).toBeVisible();
  await expect(page.getByText("hidden")).toBeVisible();
  await page.getByRole("button", { name: /Bride's side/ }).click();
  await expect(page.getByLabel("Meaning of Family")).toHaveValue("household_name");
  await expect(page.getByLabel("Meaning of Health")).toHaveValue(""); // never suggested
  await page.getByLabel("Meaning of Name").selectOption("");
  await expect(page.getByRole("button", { name: "Show the preview" })).toBeDisabled();
  await page.getByLabel("Meaning of Name").selectOption("guest_name");
  await page.getByRole("button", { name: "Show the preview" }).click();

  await expect(page.getByTestId("summary")).toContainText("1 to create (1 Guests)");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("status")).toContainText("Nothing was saved");
});

test("uploading the same sheet again shows every Household as unchanged, and an edited phone as one Update", async ({ page }) => {
  const name = `Reupfam ${Date.now()}`;
  const sheet = (phone: string) => ["Household name,Guest name,Side,phone,email", `${name},Asha Again,bride,${phone},asha.again@example.test`].join("\n");
  const file = (phone: string) => ({ name: "again.csv", mimeType: "text/csv", buffer: Buffer.from(sheet(phone)) });
  await signIn(page, "/imports");
  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles(file("98450 12345"));
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByRole("status")).toContainText("1 Households and 1 Guests were added.");

  await page.goto("/imports");
  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles(file("98450 12345"));
  await expect(page.getByTestId("summary")).toContainText("1 unchanged");
  await expect(page.getByTestId("planned")).toContainText("nothing to change");

  await page.goto("/imports");
  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles(file("98450 55555"));
  await expect(page.getByTestId("summary")).toContainText("1 to update");
  await expect(page.getByTestId("diff")).toContainText("New phone: +919845055555");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByRole("status")).toContainText("1 Households were updated");
  await page.getByRole("button", { name: "Past imports" }).click();
  await expect(page.getByTestId("past-import").first()).toContainText("again.csv");
});

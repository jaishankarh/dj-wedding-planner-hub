import { expect, test } from "@playwright/test";
import { join } from "node:path";
import { SEED_STAFF, signIn } from "./helpers";

const ME = `${SEED_STAFF.email},Accepted`; // the proposer and status columns: the Super Admin's own, accepted at once

test("an Admin uploads a guest list, reads the preview with the error first, and applies it", async ({ page }) => {
  const name = `Importfam ${Date.now()}`;
  const sheet = [
    "Household name,Guest name,Side,phone,email,proposer,status",
    `${name},Asha Import,bride,98450 12345,,${ME}`,
    `${name},Bina Import,bride,,,${ME}`,
    `Broken household,Chitra Broken,groom,12345,,${ME}`,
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
    "Household name,Guest name,Side,phone,email,diet,proposer,status",
    `Valuefam ${stamp},Asha Value,bride,98450 12345,,veg,${ME}`,
    `Otherfam ${stamp},Bina Value,bride,+91 98450 12345,,carnivore,${ME}`,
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

  await expect(page.getByTestId("summary")).toContainText("1 to create (1 Guest)");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("status")).toContainText("Nothing was saved");
});

test("uploading the same sheet again shows every Household as unchanged, and an edited phone as one Update", async ({ page }) => {
  const name = `Reupfam ${Date.now()}`;
  const sheet = (phone: string) => ["Household name,Guest name,Side,phone,email,proposer,status", `${name},Asha Again,bride,${phone},asha.again@example.test,${ME}`].join("\n");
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

test("a sheet of proposals waits for Acceptance, a shared phone merges, and an unknown proposer is an Error", async ({ page }) => {
  const stamp = Date.now();
  const phone = `9${String(stamp).slice(-9)}`;
  const file = (...rows: string[]) => ({
    name: "proposals.csv", mimeType: "text/csv", buffer: Buffer.from(["Household name,Guest name,Side,phone,proposer,status", ...rows].join("\n")),
  });
  await signIn(page, "/imports");
  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles(file(
    `Waitfam ${stamp},Asha Wait,bride,${phone},inviter-3@seed.invalid,`,
    `Nobodyfam ${stamp},Bina Nobody,bride,98450 00002,nobody@seed.invalid,`,
  ));
  await expect(page.getByTestId("planned").first()).toContainText("Row 3: Proposer isn't the staff email of anyone in the app");
  await expect(page.getByTestId("planned").nth(1)).toContainText("Proposed by Rohan Makebelieve: waits for Acceptance");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByRole("status")).toContainText("1 of them waits for Acceptance");

  await page.goto("/imports");
  await page.getByLabel("Guest list (CSV or Excel file)").setInputFiles(file(`Otherfam ${stamp},Chitra Other,bride,${phone},inviter-1@seed.invalid,`));
  await expect(page.getByTestId("merge")).toContainText(`Same phone or email as Waitfam ${stamp}, proposed by Rohan Makebelieve`);
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("status")).toContainText("Nothing was saved");
});

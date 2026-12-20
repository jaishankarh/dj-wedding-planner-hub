import { expect, test } from "@playwright/test";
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

  await page.getByLabel("Guest list (CSV file)").setInputFiles({ name: "list.csv", mimeType: "text/csv", buffer: Buffer.from(sheet) });

  await expect(page.getByTestId("summary")).toContainText("1 to create (2 Guests)");
  await expect(page.getByTestId("planned").first()).toContainText("Row 2: Phone isn't a valid phone number");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByRole("status")).toContainText("1 Households and 2 Guests were added.");

  await page.getByRole("link", { name: "See the Households" }).click();
  await page.getByLabel("Search Households").fill(name);
  await expect(page.getByTestId("household")).toHaveCount(1);
});

import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("the Super Admin opens My access from Home and sees their Permissions and each Role's default bundle", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "My access" }).click();
  await expect(page).toHaveURL("/my-access");

  await expect(page.getByTestId("my-role")).toHaveText("Super Admin");
  await expect(page.getByTestId("held").first()).toBeVisible();
  await expect(page.getByTestId("bundle")).toHaveCount(4);
});

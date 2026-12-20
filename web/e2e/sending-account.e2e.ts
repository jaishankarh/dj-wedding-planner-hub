import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

test("the Super Admin sees the Sending Account, and can use the Gmail account once it is connected", async ({ page }) => {
  await signIn(page, "/settings");
  await page.getByRole("link", { name: "Email: the Sending Account" }).click();
  await expect(page).toHaveURL("/settings/email");
  await expect(page.getByTestId("account-wedding_domain")).toContainText("In use");
  await expect(page.getByRole("button", { name: "Use the Gmail account" })).toBeDisabled();

  // Until Connect Gmail exists, the dev helper stands in for it.
  await page.request.post("/api/dev/gmail-connection", { data: { state: "connected" } });
  await page.reload();
  await page.getByRole("button", { name: "Use the Gmail account" }).click();
  await expect(page.getByRole("status")).toContainText("Saved.");
  await expect(page.getByTestId("account-gmail")).toContainText("In use");

  await page.getByRole("button", { name: "Use the Wedding domain" }).click(); // back to the default, so the test can run again
  await expect(page.getByTestId("account-wedding_domain")).toContainText("In use");
  await page.request.post("/api/dev/gmail-connection", { data: { state: "not_connected" } });

  await page.goto("/settings");
  await expect(page.getByTestId("settings-change").first()).toContainText("Sending Account: Gmail account → Wedding domain");
});

test("the Super Admin sees the Email Queue and changes the daily budget", async ({ page }) => {
  await signIn(page, "/settings/email");
  await expect(page.getByTestId("queue-summary")).toContainText("Nothing waiting");
  await expect(page.getByTestId("queue-waiting")).toHaveText("0");

  await page.getByLabel("Daily budget (recipients, 1 to 2000)").fill("250");
  await page.getByRole("button", { name: "Save the daily budget" }).click();
  await expect(page.getByRole("status")).toContainText("daily budget applies");
  await expect(page.getByTestId("queue-summary")).toContainText("of 250");

  await page.getByLabel("Daily budget (recipients, 1 to 2000)").fill("5000");
  await page.getByRole("button", { name: "Save the daily budget" }).click();
  await expect(page.getByRole("alert")).toContainText("1 to 2000");

  await page.getByLabel("Daily budget (recipients, 1 to 2000)").fill("400"); // back to the default, so the test can run again
  await page.getByRole("button", { name: "Save the daily budget" }).click();
  await expect(page.getByTestId("queue-summary")).toContainText("of 400");
});

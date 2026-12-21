import { expect, test } from "./fixtures";
import { putGmailIn, signIn } from "./helpers";

test.describe.configure({ mode: "serial" }); // they share one Sending Account

test("the Super Admin sees the Sending Account, and can use the Gmail account once it is connected", async ({ page }) => {
  await signIn(page, "/settings");
  await putGmailIn(page, "not_connected"); // other tests (the policy test's grant-refused route) may leave Gmail chosen
  await page.reload();
  await page.getByRole("link", { name: "Email: the Sending Account" }).click();
  await expect(page).toHaveURL("/settings/email");
  await expect(page.getByTestId("account-wedding_domain")).toContainText("In use");
  await expect(page.getByRole("button", { name: "Use the Gmail account" })).toBeDisabled();

  // Connect Gmail: the address, Google's (fake) consent, and back to Settings, connected.
  await page.getByLabel("Gmail address to connect").fill("wedding.dev@gmail.invalid");
  await page.getByRole("button", { name: "Connect Gmail" }).click();
  await expect(page).toHaveURL("/settings/email");
  await expect(page.getByRole("status")).toContainText("Gmail is connected");
  await expect(page.getByTestId("readiness-gmail")).toContainText("Connected as wedding.dev@gmail.invalid");
  await page.getByRole("button", { name: "Use the Gmail account" }).click();
  await expect(page.getByRole("status")).toContainText("Saved.");
  await expect(page.getByTestId("account-gmail")).toContainText("In use");

  await expect(page.getByTestId("gmail-caveat")).toContainText("no delivery or bounce status");
  await page.getByRole("button", { name: "Disconnect Gmail" }).click(); // back to the default, so the test can run again
  await expect(page.getByRole("status")).toContainText("Wedding domain");
  await expect(page.getByTestId("account-wedding_domain")).toContainText("In use");
  await expect(page.getByTestId("readiness-gmail")).toContainText("Not connected");

  await page.goto("/settings");
  await expect(page.getByTestId("settings-change").first()).toContainText("Sending Account: Gmail account → Wedding domain");
});

test("a refused grant is shown on Settings, and reconnecting clears it", async ({ page }) => {
  await signIn(page, "/settings/email");
  await putGmailIn(page, "grant_refused");
  await page.goto("/settings/email");
  await expect(page.getByTestId("readiness-gmail")).toContainText("Google refused the grant");
  await expect(page.getByTestId("account-gmail")).toContainText("In use"); // chosen, so the queue is held, not lost
  await expect(page.getByTestId("queue-summary")).toContainText("queue is held");

  await page.getByLabel("Gmail address to connect").fill("wedding.dev@gmail.invalid");
  await page.getByRole("button", { name: "Reconnect Gmail" }).click();
  await expect(page.getByTestId("readiness-gmail")).toContainText("Connected as");

  await page.getByRole("button", { name: "Disconnect Gmail" }).click(); // leave it as found
  await expect(page.getByTestId("readiness-gmail")).toContainText("Not connected");
});

test("declining on Google's page leaves Gmail not connected", async ({ page }) => {
  await signIn(page, "/settings/email");
  await page.getByLabel("Gmail address to connect").fill("someone.deny@gmail.invalid"); // the fake Google declines this one
  await page.getByRole("button", { name: "Connect Gmail" }).click();
  await expect(page.getByRole("alert")).toContainText("didn't give Google permission");
  await expect(page.getByTestId("readiness-gmail")).toContainText("Not connected");
});

test("the Super Admin sees the Email Queue and changes the daily budget", async ({ page }) => {
  await signIn(page, "/settings/email");
  // Welcome emails other tests queued while Gmail was held go now that the Wedding domain is in use.
  expect((await page.request.post("/api/email-queue/run")).ok()).toBeTruthy();
  await page.reload();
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

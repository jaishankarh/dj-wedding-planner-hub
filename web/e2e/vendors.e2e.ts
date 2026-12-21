import { expect, test } from "./fixtures";
import { signIn, signInAsSeed } from "./helpers";

// Spec 6.1 (#306). admin-2 holds Manage Setup without View Costs; the Super Admin holds everything.

test("a Manage Setup holder adds, edits and deactivates a vendor", async ({ page }) => {
  await signInAsSeed(page, "admin-2");
  await page.getByRole("link", { name: "Setup" }).click();
  await page.getByRole("link", { name: /^Vendors/ }).click();
  await expect(page).toHaveURL("/vendors");
  await expect(page.getByTestId("vendor").filter({ hasText: "South Coast Cabs" })).toBeVisible();

  const name = `Florist ${Date.now() % 100000}`;
  await page.getByRole("button", { name: "Add a vendor" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Kind").selectOption({ label: "Decorator" });
  await page.getByLabel("Cities (separate with commas)").fill("Chennai, Puducherry");
  await page.getByRole("button", { name: "Add vendor" }).click();
  const row = page.getByTestId("vendor").filter({ hasText: name });
  await expect(row.getByText("Decorator · Chennai, Puducherry")).toBeVisible();

  await row.getByRole("button", { name: `Edit ${name}` }).click();
  await row.getByRole("button", { name: "Deactivate" }).click();
  await expect(row.getByText("Inactive")).toBeVisible();
});

test("vehicle types: seats are checked, and the price shows only to someone with View Costs", async ({ page }) => {
  await signInAsSeed(page, "admin-2");
  await page.goto("/vehicle-types");
  await expect(page.getByTestId("vehicle-type").filter({ hasText: "Tempo Traveller" })).toContainText("12 seats");
  await expect(page.getByText(/Usual price/)).toHaveCount(0);
  await page.getByRole("button", { name: "Add a vehicle type" }).click();
  await expect(page.getByLabel(/Usual price per trip/)).toHaveCount(0);
  await page.getByLabel("Name", { exact: true }).fill("Nothing");
  await page.getByLabel("Seats").fill("0");
  await page.getByRole("button", { name: "Add vehicle type" }).click();
  await expect(page.getByRole("alert")).toContainText("at least 1 seat");
});

test("a Super Admin sees the usual price per trip", async ({ page }) => {
  await signIn(page);
  await page.goto("/vehicle-types");
  await expect(page.getByTestId("vehicle-type").filter({ hasText: "SUV" })).toContainText("Usual price ₹4,000 per trip");
});

test("a Manage Bookings holder gets no Vendors section and a stale link says no permission", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  await page.getByRole("link", { name: "Setup" }).click();
  await expect(page.getByRole("link", { name: /^Vendors/ })).toHaveCount(0);
  await page.goto("/vendors");
  await expect(page.getByText(/You don't have permission to do this/)).toBeVisible();
});

import { expect, test } from "./fixtures";
import { signInAsSeed } from "./helpers";

// Spec 6.1 (#303). admin-2 holds Manage Setup (and Manage Bookings); admin-1 holds Manage Bookings only.

test("a Manage Setup holder adds a place from search, types one the search can't find, pins it from a link and merges a duplicate", async ({ page }) => {
  await signInAsSeed(page, "admin-2");
  await page.getByRole("link", { name: "Setup" }).click();
  await page.getByRole("link", { name: /^Places/ }).click();
  await expect(page).toHaveURL("/places");
  await expect(page.getByRole("heading", { name: "Chennai" })).toBeVisible();
  await expect(page.getByTestId("place").filter({ hasText: "Chennai Central" }).getByText("Google pin")).toBeVisible();

  // Search and pick: the same place picked twice is one Place.
  await page.getByRole("button", { name: "Add a place" }).click();
  await page.getByLabel("Search for a place").fill("Mysuru Junc");
  await page.getByRole("button", { name: /^Mysuru Junction/ }).click();
  await expect(page.getByTestId("place").filter({ hasText: "Mysuru Junction" })).toHaveCount(1);
  await page.getByRole("button", { name: "Add a place" }).click();
  await page.getByLabel("Search for a place").fill("Mysuru Junc");
  await page.getByRole("button", { name: /^Mysuru Junction/ }).click();
  await expect(page.getByTestId("place").filter({ hasText: "Mysuru Junction" })).toHaveCount(1);

  // Typed: unpinned until pinned from a pasted link.
  const name = `Cousin's farm ${Date.now() % 100000}`;
  await page.getByRole("button", { name: "Add a place" }).click();
  await page.getByRole("button", { name: "Can't find it" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("City", { exact: true }).fill("Hosur");
  await page.getByRole("button", { name: "Add this place" }).click();
  const row = page.getByTestId("place").filter({ hasText: name });
  await expect(row.getByText("Unpinned")).toBeVisible();

  await row.getByRole("button", { name: `Edit ${name}` }).click();
  await row.getByLabel("Pin from a map link or latitude, longitude").fill("not a pin");
  await row.getByRole("button", { name: "Pin from link" }).click();
  await expect(row.getByRole("alert")).toContainText("couldn't read that pin");
  await row.getByLabel("Pin from a map link or latitude, longitude").fill("https://www.google.com/maps/@12.74,77.82,15z");
  await row.getByRole("button", { name: "Pin from link" }).click();
  await expect(row.getByText("Hand pin")).toBeVisible();

  // Merge the typed place into the searched one (Manage Setup).
  await row.getByLabel("Merge into").selectOption({ label: "Mysuru Junction (Mysuru)" });
  await row.getByRole("button", { name: "Merge", exact: true }).click();
  await row.getByRole("button", { name: "Yes, merge" }).click();
  await expect(page.getByTestId("place").filter({ hasText: name })).toHaveCount(0);
});

test("a Manage Bookings holder reaches only the Unpinned queue, can pin there, and has no merge", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  await page.getByRole("link", { name: "Setup" }).click();
  await expect(page.getByRole("link", { name: /^Places/ })).toHaveCount(0);
  // A place of this run's own, so the test can run again against the same database.
  const made = await page.request.post("/api/places", { data: { name: `Guest house ${Date.now() % 100000}`, city: "Puducherry", kind: "hotel" } });
  expect(made.status()).toBe(201);
  const guestName = (await made.json()).name as string;
  await page.getByRole("link", { name: /Unpinned queue/ }).click();
  await expect(page).toHaveURL("/places/unpinned");

  const guestHouse = page.getByTestId("place").filter({ hasText: guestName });
  await expect(guestHouse).toBeVisible();
  await guestHouse.getByRole("button", { name: `Edit ${guestName}` }).click();
  await expect(guestHouse.getByRole("button", { name: "Merge", exact: true })).toHaveCount(0);
  await guestHouse.getByLabel("Pin from a map link or latitude, longitude").fill("11.93, 79.83");
  await guestHouse.getByRole("button", { name: "Pin from link" }).click();
  await expect(guestHouse.getByText("Hand pin")).toBeVisible();
});

test("a Coordinator has no Setup and a stale Places link says they don't have permission", async ({ page }) => {
  await signInAsSeed(page, "coordinator-1");
  await page.goto("/places");
  await expect(page.getByText(/You don't have permission to do this/)).toBeVisible();
});

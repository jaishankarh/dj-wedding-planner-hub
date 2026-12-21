import { expect, test } from "./fixtures";
import { signIn, signInAsSeed } from "./helpers";

// Spec 6.1 (#305). admin-2 holds Manage Setup (no View Costs); admin-1 holds Manage Bookings only; the seed Super Admin holds everything.

test("a Manage Setup holder adds a Hotel from a Place, adds a Room Type, holds a run of nights and edits one", async ({ page }) => {
  await signInAsSeed(page, "admin-2");
  await page.getByRole("link", { name: "Setup" }).click();
  await page.getByRole("link", { name: /^Hotels/ }).click();
  await expect(page).toHaveURL("/hotels");
  await expect(page.getByRole("heading", { name: "Puducherry" })).toBeVisible();

  // A Hotel from a typed Place of this run's own, so the test can run again against the same database.
  const hotelName = `Seaview Inn ${Date.now() % 100000}`;
  await page.getByRole("button", { name: "Add a Hotel" }).click();
  await page.getByRole("button", { name: "Can't find it" }).click();
  await page.getByLabel("Name", { exact: true }).fill(hotelName);
  await page.getByLabel("City", { exact: true }).fill("Puducherry");
  await page.getByRole("button", { name: "Add this place" }).click();
  const card = page.getByTestId("hotel").filter({ hasText: hotelName });
  await expect(card.getByRole("button", { name: `Open ${hotelName}` })).toBeVisible();
  await card.getByLabel("ID required at check-in").check();
  await card.getByRole("button", { name: "Save Hotel" }).click();
  await expect(card.getByRole("status")).toHaveText("Saved.");

  await card.getByRole("button", { name: "Add a Room Type" }).click();
  await card.getByLabel("Room Type name").fill("Sea view double");
  await card.getByLabel("Sleeps", { exact: true }).fill("3");
  await card.getByLabel("Max occupancy").fill("2");
  await card.getByRole("button", { name: "Add Room Type" }).click();
  await expect(card.getByRole("alert")).toContainText("Max occupancy can't be lower");
  await card.getByLabel("Max occupancy").fill("4");
  await card.getByLabel("AC", { exact: true }).check();
  await card.getByRole("button", { name: "Add Room Type" }).click();
  const room = card.getByTestId("room-type").filter({ hasText: "Sea view double" });
  await expect(room).toContainText("Sleeps 3, up to 4");
  await expect(room).not.toContainText("₹");

  await room.getByRole("button", { name: "Room Block for Sea view double" }).click();
  await room.getByLabel("First night").fill("2027-02-11");
  await room.getByLabel("Last night").fill("2027-02-13");
  await room.getByLabel("Rooms held each night").fill("5");
  await room.getByLabel("Release date").fill("2027-02-12");
  await room.getByRole("button", { name: "Hold these nights" }).click();
  await expect(room.getByRole("alert")).toContainText("release date can't be after the night");
  await room.getByLabel("Release date").fill("2027-01-20");
  await room.getByRole("button", { name: "Hold these nights" }).click();
  await expect(room.getByTestId("block-night")).toHaveCount(3);

  await room.getByTestId("block-night").nth(1).getByRole("button", { name: /^Edit / }).click();
  await room.getByLabel("Rooms held this night").fill("2");
  await room.getByRole("button", { name: "Save this night" }).click();
  await expect(room.getByTestId("block-night").nth(1)).toContainText("2 rooms");
  await expect(room.getByTestId("block-night").nth(0)).toContainText("5 rooms");
});

test("the Super Admin sees and sets prices that a Manage Setup holder never sees", async ({ page }) => {
  await signIn(page);
  await page.goto("/hotels");
  const card = page.getByTestId("hotel").filter({ hasText: "Promenade Heritage Hotel" });
  await card.getByRole("button", { name: "Open Promenade Heritage Hotel" }).click();
  await expect(card.getByTestId("room-type").filter({ hasText: "Garden Suite" })).toContainText("₹");
  await card.getByRole("button", { name: "Edit Garden Suite" }).click();
  await expect(card.getByLabel("Usual price per night (₹)")).toBeVisible();
});

test("a Manage Bookings holder reads Hotels but cannot change them", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  await page.goto("/hotels");
  await expect(page.getByText(/Manage Setup is needed to change them/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a Hotel" })).toHaveCount(0);
  await page.getByRole("button", { name: "Open Promenade Heritage Hotel" }).click();
  await expect(page.getByTestId("room-type").first()).not.toContainText("₹");
  await expect(page.getByRole("button", { name: "Add a Room Type" })).toHaveCount(0);
});

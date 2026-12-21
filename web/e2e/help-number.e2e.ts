import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// Spec 5.1 (#273): the Help Number, set in Setup and shown on the "link not found" page.
// The seed wedding's Help Number is invented (api/src/wedding_api/seed_data.py: SEED_HELP_NUMBER).

const BROKEN = `#${"A".repeat(22)}`; // token-shaped, never issued

test("the link-not-found page shows the Help Number as a tap-to-call line", async ({ page }) => {
  await page.goto(`/h${BROKEN}`);

  await expect(page.getByRole("heading", { name: "This link doesn't work" })).toBeVisible();
  const call = page.getByRole("link", { name: "+91 90000 00999" });
  await expect(call).toHaveAttribute("href", "tel:+919000000999");
  await expect(page.getByText("Can't get in? Call Seema Helpwell on")).toBeVisible();
});

test("the link-not-found page and its Help Number line are in Kannada when asked", async ({ page }) => {
  await page.goto(`/h?lang=kn${BROKEN}`);

  await expect(page.getByRole("heading", { name: "[ಕ] This link doesn't work" })).toBeVisible();
  await expect(page.getByText("[ಕ] Can't get in? Call Seema Helpwell on")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "kn");
});

test("a Manage Setup holder changes the Help Number and the next Guest sees the new one", async ({ page, browser }) => {
  await signIn(page, "/help-number");
  await expect(page.getByLabel("Name")).toHaveValue("Seema Helpwell");

  await page.getByLabel("Name").fill("Ravi Helpkumar");
  await page.getByLabel("Phone number").fill("098450 12345");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved. Guests now see Ravi Helpkumar, +91 98450 12345.");

  const guest = await (await browser.newContext()).newPage();
  await guest.goto(`/h${BROKEN}`);
  await expect(guest.getByRole("link", { name: "+91 98450 12345" })).toHaveAttribute("href", "tel:+919845012345");

  // Put the seed's back, so the other tests and the screenshots keep it.
  await page.getByLabel("Name").fill("Seema Helpwell");
  await page.getByLabel("Phone number").fill("+919000000999");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved. Guests now see Seema Helpwell, +91 90000 00999.");
});

import { expect, test } from "./fixtures";
import { signIn, signInAsSeed } from "./helpers";

// Spec 3.1 (#181). admin-2 holds Manage Setup in the seed; coordinator-1 does not.

test("a Manage Setup holder opens Setup, adds a Ceremony with the Kind's city, and changes its Kind without moving it", async ({ page }) => {
  await signInAsSeed(page, "admin-2");
  await page.getByRole("link", { name: "Setup" }).click();
  await expect(page).toHaveURL("/setup");
  await expect(page.getByTestId("setup-c")).toBeVisible();
  await page.getByRole("link", { name: /Ceremonies/ }).click();
  await expect(page.getByTestId("ceremony").filter({ hasText: "Beach Party" })).toBeVisible();

  const name = `Sangeet ${Date.now() % 100000}`;
  await page.getByRole("link", { name: "Add a Ceremony" }).click();
  await page.getByLabel("Name").fill(name);
  await page.getByLabel(/Reception & Party/).check();
  await expect(page.getByTestId("new-city")).toHaveText("Puducherry");
  await page.getByRole("button", { name: "Add Ceremony" }).click();

  await expect(page.getByRole("heading", { name })).toBeVisible();
  const schedule = page.getByTestId("schedule");
  await expect(schedule).toContainText("Date to be announced");
  await expect(schedule).toContainText("Venue to be announced");
  await expect(schedule).toContainText("Puducherry");

  await page.getByRole("button", { name: "Edit name and Kind" }).click();
  await page.getByLabel(/Marriage/).check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toContainText("still in Puducherry");
  await expect(page.getByText("Marriage", { exact: true })).toBeVisible();
});

test("a Coordinator sees the programme but no Setup, and a stale Setup link says they don't have permission", async ({ page }) => {
  await signInAsSeed(page, "coordinator-1");
  await expect(page.getByRole("link", { name: "Ceremonies" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Setup" })).toHaveCount(0);

  await page.getByRole("link", { name: "Ceremonies" }).click();
  await expect(page.getByTestId("ceremony").first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Add a Ceremony" })).toHaveCount(0);

  await page.goto("/setup");
  await expect(page.getByText(/You don't have permission to do this/)).toBeVisible();
});

test("the Super Admin changes a Kind's default city: new Ceremonies take it, existing ones stay, and a Manage Setup holder can only read it", async ({ page, browser }) => {
  await signIn(page, "/setup");
  await page.getByRole("link", { name: /Ceremony Kinds/ }).click();
  await expect(page).toHaveURL("/ceremony-kinds");

  const reception = page.getByTestId("kind").filter({ hasText: "Reception & Party" });
  await reception.getByRole("button", { name: "Change the default city for Reception & Party" }).click();
  await reception.getByLabel("Default city for Reception & Party").fill("Chennai");
  await reception.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status")).toHaveText("New Reception & Party Ceremonies will start in Chennai. Existing Ceremonies have not moved.");
  await expect(page.getByTestId("kind-change").first()).toContainText("Reception & Party: Puducherry → Chennai");

  await page.goto("/ceremonies");
  await expect(page.getByTestId("ceremony").filter({ hasText: "Beach Party" })).toContainText("Puducherry");

  const holder = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(holder, "admin-2", "/ceremony-kinds");
  await expect(holder.getByTestId("kind").filter({ hasText: "Reception & Party" })).toContainText("Chennai");
  await expect(holder.getByText(/Only the Super Admin changes a Kind's default city/)).toBeVisible();

  await page.goto("/ceremony-kinds"); // back to the default, so the test can run again
  await reception.getByRole("button", { name: "Change the default city for Reception & Party" }).click();
  await reception.getByLabel("Default city for Reception & Party").fill("Puducherry");
  await reception.getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("kind-change").first()).toContainText("Chennai → Puducherry");
});

test("an Admin proposes a Schedule Change; the Super Admin checks before, after and reach, confirms, and everyone sees it", async ({ page, browser }) => {
  const venue = `Seed Dunes ${Date.now() % 100000}`;
  const admin = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(admin, "admin-1", "/ceremonies");
  await admin.getByTestId("ceremony").filter({ hasText: "Beach Party" }).click();
  await admin.getByRole("link", { name: "Propose a Schedule Change" }).click();
  await admin.getByLabel("Venue to be announced").uncheck();
  await admin.getByLabel("Venue", { exact: true }).fill(venue);
  await admin.getByLabel("Reason").fill("The families picked the beach lawn");
  await admin.getByRole("button", { name: "Propose" }).click();
  await expect(admin.getByRole("status")).toContainText("Proposed. The Super Admin will confirm it");

  await signIn(page);
  await page.getByRole("link", { name: "Schedule Changes" }).click();
  const card = page.getByTestId("schedule-change").filter({ hasText: venue });
  await expect(card).toContainText("Arvind Seedwell");
  await card.getByRole("link", { name: "Check and confirm" }).click();
  await expect(page.getByTestId("field-venue")).toHaveAttribute("data-changed", "true");
  await expect(page.getByTestId("field-venue")).toContainText(venue);
  await expect(page.getByTestId("reach")).toContainText("reaches no Household");
  await page.getByRole("button", { name: "Confirm Schedule Change" }).click();

  await expect(page.getByRole("heading", { name: "Beach Party" })).toBeVisible();
  await expect(page.getByTestId("schedule")).toContainText(venue);
  await expect(page.getByTestId("schedule-history").first()).toContainText(`→ ${venue}`);
  await admin.goto(new URL(page.url()).pathname);
  await expect(admin.getByTestId("schedule")).toContainText(venue);

  // Back to Venue to be announced, through the Super Admin's own change, so the test can run again.
  await page.getByRole("link", { name: "Change the schedule" }).click();
  await page.getByLabel("Venue to be announced").check();
  await page.getByRole("button", { name: "Check and confirm" }).click();
  await page.getByRole("button", { name: "Confirm Schedule Change" }).click();
  await expect(page.getByTestId("schedule")).toContainText("Venue to be announced");
});

// Spec 3.2 (#178). admin-1 holds Manage Invitations; inviter-1 holds Send to Circle; the seed's Muhurtham has a sample card and clip.

const TINY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
);

test("an Admin uploads an image to a Ceremony, sees it listed with a preview and copies its address; an Inviter sees it read-only", async ({ page, browser }) => {
  await signInAsSeed(page, "admin-1", "/ceremonies");
  await page.getByTestId("ceremony").filter({ hasText: "Mehendi" }).click();
  const section = page.getByTestId("assets-section");
  await expect(section.getByRole("note")).toContainText("Assets are public");

  const label = `Sample ${Date.now() % 100000}`;
  await section.getByLabel("File").setInputFiles({ name: "save-the-date.png", mimeType: "image/png", buffer: TINY_PNG });
  await section.getByLabel("Label").fill(label);
  await section.getByLabel("Image").check();
  await section.getByRole("button", { name: "Upload" }).click();

  await expect(page.getByRole("status")).toContainText("Uploaded");
  const asset = section.getByTestId("asset").filter({ hasText: label });
  await expect(asset).toContainText("Image · ");
  await expect(asset.getByRole("img", { name: `Preview of ${label}` })).toBeVisible();
  const address = await asset.getByRole("img").getAttribute("src");
  expect((await page.request.get(address!)).status()).toBe(200);
  await asset.getByRole("button", { name: `Copy address of ${label}` }).click();
  await expect(page.getByRole("status")).toContainText(label);

  const inviter = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(inviter, "inviter-1", new URL(page.url()).pathname);
  const theirs = inviter.getByTestId("assets-section").getByTestId("asset").filter({ hasText: label });
  await expect(theirs.getByRole("button", { name: /Copy address/ })).toBeVisible();
  await expect(inviter.getByLabel("File")).toHaveCount(0);

});

test("a file that is not what it says is refused and nothing is listed", async ({ page }) => {
  await signInAsSeed(page, "admin-1", "/ceremonies");
  await page.getByTestId("ceremony").filter({ hasText: "Mehendi" }).click();
  const section = page.getByTestId("assets-section");

  await section.getByLabel("File").setInputFiles({ name: "card.jpg", mimeType: "image/jpeg", buffer: Buffer.from("<html><body>not a picture</body></html>") });
  await section.getByLabel("Label").fill("Renamed web page");
  await section.getByRole("button", { name: "Upload" }).click();

  await expect(page.getByRole("alert").first()).toContainText("contents don't match");
  await expect(section.getByTestId("asset").filter({ hasText: "Renamed web page" })).toHaveCount(0);
});

test("a file over 4 MB is refused on the screen with a pointer to External Links, and sends nothing", async ({ page }) => {
  await signInAsSeed(page, "admin-1", "/ceremonies");
  await page.getByTestId("ceremony").filter({ hasText: "Mehendi" }).click();
  const section = page.getByTestId("assets-section");
  const sentUploads: string[] = [];
  page.on("request", (r) => r.method() === "POST" && r.url().includes("/assets") && sentUploads.push(r.url()));

  await section.getByLabel("File").setInputFiles({ name: "clip.mp4", mimeType: "video/mp4", buffer: Buffer.alloc(4 * 1024 * 1024 + 1) });
  await section.getByRole("button", { name: "Upload" }).click();

  await expect(page.getByRole("alert").first()).toContainText("over 4 MB");
  await expect(page.getByRole("alert").first()).toContainText("External Link");
  expect(sentUploads).toEqual([]);
});

// Spec 3.2 (#179): keeping assets right. Only the Super Admin sees Delete file.

test("an Admin sets a language and Shared by default, retires and restores a card; only the Super Admin can delete its file", async ({ page, browser }) => {
  const label = `Keep ${Date.now() % 100000}`;
  const admin = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(admin, "admin-1", "/ceremonies");
  await admin.getByTestId("ceremony").filter({ hasText: "Haldi" }).click();
  const section = admin.getByTestId("assets-section");
  await section.getByLabel("File").setInputFiles({ name: "kn.png", mimeType: "image/png", buffer: TINY_PNG });
  await section.getByLabel("Label").fill(label);
  await section.getByLabel("Language").first().selectOption("kn");
  await section.getByRole("button", { name: "Upload" }).click();
  const asset = section.getByTestId("asset").filter({ hasText: label });
  await expect(asset).toContainText("Kannada");

  await asset.getByRole("button", { name: `Make Shared by default: ${label}` }).click();
  await expect(asset).toContainText("Shared by default");
  await expect(asset.getByRole("button", { name: /Delete file/ })).toHaveCount(0);

  await asset.getByRole("button", { name: `Retire ${label}` }).click();
  const retired = section.getByTestId("retired-assets");
  await expect(retired.getByTestId("asset").filter({ hasText: label })).toContainText("Retired");
  const address = await retired.getByTestId("asset").filter({ hasText: label }).getByRole("img").getAttribute("src");
  expect((await admin.request.get(address!)).status()).toBe(200); // retired, still served
  await retired.getByRole("button", { name: `Restore ${label}` }).click();
  await expect(section.getByTestId("asset").filter({ hasText: label }).getByRole("button", { name: `Retire ${label}` })).toBeVisible();
  await section.getByRole("button", { name: `Retire ${label}` }).click();

  await signIn(page);
  await page.goto(new URL(admin.url()).pathname);
  const theirs = page.getByTestId("retired-assets").getByTestId("asset").filter({ hasText: label });
  await theirs.getByRole("button", { name: `Delete file ${label}` }).click();
  await expect(page.getByRole("alertdialog")).toContainText("stops working within the hour");
  await page.getByRole("button", { name: `Delete file for good: ${label}` }).click();
  await expect(theirs).toContainText("File deleted");
  expect((await page.request.get(address!)).status()).toBe(404);
});

test("an asset uploaded before a confirmed Schedule Change is flagged, and nothing is blocked", async ({ page, browser }) => {
  const label = `Flag ${Date.now() % 100000}`;
  const venue = `Flag Hall ${Date.now() % 100000}`;
  const admin = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(admin, "admin-1", "/ceremonies");
  await admin.getByTestId("ceremony").filter({ hasText: "Mehendi" }).click();
  const section = admin.getByTestId("assets-section");
  await section.getByLabel("File").setInputFiles({ name: "flag.png", mimeType: "image/png", buffer: TINY_PNG });
  await section.getByLabel("Label").fill(label);
  await section.getByRole("button", { name: "Upload" }).click();
  await expect(section.getByTestId("asset").filter({ hasText: label })).toBeVisible();
  await expect(section.getByTestId("asset").filter({ hasText: label })).not.toContainText("before the latest schedule change");

  await admin.getByRole("link", { name: "Propose a Schedule Change" }).click();
  await admin.getByLabel("Venue to be announced").uncheck();
  await admin.getByLabel("Venue", { exact: true }).fill(venue);
  await admin.getByLabel("Reason").fill("Moved to a bigger hall");
  await admin.getByRole("button", { name: "Propose" }).click();
  await signIn(page);
  await page.getByRole("link", { name: "Schedule Changes" }).click();
  await page.getByTestId("schedule-change").filter({ hasText: venue }).getByRole("link", { name: "Check and confirm" }).click();
  await page.getByRole("button", { name: "Confirm Schedule Change" }).click();
  await expect(page.getByTestId("schedule")).toContainText(venue);

  await admin.goto(new URL(page.url()).pathname);
  const flagged = admin.getByTestId("assets-section").getByTestId("asset").filter({ hasText: label });
  await expect(flagged).toContainText("Uploaded before the latest schedule change");
  await expect(flagged.getByRole("button", { name: `Copy address of ${label}` })).toBeEnabled();
  if (process.env.SCREENSHOT_DIR) await flagged.screenshot({ path: `${process.env.SCREENSHOT_DIR}/assets-schedule-flag.png` });
});

test("an Admin invites the Households of one home city to a Ceremony in bulk, after a preview", async ({ page }) => {
  await signInAsSeed(page, "admin-1");
  const city = `Bulkpur ${Date.now()}`;
  const made = await page.request.post("/api/households", {
    data: { name: `Bulk family ${Date.now()}`, default_side: "groom", home_city: city, guests: [{ name: "Bulk One" }, { name: "Bulk Two" }] },
  });
  expect(made.status()).toBe(201);
  await page.goto("/ceremonies/361d2875-59fc-539d-98a4-5d4fc923061f/invited"); // the seed's Haldi

  await page.getByLabel("Home city").fill(city);
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByTestId("bulk-preview")).toContainText("1 Household, 2 Guests");
  await page.getByRole("button", { name: "Invite 1 Household" }).click();
  await expect(page.getByText("Invited 1 Household.")).toBeVisible();
  await expect(page.getByTestId("invited-household").filter({ hasText: "Bulk family" })).toContainText("2 of 2 Guests");
});

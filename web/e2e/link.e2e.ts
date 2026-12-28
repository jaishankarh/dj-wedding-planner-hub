import { expect, test } from "./fixtures";
import { issueLink } from "./helpers";

// The link pages (Spec 0.2 #155, Spec 4.3 #195; ADR-030): the token is in the fragment and reaches the API only in X-Link-Token.

test("a Household Link opens its home, and the token goes only in the header", async ({ page }) => {
  const token = issueLink("household-001");
  const apiCalls: { url: string; header: string | null }[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/")) apiCalls.push({ url: r.url(), header: r.headers()["x-link-token"] ?? null });
  });

  await page.goto(`/h?lang=en#${token}`);

  await expect(page.getByRole("heading", { name: "Your Household" })).toBeVisible();
  const card = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "Muhurtham" }) });
  await expect(card).toContainText("Sunday, 14 February 2027");
  await expect(card).toContainText("Seed Palace Grounds, Bengaluru");
  const link = apiCalls.filter((c) => c.url.includes("/api/link/"));
  expect(link.length).toBeGreaterThan(0);
  expect(link.every((c) => c.header === token)).toBe(true);
  expect(apiCalls.every((c) => !c.url.includes(token))).toBe(true);
});

test("a Guest Link opens on its own Guest's Ceremonies", async ({ page }) => {
  await page.goto(`/g?lang=en#${issueLink("household-002", "guest-002-1")}`);

  const own = page.getByRole("region", { name: "Your Ceremonies" });
  await expect(own.getByRole("heading", { name: "Muhurtham" })).toBeVisible(); // their Individual Invitation
  await expect(own.getByRole("heading", { name: "Reception" })).toBeVisible();
});

test("the page switches to Kannada and stays there after a reload", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-001")}`);
  await expect(page.getByRole("heading", { name: "Ceremonies", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "ಕನ್ನಡ" }).click();

  await expect(page.getByRole("heading", { name: "[ಕ] Ceremonies" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "[ಕ] Muhurtham" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "kn");
  await page.reload();
  await expect(page.getByRole("heading", { name: "[ಕ] Muhurtham" })).toBeVisible();
});

test("a replaced link shows the friendly answer", async ({ page }) => {
  const old = issueLink("household-003");
  issueLink("household-003");

  await page.goto(`/h?lang=en#${old}`);

  await expect(page.getByRole("heading", { name: "This link doesn't work" })).toBeVisible();
});

test("a Household says who is coming, and it is still there after a reload", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-014")}`);

  await page.getByRole("button", { name: "Everyone is coming to everything" }).click();
  await expect(page.getByRole("status")).toHaveText("Changes not saved yet");
  await page.getByRole("button", { name: "Save answers" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved");

  await page.reload();
  const card = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "Reception" }) });
  await expect(card.getByRole("button", { name: "Attending", exact: true }).first()).toHaveAttribute("aria-pressed", "true");
  await expect(card).not.toContainText("Not answered yet");
});

test("a Guest who is coming says when, and asks for a stay the families will confirm", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-015")}`);
  await page.getByRole("button", { name: "Everyone is coming to everything" }).click();
  const answers = page.getByRole("button", { name: "Save answers" });
  if (await answers.isEnabled()) await answers.click(); // an earlier run may have saved them already

  const form = page.getByRole("region", { name: "Travel and stay" }).getByRole("group").first();
  await form.getByLabel("Arrival date").fill("2027-02-13");
  await form.getByLabel("Departure date").fill("2027-02-17");
  // Whatever an earlier run saved, choose the other first, so the test runs again against the same database.
  await form.getByRole("button", { name: "Please arrange it for us" }).click();
  if (await form.getByRole("button", { name: "Save travel and stay" }).isDisabled()) {
    await form.getByRole("button", { name: "Not needed" }).click();
    await form.getByRole("button", { name: "Save travel and stay" }).click();
    await expect(form.getByRole("button", { name: "Save travel and stay" })).toBeDisabled();
    await form.getByRole("button", { name: "Please arrange it for us" }).click();
  }
  await form.getByRole("button", { name: "Save travel and stay" }).click();
  await expect(form).toContainText("Requested. The families will confirm.");

  await page.reload();
  await expect(page.getByRole("region", { name: "Travel and stay" }).getByRole("group").first()).toContainText("Requested. The families will confirm.");
});

test("a Guest asks for one leg of their journey to be arranged", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-015")}`);
  await page.getByRole("button", { name: "Everyone is coming to everything" }).click();
  const answers = page.getByRole("button", { name: "Save answers" });
  if (await answers.isEnabled()) await answers.click(); // an earlier run may have saved them already

  const leg = page.getByRole("group", { name: /^Journey for / }).first().getByRole("group").first();
  const journey = page.getByRole("group", { name: /^Journey for / }).first();
  const save = journey.getByRole("button", { name: "Save journey" });
  // Whatever an earlier run saved, choose the other first, so the test runs again against the same database.
  await leg.getByRole("button", { name: "Please arrange it for us" }).click();
  if (await save.isDisabled()) {
    await leg.getByRole("button", { name: "Not needed" }).click();
    await save.click();
    await expect(save).toBeDisabled();
    await leg.getByRole("button", { name: "Please arrange it for us" }).click();
  }
  await save.click();
  await expect(leg).toContainText("Requested. The families will confirm.");

  await page.reload();
  await expect(leg).toContainText("Requested. The families will confirm.");
});

test("a Guest asks for a local ride with a place and time", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-015")}`);
  await page.getByRole("button", { name: "Everyone is coming to everything" }).click();
  const answers = page.getByRole("button", { name: "Save answers" });
  if (await answers.isEnabled()) await answers.click(); // an earlier run may have saved them already

  const card = page.getByRole("group", { name: /^Local rides for / }).first();
  const ride = card.getByRole("group", { name: /: When you arrive$/ }).first();
  const save = card.getByRole("button", { name: "Save local rides" });
  // Whatever an earlier run saved, choose the other first, so the test runs again against the same database.
  if ((await ride.getByRole("button", { name: "Needed", exact: true }).getAttribute("aria-pressed")) === "true") {
    await ride.getByRole("button", { name: "Not needed" }).click();
    await save.click();
    await expect(save).toBeDisabled();
  }
  await ride.getByRole("button", { name: "Needed", exact: true }).click();
  await ride.getByLabel("Where to pick you up").fill("Fakepur Junction, main gate");
  await ride.getByLabel("Arrival time").fill("06:45");
  await save.click();
  await expect(ride).toContainText("Requested. The families will confirm.");

  await page.reload();
  await expect(ride.getByLabel("Where to pick you up")).toHaveValue("Fakepur Junction, main gate");
});

test("a journey choice made while the save is on its way stays, to be saved next", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-015")}`);
  await page.getByRole("button", { name: "Everyone is coming to everything" }).click();
  const answers = page.getByRole("button", { name: "Save answers" });
  if (await answers.isEnabled()) await answers.click(); // an earlier run may have saved them already

  const journey = page.getByRole("group", { name: /^Journey for / }).first();
  const leg = journey.getByRole("group").first();
  const save = journey.getByRole("button", { name: "Save journey" });
  const choose = (name: string) => leg.getByRole("button", { name }).click();
  // Whatever an earlier run saved, there is something to send.
  await choose("We'll arrange our own");
  if (await save.isDisabled()) await choose("Please arrange it for us");

  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/api/link/rsvp/guests/*/travel", async (route) => {
    await held;
    await route.continue();
  }, { times: 1 });
  await save.click();
  await choose("Not needed");
  await expect(save).toBeDisabled();
  release();

  await expect(journey.getByRole("status")).toHaveText("Changes not saved yet");
  await expect(leg.getByRole("button", { name: "Not needed" })).toHaveAttribute("aria-pressed", "true");
  await save.click();
  await expect(journey.getByRole("status")).toHaveText("Saved");
  await page.reload();
  await expect(leg.getByRole("button", { name: "Not needed" })).toHaveAttribute("aria-pressed", "true");
});

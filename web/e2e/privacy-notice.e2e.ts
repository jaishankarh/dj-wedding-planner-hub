import { expect, test } from "./fixtures";
import { issueLink, signIn } from "./helpers";

// The Privacy Notice as the first screen of a link (Spec 4.1, #207), on the production build under the CSP.
// The seed's household-008 hasn't accepted it and household-009 accepted an older version; neither is
// accepted here, so every run finds them the same. Accepting is tried on a Household made for the run.

test("a new Household Link opens on the notice, and the invitation follows I agree", async ({ page }) => {
  await signIn(page);
  const household = await page.request.post("/api/households", { data: { name: "Noticeready family", default_side: "bride" } });
  expect(household.status()).toBe(201);
  const { id } = (await household.json()) as { id: string };
  expect((await page.request.post(`/api/households/${id}/guests`, { data: { name: "Nila Noticeready" } })).status()).toBe(201);
  const { link } = (await (await page.request.post(`/api/households/${id}/links`, { data: {} })).json()) as { link: string };
  const address = new URL(link);

  await page.goto(`/h?lang=en#${address.hash.slice(1)}`);
  await expect(page.getByRole("heading", { name: "Privacy Notice" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Noticeready family" })).not.toBeVisible();

  await page.getByRole("button", { name: "Read more" }).click();
  await expect(page.getByRole("heading", { name: "Services that handle it" })).toBeVisible();
  await page.getByRole("button", { name: "Back" }).first().click();
  await page.getByRole("button", { name: "I agree" }).click();

  await expect(page.getByRole("heading", { name: "Noticeready family" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Noticeready family" })).toBeVisible();
});

test("declining shows how to reach the families, and switching language keeps the notice", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-008")}`);

  await page.getByRole("button", { name: "I don't agree" }).click();
  await expect(page.getByRole("heading", { name: "Nothing has been saved" })).toBeVisible();
  await expect(page.getByRole("link", { name: "family@seed.invalid" })).toBeVisible();

  await page.getByRole("button", { name: "ಕನ್ನಡ" }).click();
  await page.getByRole("button", { name: "Read the notice again" }).click();
  await expect(page.getByRole("heading", { name: "[ಕ] Privacy Notice" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "kn");
});

test("a Household that accepted an older notice is told it was updated", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-009")}`);

  await expect(page.getByRole("heading", { name: "We've updated our Privacy Notice" })).toBeVisible();
  await expect(page.getByText("We have added that bills")).toBeVisible();
});

test("the families the Super Admin names are named in the notice on a link", async ({ page, browser }) => {
  await signIn(page, "/settings");
  const names = page.getByLabel("Families' names");
  await names.fill("the Testwani and Placeholder families");
  await page.getByRole("button", { name: "Save families' names" }).click();
  await expect(page.getByRole("status")).toHaveText("Saved.");
  await expect(page.getByText("Privacy Notice not ready: name the families")).not.toBeVisible();

  const guest = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await guest.goto(`/h?lang=en#${issueLink("household-008")}`);
  await expect(guest.getByText("on behalf of the Testwani and Placeholder families.")).toBeVisible();

  await names.fill(""); // back to unnamed, so every run starts the same
  await page.getByRole("button", { name: "Save families' names" }).click();
  await expect(page.getByText("Privacy Notice not ready: name the families")).toBeVisible();
});

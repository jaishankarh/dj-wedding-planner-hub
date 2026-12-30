import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// Consent at the point of use on a link (Spec 4.1, #210), on the production build under the CSP: a
// Household made for the run adds a Health Note after the consent step, sees only that one is saved,
// and takes it back from Your consents.

test("a Household Link adds a Health Note after consenting, then takes it back", async ({ page }) => {
  await signIn(page);
  const household = await page.request.post("/api/households", { data: { name: "Noteready family", default_side: "bride" } });
  const { id } = (await household.json()) as { id: string };
  expect((await page.request.post(`/api/households/${id}/guests`, { data: { name: "Nila Noteready" } })).status()).toBe(201);
  const { link } = (await (await page.request.post(`/api/households/${id}/links`, { data: {} })).json()) as { link: string };

  await page.goto(`/h?lang=en#${new URL(link).hash.slice(1)}`);
  await page.getByRole("button", { name: "I agree" }).click();
  await page.getByRole("button", { name: "Add a Health Note for Nila Noteready" }).click();
  await expect(page.getByText("every look is recorded")).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Diabetic" })).toHaveCount(0);
  await page.getByRole("button", { name: "I agree" }).click();
  await page.getByRole("checkbox", { name: "Diabetic" }).check();
  await page.getByRole("button", { name: "Save Health Note" }).click();
  await expect(page.getByText("A Health Note is saved for Nila Noteready.")).toBeVisible();

  const consents = page.getByRole("region", { name: "Your consents" });
  await consents.getByRole("button", { name: "Take back Health Note for Nila Noteready" }).click();
  await consents.getByRole("button", { name: "Yes, take it back" }).click();
  await expect(consents.getByText("Taken back on")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a Health Note for Nila Noteready" })).toBeVisible();
});

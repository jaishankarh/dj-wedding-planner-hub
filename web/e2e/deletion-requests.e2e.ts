import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// Delete our details (Spec 4.1, #212) on the production build under the CSP: a Household asks on its
// link and cancels, asks again, and the Super Admin closes the request. On a Household made for the run.

test("a Household asks to be deleted, cancels, asks again, and the Super Admin closes it", async ({ page }) => {
  const name = `Leaving family ${Date.now()}`;
  await signIn(page);
  const household = await page.request.post("/api/households", { data: { name, default_side: "bride" } });
  expect(household.status()).toBe(201);
  const { id } = (await household.json()) as { id: string };
  expect((await page.request.post(`/api/households/${id}/guests`, { data: { name: "Lila Leaving" } })).status()).toBe(201);
  const { link } = (await (await page.request.post(`/api/households/${id}/links`, { data: {} })).json()) as { link: string };

  await page.goto(`/h?lang=en#${new URL(link).hash.slice(1)}`);
  await page.getByRole("button", { name: "I agree" }).click();
  await page.getByRole("button", { name: "Delete our details" }).click();
  await page.getByRole("button", { name: "Ask to delete our details" }).click();
  await expect(page.getByRole("heading", { name: /^Deletion requested on / })).toBeVisible();

  await page.getByRole("button", { name: "Cancel request" }).click();
  await page.getByRole("button", { name: "Delete our details" }).click();
  await page.getByRole("button", { name: "Ask to delete our details" }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: /^Deletion requested on / })).toBeVisible();

  await page.goto("/");
  await page.getByRole("link", { name: "Deletion Requests" }).click();
  const waiting = page.getByTestId("deletion-request").filter({ hasText: name }).filter({ hasText: "Waiting" });
  await waiting.getByRole("button", { name: `Close ${name} without erasing` }).click();
  await page.getByLabel("Note (staff only)").fill("They changed their minds.");
  await page.getByRole("button", { name: "Close request" }).click();
  await expect(page.getByRole("status")).toHaveText("Closed the request. Nothing was erased.");
  await expect(waiting).toHaveCount(0);
});

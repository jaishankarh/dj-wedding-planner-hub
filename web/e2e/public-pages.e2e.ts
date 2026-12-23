import { expect, test } from "./fixtures";

// The public home and privacy pages (#378): signed out, under the production CSP, on a 390 px phone.

test("a stranger reads what the site is, moves to the privacy page and back, and nothing overflows", async ({ page }) => {
  const api: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/")) api.push(path);
  });
  const fits = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);

  await page.goto("/?lang=en");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Deepa");
  await expect(page.getByRole("link", { name: /@/ })).toBeVisible();
  await expect(page).toHaveURL("/?lang=en"); // not bounced to sign in
  await fits();

  await page.getByRole("link", { name: "Privacy" }).click();
  await expect(page).toHaveURL("/privacy?lang=en");
  await expect(page.getByRole("heading", { level: 1, name: "Privacy" })).toBeVisible();
  await fits();

  await page.getByRole("link", { name: "Home" }).click();
  await expect(page).toHaveURL("/?lang=en");

  // Only the address, the session check and fixed page text are asked for: nothing about the wedding.
  expect([...new Set(api)].filter((p) => !["/api/auth/me", "/api/public-contact", "/api/client-errors"].includes(p))).toEqual([]);
});

test("the pages follow the language picked, and the sign-in link works", async ({ page }) => {
  await page.goto("/privacy?lang=en");
  await page.getByRole("button", { name: "ಕನ್ನಡ" }).click();
  await expect(page).toHaveURL("/privacy?lang=kn");
  await expect(page.locator("html")).toHaveAttribute("lang", "kn");

  await page.goto("/?lang=en");
  await page.getByRole("link", { name: "Staff sign-in" }).click();
  await expect(page).toHaveURL("/sign-in");
});

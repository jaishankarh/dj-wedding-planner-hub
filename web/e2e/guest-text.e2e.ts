import { expect, test } from "@playwright/test";

// Spec 4.2 (#164): the Guest page frame through the dev-only preview.

test("the preview shows catalogue text and every language in its own script", async ({ page }) => {
  await page.goto("/dev/guest-text");

  await expect(page.getByRole("button", { name: "Save answers" })).toBeVisible();
  for (const name of ["English", "ಕನ್ನಡ", "தமிழ்", "हिन्दी"]) await expect(page.getByRole("link", { name })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
});

test("a language from the address sets <html lang> and its fonts come from the app's own origin", async ({ page, baseURL }) => {
  const fonts: string[] = [];
  page.on("request", (request) => {
    if (request.resourceType() === "font") fonts.push(request.url());
  });
  await page.goto("/dev/guest-text?lang=kn");
  await expect(page.locator("html")).toHaveAttribute("lang", "kn");
  await page.evaluate(() => document.fonts.ready);
  await page.getByRole("link", { name: "ಕನ್ನಡ" }).waitFor();
  await page.evaluate(() => document.fonts.load('16px "Noto Sans Kannada"', "ಕನ್ನಡ"));

  expect(fonts.length).toBeGreaterThan(0);
  for (const url of fonts) expect(new URL(url).origin).toBe(new URL(baseURL!).origin);
});

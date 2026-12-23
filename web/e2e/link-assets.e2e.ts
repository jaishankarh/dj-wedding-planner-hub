import { expect, test } from "./fixtures";
import { issueLink } from "./helpers";

// Ceremony Assets and External Links on the link pages (Spec 4.3, #206), on the production build under the exact
// CSP (fixtures.ts fails on any violation). household-005 is invited to the Muhurtham and the Reception: the clip and
// links are the Muhurtham's, the card the Reception's (the `assets-retired` route retires the Muhurtham's).

test("a Household Link shows its Ceremonies' card, clip and links", async ({ page }) => {
  await page.goto(`/h?lang=en#${issueLink("household-005")}`);
  const muhurtham = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "Muhurtham" }) });

  const reception = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "Reception", exact: true }) });

  const card = reception.getByRole("img", { name: "Invitation card" });
  await card.scrollIntoViewIfNeeded(); // it loads lazily
  await expect.poll(() => card.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);

  const clip = muhurtham.locator("video");
  await expect(clip).toHaveAttribute("preload", "none");
  await expect(clip).not.toHaveAttribute("autoplay");
  expect(await clip.evaluate((video: HTMLVideoElement) => video.paused)).toBe(true);
  // Asked to load, the clip is fetched from the app's own origin under `default-src 'self'`. Playwright's Chromium
  // may not decode MP4, so only the fetch is checked; do this last for the video, as a failed decode shows a link.
  const src = (await clip.getAttribute("src"))!;
  const [fetched] = await Promise.all([
    page.waitForResponse((response) => response.url().endsWith(src)),
    clip.evaluate((video: HTMLVideoElement) => video.load()),
  ]);
  expect(fetched.ok()).toBe(true);

  await expect(muhurtham.getByRole("link", { name: "Watch live" })).toHaveAttribute("href", /^https:\/\/.*\.invalid/);
  await expect(muhurtham.getByRole("link", { name: "Photo album" })).toHaveAttribute("href", /^https:\/\/.*\.invalid/);
});

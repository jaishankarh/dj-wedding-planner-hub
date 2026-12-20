// Renders the home-screen icons (web/public/icons) from the monogram below, with the
// pinned Playwright Chromium: `node scripts/make-icons.mjs public/icons`. The name and icon
// are a family choice (#120); change the letters or colour here, re-run, commit the PNGs.
import { chromium } from "@playwright/test";
const out = process.argv[2];
const svg = (size, maskable) => `<html><body style="margin:0"><svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 512 512">
  <rect width="512" height="512" ${maskable ? "" : 'rx="96"'} fill="#be123c"/>
  <text x="256" y="256" dy="0.35em" text-anchor="middle" font-family="Georgia, 'DejaVu Serif', serif" font-size="${maskable ? 170 : 230}" font-weight="700" fill="#fff7ed">DJ</text>
</svg></body></html>`;
const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
for (const [name, size, maskable] of [["icon-192.png", 192, false], ["icon-512.png", 512, false], ["icon-maskable-512.png", 512, true], ["apple-touch-icon.png", 180, true]]) {
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(svg(size, maskable));
  await page.locator("svg").screenshot({ path: `${out}/${name}`, omitBackground: true });
}
await browser.close();

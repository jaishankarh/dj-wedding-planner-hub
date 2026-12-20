import { execFileSync } from "node:child_process";
import { createReadStream, existsSync, mkdtempSync, statSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";
import { docsHeaders } from "../headers";
import { expect, test } from "./fixtures";

// The docs site (ADR-026) under its own Content Security Policy (#152, the "docs" entry of
// security/headers.json): the real build, served with the headers CloudFront sends, loads with
// no violation, draws its Mermaid diagram and searches. Fixtures.ts fails any violation.

const TYPES: Record<string, string> = {
  ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".map": "application/json",
};

let server: Server;
let base = "";

test.beforeAll(async () => {
  const work = mkdtempSync(join(tmpdir(), "docs-csp-"));
  const root = join(work, "hosted"); // `assemble` empties its target, so the builds go beside it
  execFileSync("bash", ["../scripts/dev/docs.sh", "assemble", root], { env: { ...process.env, DOCS_OUT: join(work, "build") }, stdio: "ignore" });
  server = createServer((req, res) => {
    const path = normalize(decodeURIComponent((req.url ?? "/").split("?")[0])).replace(/^(\.\.[/\\])+/, "");
    let file = join(root, path);
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
    if (!file.startsWith(root) || !existsSync(file)) {
      res.writeHead(404, docsHeaders()).end("not found");
      return;
    }
    res.writeHead(200, { ...docsHeaders(), "Content-Type": TYPES[extname(file)] ?? "application/octet-stream" });
    createReadStream(file).pipe(res);
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  base = `http://127.0.0.1:${typeof address === "object" && address ? address.port : 0}`;
});

test.afterAll(async () => {
  await new Promise((resolve) => server.close(resolve));
});

test("the docs home and a manual load with no violation and the theme works", async ({ page }) => {
  await page.goto(`${base}/`);
  await expect(page.locator("h1").first()).toBeVisible();
  await page.goto(`${base}/manuals/`);
  await expect(page.locator("h1").first()).toBeVisible();
  expect(await page.evaluate(() => typeof (window as unknown as { __md_scope?: unknown }).__md_scope)).toBe("object"); // the externalised inline script ran
});

test("a page with a Mermaid diagram draws it", async ({ page }) => {
  await page.goto(`${base}/developer/architecture/`);
  await expect(page.locator("div.mermaid").first()).toBeVisible();
  const drawn = await page.evaluate(() => document.querySelector("div.mermaid")?.shadowRoot === null); // closed shadow root: null from outside
  expect(drawn).toBe(true);
  expect(await page.locator("div.mermaid").first().evaluate((el) => el.getBoundingClientRect().height)).toBeGreaterThan(50);
});

test("search opens and answers", async ({ page }) => {
  await page.goto(`${base}/`);
  await page.locator("label[for=__search]").first().click();
  await page.getByPlaceholder("Search").first().fill("glossary");
  await expect(page.locator(".md-search-result__item").first()).toBeVisible({ timeout: 10_000 });
});

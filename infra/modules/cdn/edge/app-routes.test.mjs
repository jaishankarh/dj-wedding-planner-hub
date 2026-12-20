// The app distribution's viewer-request function (ticket #101), offline, against a table
// of paths. Run: node --test infra/modules/cdn/edge/app-routes.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";

const { handler } = createRequire(import.meta.url)("./app-routes.js");

// [path the phone asks for, path CloudFront fetches from the bucket]
const SHELL = "/index.html";
const table = [
  // Screens of the app: a deep link or a refresh gets the app shell.
  ["/people", SHELL],
  ["/sign-in", SHELL],
  ["/status", SHELL],
  ["/my-access", SHELL],
  // Magic Links (ADR-030): the token is in the fragment, which never reaches CloudFront.
  ["/h", SHELL],
  ["/g", SHELL],
  ["/people/", SHELL],
  ["/people/7a3f/edit", SHELL],
  ["/v1.2/people", SHELL],
  ["/", SHELL],
  ["/apiary", SHELL],
  ["/apis/x", SHELL],
  // Files keep their own path, so a missing asset is still a real error.
  ["/index.html", "/index.html"],
  ["/config.json", "/config.json"],
  ["/assets/index-3f9a.js", "/assets/index-3f9a.js"],
  ["/assets/missing.css", "/assets/missing.css"],
  ["/favicon.ico", "/favicon.ico"],
  ["/.well-known/assetlinks.json", "/.well-known/assetlinks.json"],
  // The API is never rewritten, so its errors keep their status.
  ["/api", "/api"],
  ["/api/", "/api/"],
  ["/api/health", "/api/health"],
  ["/api/people", "/api/people"],
  ["/api/auth/verify", "/api/auth/verify"],
  ["/api/no-such-route", "/api/no-such-route"],
  // Ceremony Assets (Spec 3.2) are files at permanent addresses, never the app shell,
  // even without an extension: a deleted one must answer 403/404, not a screen.
  ["/ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/wedding-card.png", "/ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/wedding-card.png"],
  ["/ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/card", "/ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/card"],
  ["/ceremony-assets/", "/ceremony-assets/"],
  ["/ceremony-assetsx/a", SHELL],
];

for (const [asked, fetched] of table) {
  test(`${asked} -> ${fetched}`, () => {
    const request = { method: "GET", uri: asked, querystring: { next: { value: "%2Fpeople" } }, headers: {}, cookies: {} };
    const result = handler({ request: structuredClone(request) });
    assert.equal(result.uri, fetched);
    assert.deepEqual({ ...result, uri: asked }, request, "nothing but the path changes (query, headers, cookies, method)");
  });
}

test("stays inside CloudFront Functions' limits (cloudfront-js-2.0, under 10 KB, no require)", () => {
  const source = readFileSync(new URL("./app-routes.js", import.meta.url), "utf8");
  assert.ok(Buffer.byteLength(source) < 10 * 1024);
  assert.doesNotMatch(source, /require\(/);
  assert.match(source, /^function handler\(event\)/m, "CloudFront calls a top-level function named handler");
});

// The edge function as a pure function (seam 3), against passes signed by the Python signer.
// Run: node --test docs-site/edge
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";

const { decide } = createRequire(import.meta.url)("./edge.js");
const vectors = JSON.parse(readFileSync(new URL("./vectors.json", import.meta.url), "utf8"));

for (const { name, request, expect } of vectors.cases) {
  test(name, () => {
    const result = decide(structuredClone(request), vectors.config, vectors.now);
    if (expect.allow) {
      assert.deepEqual(result, request, "the request passes through unchanged");
      return;
    }
    assert.equal(result.statusCode, expect.status);
    if (expect.location) assert.equal(result.headers.location.value, expect.location);
    if (expect.body_contains) assert.ok(result.body.includes(expect.body_contains));
    assert.equal(result.headers["cache-control"].value, "no-store");
  });
}

test("every redirect goes to the docs origin or the app's Docs Pass endpoint", () => {
  const { docsOrigin, appOrigin } = vectors.config;
  for (const { request } of vectors.cases) {
    const result = decide(structuredClone(request), vectors.config, vectors.now);
    if (result.statusCode !== 302) continue;
    const location = result.headers.location.value;
    assert.ok(
      location.startsWith(docsOrigin + "/") || location.startsWith(appOrigin + "/api/auth/docs-pass?next="),
      location,
    );
    assert.ok(!location.startsWith(docsOrigin + "//"), location);
  }
});

test("a hostile Host header changes nothing: the origins come from config", () => {
  const request = { uri: "/manuals/", querystring: {}, cookies: {}, headers: { host: { value: "evil.example" } } };
  const result = decide(request, vectors.config, vectors.now);
  assert.ok(result.headers.location.value.startsWith(vectors.config.appOrigin));
  assert.ok(!result.headers.location.value.includes("evil.example"));
});

test("without the previous key, a pass it signed is refused (rotation finished)", () => {
  const previous = vectors.cases.find((c) => c.name.includes("previous key"));
  const config = { ...vectors.config, keys: [vectors.config.keys[0]] };
  assert.equal(decide(structuredClone(previous.request), config, vectors.now).statusCode, 302);
});

test("a missing key (no previous key set) never accepts an empty signature", () => {
  const config = { ...vectors.config, keys: [vectors.config.keys[0], undefined, ""] };
  const request = { uri: "/", querystring: {}, cookies: { "__Secure-docs-pass-production": { value: "v1.e30." } } };
  assert.equal(decide(request, config, vectors.now).statusCode, 302);
});

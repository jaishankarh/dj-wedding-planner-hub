// The edge function as a pure function (seam 3), against passes signed by the Python signer.
// Run: node --test docs-site/edge
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";

// CloudFront's own module can't be imported here, so its import line is taken out and a
// stand-in store passed in; the rest of the file runs exactly as deployed.
const SOURCE = readFileSync(new URL("./edge.js", import.meta.url), "utf8");
const IMPORT = 'import cf from "cloudfront";';
function load(stored = {}) {
  const cf = {
    kvs: () => ({
      get: async (name) => {
        if (!(name in stored)) throw new Error("KeyNotFound");
        return stored[name];
      },
    }),
  };
  const module = { exports: {} };
  new Function("cf", "require", "module", SOURCE.replace(IMPORT, ""))(cf, createRequire(import.meta.url), module);
  return module.exports;
}
const { decide } = load();
const vectors = JSON.parse(readFileSync(new URL("./vectors.json", import.meta.url), "utf8"));

for (const { name, request, expect } of vectors.cases) {
  test(name, () => {
    const result = decide(structuredClone(request), vectors.config, vectors.now);
    if (expect.allow) {
      const uri = request.uri.endsWith("/") ? request.uri + "index.html" : request.uri;
      assert.deepEqual(result, { ...request, uri }, "only a folder address changes, to its index.html");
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

test("the key store module is loaded the way CloudFront documents", () => {
  assert.ok(SOURCE.includes(IMPORT), "import cf from the cloudfront module");
  assert.ok(!/require\(["']cloudfront["']\)/.test(SOURCE), "no require of the cloudfront module");
});

// CloudFront's engine refuses the whole file ("await in arguments not supported") and every
// docs page answers 503, while Node runs it happily. So await only as `var x = await ...;`.
test("await is only used where CloudFront's engine allows it", () => {
  const code = SOURCE.replace(/^\s*\/\/.*$/gm, "");
  const awaits = code.split("\n").filter((line) => /\bawait\b/.test(line));
  assert.ok(awaits.length > 0);
  for (const line of awaits) assert.match(line, /^\s*var \w+ = await [^;]*;$/);
});

test("handler reads the keys from the store and lets a valid pass through", async () => {
  const valid = vectors.cases.find((c) => c.expect.allow);
  const key = "k".repeat(40);
  const body = "v1." + Buffer.from(JSON.stringify({ u: "1", a: "all", e: 99999999999, n: "__ENVIRONMENT__" })).toString("base64url");
  const pass = body + "." + createHmac("sha256", key).update(body).digest("base64url");
  const request = { ...structuredClone(valid.request), cookies: { "__Secure-docs-pass-__ENVIRONMENT__": { value: pass } } };
  const served = { ...request, uri: request.uri + "index.html" };
  assert.deepEqual(await load({ "docs-pass-current": key }).handler({ request: structuredClone(request) }), served);
  assert.deepEqual(await load({ "docs-pass-current": "new", "docs-pass-previous": key }).handler({ request: structuredClone(request) }), served);
});

test("handler with no keys in the store sends the reader to the app, never to the page", async () => {
  const result = await load().handler({ request: { uri: "/", querystring: {}, cookies: {} } });
  assert.equal(result.statusCode, 302);
});

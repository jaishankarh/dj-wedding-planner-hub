// The docs site's viewer-request edge function (ADR-028, Spec 0.4 #93).
//
// Runs on CloudFront Functions (cloudfront-js-2.0), and as plain Node in tests.
// `decide` is a pure function: request + config + the time in, the request (allow)
// or a response (redirect or refusal) out. `handler` only gathers the config.
//
// The Docs Pass is signed by the app (api/src/wedding_api/docs_pass.py):
//   v1.<base64url JSON {u: user id, a: area, e: expiry seconds, n: environment}>.<base64url HMAC-SHA256>
// The HMAC covers the text before the last dot. Keep this file under 10 KB (CloudFront's limit).
//
// Redirects only ever go to the docs origin or to the Docs Pass endpoint on the app
// origin, both from config, never from anything in the request.

import cf from "cloudfront";

var crypto = require("crypto");

var AREA_PAGE =
  "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>" +
  "<title>Not available to you</title><body style='font:16px/1.5 system-ui;max-width:32rem;margin:3rem auto;padding:0 1rem'>" +
  "<h1>This part of the docs isn't open to you</h1>" +
  "<p>Your account can read the manuals. The developer docs, runbook and decision records need the " +
  "<b>View Developer Docs</b> permission.</p>" +
  "<p>Ask the Super Admin to give it to you, then sign in again.</p>" +
  "<p><a href='/manuals/'>Go to the manuals</a></p>";

function redirect(location) {
  return {
    statusCode: 302,
    statusDescription: "Found",
    headers: { location: { value: location }, "cache-control": { value: "no-store" } },
  };
}

function sameText(a, b) {
  if (a.length !== b.length) return false;
  var diff = 0;
  for (var i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function mac(key, text) {
  return crypto.createHmac("sha256", key).update(text).digest("base64url");
}

// The claims of a valid, unexpired pass for this environment, or null. Any key may have signed it.
function checkPass(value, keys, environment, now) {
  var parts = typeof value === "string" ? value.split(".") : [];
  if (parts.length !== 3 || parts[0] !== "v1") return null;
  var body = parts[0] + "." + parts[1];
  var signed = false;
  for (var i = 0; i < keys.length; i++) {
    if (keys[i] && sameText(parts[2], mac(keys[i], body))) signed = true;
  }
  if (!signed) return null;
  var claims;
  try {
    claims = JSON.parse(Buffer.from(parts[1], "base64url").toString("utf8"));
  } catch (e) {
    return null;
  }
  if (!claims || claims.n !== environment || typeof claims.e !== "number" || now >= claims.e) return null;
  if (claims.a !== "manuals" && claims.a !== "all") return null;
  return claims;
}

function queryString(querystring) {
  var parts = [];
  for (var name in querystring || {}) {
    var entry = querystring[name];
    parts.push(entry.value === "" ? name : name + "=" + entry.value);
  }
  return parts.length ? "?" + parts.join("&") : "";
}

// A path that can't be read as "under /manuals/" by a trick: no dot segments, doubled
// slashes, backslashes or percent escapes.
function plainPath(uri) {
  return uri.charAt(0) === "/" && !/\\|%|\/\/|\/\.\.?(\/|$)/.test(uri);
}

// The page to fetch from the private bucket, which has no folder index of its own: /manuals/ is
// the file /manuals/index.html (CloudFront's default root object covers only /).
function page(request) {
  var uri = request.uri || "/";
  if (uri.charAt(uri.length - 1) === "/") request.uri = uri + "index.html";
  return request;
}

// config: { environment, keys: [current, previous?], docsOrigin, appOrigin }
function decide(request, config, now) {
  var uri = request.uri || "/";
  var cookie = request.cookies && request.cookies["__Secure-docs-pass-" + config.environment];
  var claims = checkPass(cookie && cookie.value, config.keys, config.environment, now);

  if (!claims) {
    // The wanted page is always on the docs origin; a malformed path becomes the root.
    var wanted = config.docsOrigin + (plainPath(uri) ? uri + queryString(request.querystring) : "/");
    return redirect(config.appOrigin + "/api/auth/docs-pass?next=" + encodeURIComponent(wanted));
  }
  if (claims.a === "all") return page(request);

  if (uri === "/" || uri === "/manuals") return redirect(config.docsOrigin + "/manuals/");
  if (plainPath(uri) && uri.indexOf("/manuals/") === 0) return page(request);
  return {
    statusCode: 403,
    statusDescription: "Forbidden",
    headers: { "content-type": { value: "text/html; charset=utf-8" }, "cache-control": { value: "no-store" } },
    body: AREA_PAGE,
  };
}

// CloudFront entry point. The deploy (#95) fills EDGE_CONFIG with the environment and
// origins; the verification keys come from the function's key-value store, filled from SSM.
var EDGE_CONFIG = { environment: "__ENVIRONMENT__", docsOrigin: "__DOCS_ORIGIN__", appOrigin: "__APP_ORIGIN__" };

async function handler(event) {
  var kvs = cf.kvs();
  var keys = [];
  var names = ["docs-pass-current", "docs-pass-previous"];
  for (var i = 0; i < names.length; i++) {
    try {
      // Not keys.push(await ...): CloudFront's engine refuses await inside a call's arguments.
      var key = await kvs.get(names[i]);
      keys.push(key);
    } catch (e) {
      // A missing previous key is normal outside a rotation.
    }
  }
  return decide(
    event.request,
    { environment: EDGE_CONFIG.environment, docsOrigin: EDGE_CONFIG.docsOrigin, appOrigin: EDGE_CONFIG.appOrigin, keys: keys },
    Math.floor(Date.now() / 1000)
  );
}

if (typeof module !== "undefined" && module.exports) module.exports = { decide: decide, checkPass: checkPass, handler: handler };

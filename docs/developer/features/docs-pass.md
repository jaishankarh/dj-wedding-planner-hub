# Docs Pass

**What it does:** lets a signed-in staff person open the docs site without a second sign-in. The app gives their browser a **Docs Pass**: a 15-minute, signed cookie naming only an opaque user id, the docs area (`manuals` or `all`) and an expiry. A CloudFront Function at the docs host checks the pass; it never sees the 30-day Session cookie, which stays on the app host.

Spec 0.4 (issue #8), ticket #93 (the pass and the edge function; hosting is #95). Decision: [ADR-028](../../adr/028-server-side-staff-sessions-and-short-docs-pass.md) (amends [ADR-026](../../adr/026-docs-site-on-cloudfront-behind-staff-login.md)). The hosting (CloudFront, key-value store, DNS, publishing) is #95 and is described in [docs site builds](docs-site.md#hosting); this page covers the endpoint, the function's code and their tests. Related: [staff sign-in](staff-sign-in.md), [docs site builds](docs-site.md).

## How it works

```
reader opens docs.<domain>/manuals/admin/
  edge: no valid pass -> 302 app/api/auth/docs-pass?next=<full docs URL>
  app: no live Session -> 302 /sign-in?next=<this endpoint>   (sign in, then straight back)
  app: live Session    -> Set-Cookie docs pass (15 min)  + 302 docs.<domain>/manuals/admin/
  edge: valid pass for the area -> serve the page
```

### The pass

`v1.<base64url JSON>.<base64url HMAC-SHA256>`. The JSON is `{"u": user id, "a": area, "e": expiry in epoch seconds, "n": environment}`; the HMAC covers the text before the last dot and is keyed by the Docs Pass key. No name, email or Role is in it. The cookie is `__Secure-docs-pass-<environment>` (so a production pass is never read as a staging one), `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, 15 minutes, with `Domain=<wedding domain>` (`DOCS_COOKIE_DOMAIN`) so it reaches the docs host. The environment is also inside the signed payload, so a staging pass is refused in production even if the cookie name were forged.

### The app side (`api/src/wedding_api/docs_pass.py`, `auth.py`)

- `docs_area(role, permissions)` is the one decision: `all` for the Super Admin and for anyone whose effective Permissions (`Access.effective_permissions`, read on this request) include View Developer Docs; everyone else `manuals`. A grant or revocation applies to the next pass issued; a pass already issued keeps its area for its 15 minutes (see Known issues).
- `GET /api/auth/docs-pass?next=…` resolves the Session (the User must be active, checked on this request). With none it redirects to `/sign-in?next=<this endpoint with the wanted page>`. Otherwise it signs a pass and redirects to the wanted page.
- `next` is accepted only as a path on the docs host, or a full URL whose scheme and host are exactly the docs origin (`DOCS_ORIGIN`). Anything else (another host, `//host`, userinfo, a relative path, control characters or backslashes) goes to the docs root `/`; the edge sends `manuals` users on to `/manuals/`. Fragments are dropped.
- The route is mounted only when `DOCS_PASS_KEY` and `DOCS_ORIGIN` are set. Dev has fake values (`http://127.0.0.1:8002`, the docs preview) and never calls SSM. In staging and production they come from SSM (`docs-pass-key`, `docs-origin`, `docs-cookie-domain`; names in [getting-started](../getting-started.md)); staging and production refuse to start without `DOCS_PASS_KEY` (at least 32 characters), checked by `check_sign_in_secrets` ([staff-sign-in](staff-sign-in.md#the-super-admin-from-configuration-and-startup-checks-91)). In dev a missing `DOCS_ORIGIN` only leaves the endpoint unmounted (dev has a fixed value anyway); in staging and production a missing `DOCS_ORIGIN` stops the app starting, like a missing key. `DOCS_COOKIE_DOMAIN` is not checked: without it the pass is a host-only cookie on the app host and never reaches the docs host, which shows up as a redirect loop (see [troubleshooting](../troubleshooting.md#docs-site-redirect-loop-or-not-open-to-you-for-someone-who-should-get-in)).
- Signing out or deactivating someone does **not** revoke a pass already issued: it works until it expires, at most 15 minutes (ADR-028, tested).

### The edge function (`docs-site/edge/edge.js`)

`decide(request, config, now)` is a pure function; `handler` only reads the verification keys from the function's key-value store (`docs-pass-current`, `docs-pass-previous`) and the clock. Config: `environment`, `docsOrigin`, `appOrigin`, `keys`. `infra/modules/docs` fills the three values in `EDGE_CONFIG` when it creates the function.

| Request | Answer |
| :-- | :-- |
| no pass, expired, tampered, wrong key, wrong environment, unknown version | 302 to `<appOrigin>/api/auth/docs-pass?next=<docsOrigin + the wanted path and query>` |
| `all` pass | the page: a folder address (`/RUNBOOK/`) is fetched as its `index.html`, anything else unchanged |
| `manuals` pass, path under `/manuals/` | the page, in the same way |
| `manuals` pass, `/` or `/manuals` | 302 to `<docsOrigin>/manuals/` |
| `manuals` pass, any other path | 403 with a static friendly page ("ask the Super Admin for View Developer Docs"), never the content |

A path counts as "under `/manuals/`" only if it has no dot segments, doubled slashes, backslashes or percent escapes, so `/manuals/../runbook/` can't reach the full site. The redirect targets come from config, never from the request's `Host` or query, so there is no open redirect. A pass is rejected from the second it expires. The signature is compared in constant time. The file must stay under CloudFront's 10 KB limit (a test checks).

The staff build is published under `/manuals/` and the full build at the root (`scripts/dev/docs.sh assemble`), exactly as `preview` serves them.

## Rotating the key

Passes are signed with `docs-pass-key`. The edge accepts two keys at once (current and previous), so a rotation signs nobody out of the app. Order matters: if the app signs with a key the edge doesn't hold, every docs link loops (edge → app → edge).

1. Move the current value to `docs-pass-previous-key` and put a new 32+ character key in `docs-pass-key` (SSM, SecureString).
2. Deploy: push to `main` (staging) or run **Deploy production**; `scripts/docs/publish.sh` fills the edge's key-value store with both keys, and the API restarts with the new one. Passes signed with the old key keep working until they expire.
3. After 15 minutes delete `docs-pass-previous-key` and deploy again.

The same steps are in the [RUNBOOK](../../RUNBOOK.md#rotate-the-docs-pass-key).

## Permissions and access checks

None beyond "signed in": the docs area is the only decision, in `docs_area`. The endpoint reads no Household data. The pass holds an opaque user id only.

## Tests

- `api/tests/test_docs_pass.py` (HTTP API, real PostgreSQL, injectable clock): no Session goes to sign in and back; the Super Admin gets `all` and each other Role `manuals`; any `next` off the docs host goes to the root; a pass keeps working until 15 minutes after issue even after sign-out, then stops; a deactivated person gets none; the pass carries no email or name; wrong key, wrong environment, tampered and previous-key passes.
- `docs-site/edge/edge.test.mjs` (Node, `node --test`; in CI's `docs-build` job and `scripts/dev/test-all.sh`): replays `docs-site/edge/vectors.json`, which Python wrote with its own signer, so both sides agree: valid, `manuals` outside the manuals path, dot-segment tricks, expired (to the second), tampered, wrong key, wrong environment, previous key (and its removal), open-redirect attempts and a hostile Host header. It also runs `handler` with a stand-in key store, and checks the module import and where `await` is used (CloudFront's engine is stricter than Node).
- `api/tests/test_docs_pass_vectors.py`: the committed vectors equal what the signer produces now. After changing the pass format run `uv run --project api python docs-site/edge/make_vectors.py` and commit the result.
- `web/src/Sign.test.tsx`: after sign-in a `/api/…` link is opened as a full page load.

## Known issues

- A revoked View Developer Docs grant keeps working on the docs site until the holder's current pass expires (at most 15 minutes); the next pass is `manuals`. Accepted, as for sign-out.
- **Fixed (2026-12-30): every docs page answered CloudFront's `503` ("The CloudFront function … is invalid or could not run").** The handler had `keys.push(await kvs.get(…))`, and CloudFront's engine refuses `await` inside a call's arguments, so the whole file failed to load; Node accepts it, and no test ran `handler`. The key is now awaited into a variable first, the key store is loaded with the documented `import cf from "cloudfront"`, and `edge.test.mjs` runs `handler` and allows `await` only as `var x = await …;`.
- **Fixed (2026-12-30): folder addresses had no page.** The bucket is private S3 with no folder index, so `/manuals/admin/` would have been refused once the `503` was gone. The function now asks for `/manuals/admin/index.html`.
- Tests run the function in Node, not in CloudFront's own engine. A change to `edge.js` can pass them and still fail there: open the docs site on staging after deploying one. The smoke check does not open the docs site.
- A skew between the app's and the edge's clocks shortens or lengthens a pass slightly. The expiry is a point in time set by the app and judged by CloudFront, so a reader's own device clock doesn't matter. See [troubleshooting](../troubleshooting.md#docs-site-redirect-loop-or-not-open-to-you-for-someone-who-should-get-in).

### The cookie's domain

`Domain=` is the environment's own site host (`DOCS_COOKIE_DOMAIN`, from `docs-cookie-domain`): `thedjwedding.com` in production, `staging.thedjwedding.com` in staging. It is not the bare domain for both, so staging's pass is never sent to production's host. Production's cookie does reach staging's host (a parent domain), but its name and signed payload carry the environment, so staging refuses it.

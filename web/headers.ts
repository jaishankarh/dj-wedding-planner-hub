// The browser security headers of the web app, from the one policy file (security/headers.json,
// Spec 0.2 #152), for the dev and preview servers. CloudFront serves the same file through
// infra/modules/cdn, so a screen that breaks under the policy fails a test before it ships.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

type Csp = Record<string, string[]>;
type Policy = {
  permissions_policy_denied: string[];
  cross_origin_opener_policy: string;
  app: { csp: Csp; dev_additions: Record<string, string[] | string> };
  docs: { csp: Csp };
};
const policy: Policy = JSON.parse(readFileSync(fileURLToPath(new URL("../security/headers.json", import.meta.url)), "utf8"));

/** A policy's directives as one header value, e.g. `default-src 'self'; upgrade-insecure-requests`. */
export function cspString(directives: Csp) {
  return Object.entries(directives)
    .map(([name, sources]) => [name, ...sources].join(" "))
    .join("; ");
}

function common(csp: Csp): Record<string, string> {
  return {
    "Content-Security-Policy": cspString(csp),
    "Permissions-Policy": policy.permissions_policy_denied.map((feature: string) => `${feature}=()`).join(", "),
    "Cross-Origin-Opener-Policy": policy.cross_origin_opener_policy,
  };
}

/** The headers the docs site's CloudFront sends (its own, self-only policy). */
export function docsHeaders(): Record<string, string> {
  return common(policy.docs.csp);
}

/** The headers for the app: `mode` "preview" is the production build's exact policy, "dev" adds hot reload's needs. */
export function appHeaders(mode: "dev" | "preview"): Record<string, string> {
  const csp: Csp = structuredClone(policy.app.csp);
  if (mode === "dev") {
    for (const [name, extra] of Object.entries(policy.app.dev_additions)) {
      if (name.startsWith("_") || typeof extra === "string") continue;
      csp[name] = [...(csp[name] ?? []), ...extra];
    }
  }
  return common(csp);
}

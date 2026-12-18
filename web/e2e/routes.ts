/**
 * Named routes for `scripts/dev/screenshots.sh`. Add each new screen here; the
 * screenshot is written as `<name>.png`. Pick routes by name with ROUTES=a,b.
 *
 * A route is a path, or `{ path, signedIn: true }` for a screen that needs a
 * session: the screenshot signs in through the real flow first (no backdoor).
 */
export type Route = string | { path: string; signedIn: true };

export const routes: Record<string, Route> = {
  status: "/status",
  "sign-in": "/sign-in",
  home: { path: "/", signedIn: true },
};

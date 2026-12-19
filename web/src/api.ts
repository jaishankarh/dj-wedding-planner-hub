import { navigate } from "./router";

// Staff API calls. The API is always on the app's own origin under /api.

export const SIGN_IN_PATH = "/sign-in";

/** Only a path on this app, and never the sign-in screen itself. */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith(SIGN_IN_PATH)) return "/";
  return next;
}

export function signInPathFor(here: string): string {
  return here === "/" ? SIGN_IN_PATH : `${SIGN_IN_PATH}?next=${encodeURIComponent(here)}`;
}

/** Options for an API call. Bodies are text (JSON), so the wrapper can hash them. */
export type ApiInit = Omit<RequestInit, "body" | "headers"> & { body?: string; headers?: Record<string, string> };

const WRITES = new Set(["POST", "PUT", "PATCH", "DELETE"]);

async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * The one place the web app talks to the API. Behind CloudFront, /api/* reaches the
 * Lambda Function URL through origin access control, which needs the SHA-256 of the
 * body from the viewer on every write: without x-amz-content-sha256 the write is
 * refused before it reaches the API (#101). Reads carry no hash.
 */
async function send(path: string, init: ApiInit): Promise<Response> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {};
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  // The caller's headers, except a hash of its own (in any letter case): the body's hash wins.
  for (const [name, value] of Object.entries(init.headers ?? {})) {
    if (name.toLowerCase() !== "x-amz-content-sha256") headers[name] = value;
  }
  if (WRITES.has(method)) headers["x-amz-content-sha256"] = await sha256Hex(init.body ?? "");
  return fetch(`/api${path}`, { ...init, method, credentials: "same-origin", headers });
}

/** A call to the API; a 401 sends the person to sign in and brings them back here afterwards. */
export async function apiFetch(path: string, init: ApiInit = {}): Promise<Response> {
  const response = await send(path, init);
  if (response.status === 401 && !window.location.pathname.startsWith(SIGN_IN_PATH)) {
    navigate(signInPathFor(window.location.pathname + window.location.search), { replace: true });
  }
  return response;
}

/** A call that is allowed to answer 401 itself (the sign-in calls). */
export function postJson(path: string, body: unknown): Promise<Response> {
  return send(path, { method: "POST", body: JSON.stringify(body) });
}

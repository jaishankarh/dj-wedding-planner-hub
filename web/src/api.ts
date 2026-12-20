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
const OWN_HEADERS = new Set(["x-amz-content-sha256", "x-request-id"]);

async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

let lastId: string | null = null;

/** The request ID of the last API call (for error reports' reference), or null before any. */
export function lastRequestId(): string | null {
  return lastId;
}

/** For tests: as if no API call was made yet. */
export function forgetLastRequestId() {
  lastId = null;
}

/** A fresh request ID (a v4 UUID); also an error report's reference when no API call was made yet. */
export function newRequestId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const hex = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/**
 * The one place the web app talks to the API. Behind CloudFront, /api/* reaches the
 * Lambda Function URL through origin access control, which needs the SHA-256 of the
 * body from the viewer on every write: without x-amz-content-sha256 the write is
 * refused before it reaches the API (#101). Reads carry no hash.
 *
 * Every call also carries a fresh `X-Request-ID` (ADR-021, #148): the API logs it on every
 * line of that call and echoes it; `lastRequestId()` remembers it for error reports.
 */
async function send(path: string, init: ApiInit, reportFor?: string): Promise<Response> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {};
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  // The caller's headers, except a hash or request ID of its own (in any letter case).
  for (const [name, value] of Object.entries(init.headers ?? {})) {
    if (!OWN_HEADERS.has(name.toLowerCase())) headers[name] = value;
  }
  if (WRITES.has(method)) headers["x-amz-content-sha256"] = await sha256Hex(init.body ?? "");
  if (reportFor) headers["X-Request-ID"] = reportFor;
  else headers["X-Request-ID"] = lastId = newRequestId();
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

/**
 * An error report (#149): sent under the request ID it names, so `lastRequestId()` keeps naming
 * the call before the failure. `keepalive` lets it finish while the page reloads. Never throws.
 */
export async function postReport(path: string, body: unknown, requestId: string): Promise<void> {
  try {
    await send(path, { method: "POST", body: JSON.stringify(body), keepalive: true }, requestId);
  } catch {
    // Reporting must never cause another error.
  }
}

/** A call that is allowed to answer 401 itself (the sign-in calls). */
export function postJson(path: string, body: unknown): Promise<Response> {
  return send(path, { method: "POST", body: JSON.stringify(body) });
}

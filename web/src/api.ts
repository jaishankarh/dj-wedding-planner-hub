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

/** A call to the API; a 401 sends the person to sign in and brings them back here afterwards. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const response = await fetch(`/api${path}`, {
    ...init,
    credentials: "same-origin",
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
  });
  if (response.status === 401 && !window.location.pathname.startsWith(SIGN_IN_PATH)) {
    navigate(signInPathFor(window.location.pathname + window.location.search), { replace: true });
  }
  return response;
}

/** A call that is allowed to answer 401 itself (the sign-in calls). */
export function postJson(path: string, body: unknown): Promise<Response> {
  return fetch(`/api${path}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

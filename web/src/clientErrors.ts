import { lastRequestId, newRequestId, postReport } from "./api";
import screens from "./screens.json";

// Client error reports (Spec 0.2, #149). Uncaught errors, unhandled rejections and CSP
// violations go to POST /api/client-errors with no free text at all: the kind, the screen's
// name from the route table (never the address), the Release, the last request ID, the error's
// type and up to 20 frames (file, line, column) from the app's own bundle. Never a message, a
// URL, a query or anything typed. Errors (not CSP violations) also show "Something went wrong".

export type ReportKind = "error" | "unhandled_rejection" | "csp_violation";
export type Frame = { file: string; line: number; column: number };

const PATH = "/client-errors";
const MAX_FRAMES = 20;
const MAX_REPORTS = 10; // per page load, so an error in a loop can't flood the logs
const OWN_FILE = /^(assets|src)\/[A-Za-z0-9_][A-Za-z0-9_./-]*\.(js|mjs|jsx|ts|tsx)$/;
// "at fn (https://host/assets/x.js:1:2)" (Chrome) and "fn@https://host/assets/x.js:1:2" (Firefox, Safari).
const FRAME = /(https?:\/\/[^\s/()]+)(\/[^\s():]*):(\d+):(\d+)/;

const SCREENS: Record<string, string> = screens;

/** The screen's name in the route table (web/src/screens.json), or "unknown". */
export function screenFor(path: string): string {
  return SCREENS[path] ?? "unknown";
}

function ownFile(url: string, origin: string): string | null {
  const match = /^(https?:\/\/[^/]+)(\/[^?#]*)/.exec(url);
  if (!match || match[1] !== origin) return null;
  const file = match[2].slice(1);
  return OWN_FILE.test(file) && !file.includes("..") ? file : null;
}

/** The stack's frames in this app's own bundle (same origin, `assets/` or `src/`), queries cut. */
export function framesFrom(stack: string | undefined, origin: string): Frame[] {
  const frames: Frame[] = [];
  for (const text of (stack ?? "").split("\n")) {
    const match = FRAME.exec(text);
    if (!match) continue;
    const file = ownFile(match[1] + match[2], origin);
    if (file) frames.push({ file, line: Number(match[3]), column: Number(match[4]) });
    if (frames.length === MAX_FRAMES) break;
  }
  return frames;
}

function errorType(reason: unknown): string {
  if (reason instanceof Error || reason instanceof DOMException) return reason.name || "Error";
  return "NonError";
}

let release: Promise<string> | null = null;
let sent = 0;
const seen = new WeakSet<object>();
let failure: string | null = null;
const listeners = new Set<() => void>();

function releaseOf(): Promise<string> {
  release ??= fetch("/config.json", { cache: "no-store" })
    .then((r) => r.json())
    .then((c) => (typeof c?.release === "string" ? c.release : "unknown"))
    .catch(() => "unknown");
  return release;
}

/** For tests: forget the page's reports and failure. */
export function resetErrorReporting() {
  release = null;
  sent = 0;
  failure = null;
  listeners.forEach((l) => l());
}

/** The reference shown, or null while nothing has failed. */
export function currentFailure(): string | null {
  return failure;
}

export function onFailure(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * Report one error and return its reference: the first 8 characters of the request ID the
 * report names (the last API call's, or a fresh one when there was none).
 */
export function report(kind: ReportKind, errorTypeName: string, frames: Frame[], subject?: unknown): string {
  const requestId = lastRequestId() ?? newRequestId();
  const reference = requestId.slice(0, 8);
  if (subject !== null && typeof subject === "object") {
    if (seen.has(subject)) return reference;
    seen.add(subject);
  }
  if (sent >= MAX_REPORTS) return reference;
  sent += 1;
  const screen = screenFor(window.location.pathname);
  void releaseOf().then((r) =>
    postReport(PATH, { kind, app: "web", screen, release: r, request_id: requestId, error_type: errorTypeName, frames }, requestId),
  );
  return reference;
}

/** Report an error or rejection and switch the app to "Something went wrong". */
export function fail(kind: "error" | "unhandled_rejection", reason: unknown) {
  const stack = reason instanceof Error ? reason.stack : undefined;
  const reference = report(kind, errorType(reason), framesFrom(stack, window.location.origin), reason);
  if (failure === null) {
    failure = reference;
    listeners.forEach((l) => l());
  }
}

/** The global listeners: uncaught errors, unhandled rejections and CSP violations. Returns an uninstaller. */
export function installErrorListeners(target: Window): () => void {
  const onError = (event: ErrorEvent) => {
    // No error object: a cross-origin script's "Script error." or a ResizeObserver notice.
    if (event.error === undefined || event.error === null) return;
    fail("error", event.error);
  };
  const onRejection = (event: PromiseRejectionEvent) => fail("unhandled_rejection", event.reason);
  const onViolation = (event: SecurityPolicyViolationEvent) => {
    const file = event.sourceFile ? ownFile(event.sourceFile, target.location.origin) : null;
    const frames = file ? [{ file, line: event.lineNumber ?? 0, column: event.columnNumber ?? 0 }] : [];
    report("csp_violation", event.effectiveDirective || "Other", frames);
  };
  target.addEventListener("error", onError);
  target.addEventListener("unhandledrejection", onRejection);
  target.document.addEventListener("securitypolicyviolation", onViolation);
  return () => {
    target.removeEventListener("error", onError);
    target.removeEventListener("unhandledrejection", onRejection);
    target.document.removeEventListener("securitypolicyviolation", onViolation);
  };
}

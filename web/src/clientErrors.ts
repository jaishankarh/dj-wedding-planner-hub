import { lastRequestId, newRequestId, postReport } from "./api";
import screens from "./screens.json";

// Client error reports (Spec 0.2, #149, details as changed by the builder on 2026-12-20).
// Uncaught errors, unhandled rejections and CSP violations go to POST /api/client-errors with
// enough to fix them: the kind, the screen's name and path (never the query string or the
// `#` fragment, where Magic Link tokens live), the Release, the last request ID, the error's type
// and message, browser and OS, and the stack (own and third-party frames). Never form values or
// page text. The API scrubs the message and frames with the logging module's pattern net.
// Errors (not CSP violations) also show "Something went wrong".

export type ReportKind = "error" | "unhandled_rejection" | "csp_violation";
export type Frame = { file: string; line: number; column: number; function?: string };

const PATH = "/client-errors";
const MAX_FRAMES = 50;
const MAX_MESSAGE = 2000; // the API keeps 1,000 after scrubbing; this keeps the body small
const MAX_REPORTS = 10; // per page load, so an error in a loop can't flood the logs
// "at fn (https://host/assets/x.js:1:2)", "at https://host/x.js:1:2" (Chrome) and
// "fn@https://host/assets/x.js:1:2" (Firefox, Safari).
const CHROME_FRAME = /^\s*at (?:(.+?) \()?(\S+?):(\d+):(\d+)\)?\s*$/;
const OTHER_FRAME = /^(.*?)@(\S+?):(\d+):(\d+)\s*$/;

const SCREENS: Record<string, string> = screens;

/** The screen's name in the route table (web/src/screens.json), or "unknown". */
export function screenFor(path: string): string {
  // Screens with sub-paths (`/ceremonies/<id>`, `/households/<id>`) are named by their first segment.
  const base = /^\/(ceremonies|schedule-changes|households|proposals|acceptance-queue|circle|triage|places|bulk-send)\//.test(path) ? "/" + path.split("/")[1] : path;
  return SCREENS[base] ?? "unknown";
}

/** A script address as reported: this app's own files as a path (`assets/index-….js`), others in
 * full, never with a query string or fragment. Null when it isn't an address at all. */
function fileOf(url: string, origin: string): string | null {
  const match = /^([a-z-]+:\/\/[^/?#]*)([^?#]*)/i.exec(url);
  if (!match) return null;
  return match[1] === origin ? match[2].replace(/^\//, "") : match[1] + match[2];
}

/** The stack's frames (Chrome, Firefox and Safari formats), at most 50, without queries or fragments. */
export function framesFrom(stack: string | undefined, origin: string): Frame[] {
  const frames: Frame[] = [];
  for (const text of (stack ?? "").split("\n")) {
    const match = CHROME_FRAME.exec(text) ?? OTHER_FRAME.exec(text);
    if (!match) continue;
    const file = fileOf(match[2], origin);
    if (!file) continue;
    const frame: Frame = { file, line: Number(match[3]), column: Number(match[4]) };
    const name = match[1]?.trim();
    if (name) frame.function = name.slice(0, 200);
    frames.push(frame);
    if (frames.length === MAX_FRAMES) break;
  }
  return frames;
}

/** Browser and OS from the user agent, as short labels ("Chrome 126", "Android 14"). */
export function browserAndOs(userAgent: string): { browser: string; os: string } {
  const pick = (rules: [RegExp, string][]) => {
    for (const [pattern, name] of rules) {
      const m = pattern.exec(userAgent);
      if (m) return m[1] ? `${name} ${m[1].replace(/_/g, ".")}` : name;
    }
    return "unknown";
  };
  const browser = pick([
    [/EdgA?\/(\d+)/, "Edge"],
    [/SamsungBrowser\/(\d+)/, "Samsung Internet"],
    [/(?:Firefox|FxiOS)\/(\d+)/, "Firefox"],
    [/CriOS\/(\d+)/, "Chrome"],
    [/Chrome\/(\d+)/, "Chrome"],
    [/Version\/(\d+)[\d.]* (?:Mobile\/\S+ )?Safari/, "Safari"],
  ]);
  const os = pick([
    [/Android (\d+(?:\.\d+)?)/, "Android"],
    [/(?:iPhone|CPU) OS (\d+(?:_\d+)?)/, "iOS"],
    [/Windows NT/, "Windows"],
    [/Mac OS X/, "macOS"],
    [/CrOS/, "ChromeOS"],
    [/Linux/, "Linux"],
  ]);
  return { browser, os };
}

function messageOf(reason: unknown): string {
  const text = reason instanceof Error || reason instanceof DOMException ? reason.message : typeof reason === "string" ? reason : "";
  return text.slice(0, MAX_MESSAGE);
}

/** What a CSP violation blocked: an address's origin only, or the keyword (`inline`, `eval`). */
function blockedOf(blockedURI: string): string {
  if (/^[a-z-]+$/.test(blockedURI)) return blockedURI;
  try {
    return new URL(blockedURI).origin;
  } catch {
    return "unknown";
  }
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
export function report(kind: ReportKind, errorTypeName: string, message: string, frames: Frame[], subject?: unknown): string {
  const requestId = lastRequestId() ?? newRequestId();
  const reference = requestId.slice(0, 8);
  if (subject !== null && typeof subject === "object") {
    if (seen.has(subject)) return reference;
    seen.add(subject);
  }
  if (sent >= MAX_REPORTS) return reference;
  sent += 1;
  const path = window.location.pathname; // never the query string or the fragment
  const body = { kind, app: "web", screen: screenFor(path), path, request_id: requestId, error_type: errorTypeName, message, ...browserAndOs(navigator.userAgent), frames };
  void releaseOf().then((release) => postReport(PATH, { ...body, release }, requestId));
  return reference;
}

/** Report an error or rejection and switch the app to "Something went wrong". */
export function fail(kind: "error" | "unhandled_rejection", reason: unknown) {
  const stack = reason instanceof Error ? reason.stack : undefined;
  const reference = report(kind, errorType(reason), messageOf(reason), framesFrom(stack, window.location.origin), reason);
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
    const file = event.sourceFile ? fileOf(event.sourceFile, target.location.origin) : null;
    const frames = file ? [{ file, line: event.lineNumber ?? 0, column: event.columnNumber ?? 0 }] : [];
    report("csp_violation", event.effectiveDirective || "Other", `blocked ${blockedOf(event.blockedURI ?? "")}`, frames);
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

import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch, forgetLastRequestId, lastRequestId } from "./api";
import { browserAndOs, framesFrom, installErrorListeners, resetErrorReporting, screenFor } from "./clientErrors";
import { ErrorBoundary } from "./SomethingWentWrong";

// Client error reports (Spec 0.2, #149 as changed on 2026-12-20): uncaught errors, unhandled
// rejections and CSP violations are reported to POST /api/client-errors with their message,
// path (never the query or fragment), browser, OS and stack, and errors show "Something went
// wrong" with a short reference. The API scrubs the message (api/tests/test_client_errors.py).

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const ORIGIN = window.location.origin;

type Sent = { url: string; headers: Headers; body: Record<string, unknown> };

function serve() {
  const sent: Sent[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url === "/config.json") return new Response(JSON.stringify({ environment: "dev", release: "dev-1a2b3c4", apiBase: "/api" }));
    sent.push({ url, headers: new Headers(init?.headers), body: init?.body ? JSON.parse(String(init.body)) : {} });
    return new Response(url === "/api/client-errors" ? null : "{}", { status: url === "/api/client-errors" ? 204 : 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return () => sent.filter((s) => s.url === "/api/client-errors");
}

/** A TypeError whose stack has frames from the app's bundle, a library and another site. */
function bundleError(message = "Cannot read properties of undefined (reading 'Priya Testwani')") {
  const error = new TypeError(message);
  error.stack = [
    `TypeError: ${message}`,
    `    at RsvpForm (${ORIGIN}/assets/index-B3kZ9aQx.js:1:2345)`,
    `    at render (${ORIGIN}/src/People.tsx?t=1700000000:88:12)`,
    `    at x (${ORIGIN}/node_modules/.vite/deps/react-dom_client.js?v=abc:10:1)`,
    `    at y (https://evil.example/assets/x.js:1:1)`,
    `    at <anonymous>`,
  ].join("\n");
  return error;
}

const BUNDLE_FRAMES = [
  { file: "assets/index-B3kZ9aQx.js", line: 1, column: 2345, function: "RsvpForm" },
  { file: "src/People.tsx", line: 88, column: 12, function: "render" },
  { file: "node_modules/.vite/deps/react-dom_client.js", line: 10, column: 1, function: "x" },
  { file: "https://evil.example/assets/x.js", line: 1, column: 1, function: "y" },
];

function setPath(path: string) {
  window.history.replaceState(null, "", path);
}

let uninstall: () => void = () => undefined;

beforeEach(() => {
  resetErrorReporting();
  setPath("/people?email=priya.testwani@seed.invalid");
});

afterEach(() => {
  uninstall();
  setPath("/");
});

describe("what a report holds", () => {
  it("names the screen from the route table", () => {
    expect(screenFor("/people")).toBe("people");
    expect(screenFor("/")).toBe("home");
    expect(screenFor("/r/somewhere-new")).toBe("unknown");
  });

  it("keeps every frame of the stack, own and third-party, without queries or fragments", () => {
    expect(framesFrom(bundleError().stack, ORIGIN)).toEqual(BUNDLE_FRAMES);
  });

  it("reads Firefox and Safari stacks too, and keeps at most 50 frames", () => {
    const stack = Array.from({ length: 60 }, (_, n) => `f@${ORIGIN}/assets/index-B3kZ9aQx.js#x:${n}:7`).join("\n");
    const frames = framesFrom(stack, ORIGIN);
    expect(frames).toHaveLength(50);
    expect(frames[0]).toEqual({ file: "assets/index-B3kZ9aQx.js", line: 0, column: 7, function: "f" });
  });

  it("names the browser and OS in short", () => {
    const android = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36";
    const iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1";
    expect(browserAndOs(android)).toEqual({ browser: "Chrome 126", os: "Android 14" });
    expect(browserAndOs(iphone)).toEqual({ browser: "Safari 17", os: "iOS 17.4" });
    expect(browserAndOs("curl/8")).toEqual({ browser: "unknown", os: "unknown" });
  });
});

describe("an uncaught error", () => {
  it("is reported with its message, path, browser, OS and stack, never the query, and shows the reference screen", async () => {
    const reports = serve();
    uninstall = installErrorListeners(window);
    await apiFetch("/people");
    const last = lastRequestId()!;
    render(<ErrorBoundary><p>People</p></ErrorBoundary>);

    await act(async () => {
      window.dispatchEvent(new ErrorEvent("error", { error: bundleError(), message: "Priya Testwani" }));
    });

    expect(await screen.findByRole("heading", { name: "Something went wrong" })).toBeVisible();
    expect(screen.getByTestId("reference")).toHaveTextContent(last.slice(0, 8));
    expect(screen.queryByText("People")).toBeNull();
    await vi.waitFor(() => expect(reports()).toHaveLength(1));
    const [report] = reports();
    expect(report.body).toEqual({
      kind: "error",
      app: "web",
      screen: "people",
      path: "/people",
      release: "dev-1a2b3c4",
      request_id: last,
      error_type: "TypeError",
      message: "Cannot read properties of undefined (reading 'Priya Testwani')",
      ...browserAndOs(navigator.userAgent),
      frames: BUNDLE_FRAMES,
    });
    expect(JSON.stringify(report.body)).not.toMatch(/seed\.invalid|email=/); // the query string never leaves
    // The report is a write through the one wrapper (hashed for CloudFront), and doesn't replace
    // the last request ID that the reference names.
    expect(report.headers.get("x-amz-content-sha256")).toMatch(/^[0-9a-f]{64}$/);
    expect(report.headers.get("x-request-id")).toBe(last);
    expect(lastRequestId()).toBe(last);
  });

  it("gets a fresh reference when no API call was made yet", async () => {
    const reports = serve();
    uninstall = installErrorListeners(window);
    render(<ErrorBoundary><p>People</p></ErrorBoundary>);
    forgetLastRequestId();

    await act(async () => {
      window.dispatchEvent(new ErrorEvent("error", { error: new Error("boom") }));
    });

    await vi.waitFor(() => expect(reports()).toHaveLength(1));
    const id = reports()[0].body.request_id as string;
    expect(id).toMatch(UUID);
    expect(reports()[0].headers.get("x-request-id")).toBe(id);
    expect(lastRequestId()).toBeNull();
    expect(screen.getByTestId("reference")).toHaveTextContent(id.slice(0, 8));
  });

  it("thrown while rendering is caught by the boundary, reported and shown", async () => {
    const reports = serve();
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    function Broken(): never {
      throw new RangeError("Priya Testwani");
    }
    render(<ErrorBoundary><Broken /></ErrorBoundary>);

    expect(await screen.findByRole("heading", { name: "Something went wrong" })).toBeVisible();
    await vi.waitFor(() => expect(reports()).toHaveLength(1));
    expect(reports()[0].body).toMatchObject({ kind: "error", error_type: "RangeError", screen: "people" });
  });

  it("is ignored when the browser gives no error object (a cross-origin script, a ResizeObserver notice)", async () => {
    const reports = serve();
    uninstall = installErrorListeners(window);
    render(<ErrorBoundary><p>People</p></ErrorBoundary>);

    await act(async () => {
      window.dispatchEvent(new ErrorEvent("error", { message: "Script error." }));
    });

    expect(screen.getByText("People")).toBeVisible();
    expect(reports()).toHaveLength(0);
  });
});

describe("an unhandled rejection", () => {
  function rejection(reason: unknown) {
    const event = new Event("unhandledrejection") as Event & { reason: unknown; promise: Promise<unknown> };
    event.reason = reason;
    return event;
  }

  it("is reported as unhandled_rejection and shows the reference screen", async () => {
    const reports = serve();
    uninstall = installErrorListeners(window);
    render(<ErrorBoundary><p>People</p></ErrorBoundary>);

    await act(async () => {
      window.dispatchEvent(rejection(bundleError()));
    });

    expect(await screen.findByRole("heading", { name: "Something went wrong" })).toBeVisible();
    await vi.waitFor(() => expect(reports()).toHaveLength(1));
    expect(reports()[0].body).toMatchObject({ kind: "unhandled_rejection", error_type: "TypeError" });
  });

  it("with a reason that isn't an Error sends it as the message, with no stack", async () => {
    const reports = serve();
    uninstall = installErrorListeners(window);
    render(<ErrorBoundary><p>People</p></ErrorBoundary>);

    await act(async () => {
      window.dispatchEvent(rejection("priya.testwani@seed.invalid"));
    });

    await vi.waitFor(() => expect(reports()).toHaveLength(1));
    expect(reports()[0].body).toMatchObject({ error_type: "NonError", message: "priya.testwani@seed.invalid", frames: [] });
  });
});

describe("a CSP violation", () => {
  it("is reported with its directive, the blocked origin and the source frame, without showing anything", async () => {
    const reports = serve();
    uninstall = installErrorListeners(window);
    render(<ErrorBoundary><p>People</p></ErrorBoundary>);
    const event = Object.assign(new Event("securitypolicyviolation"), {
      effectiveDirective: "script-src-elem",
      blockedURI: "https://evil.example/x.js?email=priya.testwani@seed.invalid",
      sourceFile: `${ORIGIN}/assets/index-B3kZ9aQx.js`,
      lineNumber: 1,
      columnNumber: 99,
      sample: "Priya Testwani",
    });

    await act(async () => {
      document.dispatchEvent(event);
    });

    await vi.waitFor(() => expect(reports()).toHaveLength(1));
    expect(reports()[0].body).toMatchObject({
      kind: "csp_violation",
      error_type: "script-src-elem",
      message: "blocked https://evil.example",
      frames: [{ file: "assets/index-B3kZ9aQx.js", line: 1, column: 99 }],
    });
    expect(JSON.stringify(reports()[0].body)).not.toMatch(/Priya|seed\.invalid/);
    expect(screen.getByText("People")).toBeVisible();
  });
});

describe("the reference screen", () => {
  it("reloads the page", async () => {
    serve();
    uninstall = installErrorListeners(window);
    const reload = vi.fn();
    render(<ErrorBoundary reload={reload}><p>People</p></ErrorBoundary>);
    await act(async () => {
      window.dispatchEvent(new ErrorEvent("error", { error: new Error("boom") }));
    });

    await userEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(reload).toHaveBeenCalledOnce();
  });

  it("reports at most 10 errors per page load, so a loop can't flood the logs", async () => {
    const reports = serve();
    uninstall = installErrorListeners(window);
    render(<ErrorBoundary><p>People</p></ErrorBoundary>);

    await act(async () => {
      for (let n = 0; n < 15; n++) window.dispatchEvent(new ErrorEvent("error", { error: new Error(`boom ${n}`) }));
    });

    await vi.waitFor(() => expect(reports()).toHaveLength(10));
    await new Promise((r) => setTimeout(r, 20));
    expect(reports()).toHaveLength(10);
  });
});

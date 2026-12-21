import { describe, expect, it, vi } from "vitest";
import { apiFetch, lastRequestId, postJson } from "./api";

// Behind CloudFront, /api/* reaches the Lambda Function URL through origin access control,
// which signs the request and needs the body's SHA-256 from the viewer on every write (#101).
// Expected hashes are from `printf '%s' <body> | sha256sum`.
const EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";
const BODY = '{"email":"meera.seedwell@seed.invalid"}';
const BODY_HASH = "b4bffe654fdc6ca9e290257a0d6843430939f1f3b6d721aea49e5cf9732378f6";

function capture() {
  const fetchMock = vi.fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>(async () => new Response("{}", { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  return () => {
    const [url, init] = fetchMock.mock.calls[0];
    return { url: String(url), init: init ?? {}, headers: new Headers(init?.headers) };
  };
}

describe("the fetch wrapper", () => {
  it("sends the body's SHA-256 with a POST", async () => {
    const sent = capture();
    await apiFetch("/people", { method: "POST", body: BODY });
    const { url, init, headers } = sent();
    expect(url).toBe("/api/people");
    expect(init.body).toBe(BODY);
    expect(headers.get("x-amz-content-sha256")).toBe(BODY_HASH);
    expect(headers.get("content-type")).toBe("application/json");
  });

  it.each(["PUT", "PATCH", "DELETE", "post"])("sends it with %s too", async (method) => {
    const sent = capture();
    await apiFetch("/people/1", { method, body: BODY });
    expect(sent().headers.get("x-amz-content-sha256")).toBe(BODY_HASH);
  });

  it("sends the empty body's hash with a write that has no body", async () => {
    const sent = capture();
    await apiFetch("/auth/sign-out", { method: "POST" });
    expect(sent().headers.get("x-amz-content-sha256")).toBe(EMPTY);
  });

  it("keeps the body's hash even when the caller passes its own", async () => {
    const sent = capture();
    await apiFetch("/people", { method: "POST", body: BODY, headers: { "X-Amz-Content-Sha256": EMPTY, "x-amz-content-sha256": EMPTY, "X-Other": "kept" } });
    const { init, headers } = sent();
    expect(headers.get("x-amz-content-sha256")).toBe(BODY_HASH);
    expect(Object.keys(init.headers ?? {}).filter((name) => name.toLowerCase() === "x-amz-content-sha256")).toHaveLength(1);
    expect(headers.get("x-other")).toBe("kept");
  });

  it("leaves reads alone", async () => {
    const sent = capture();
    await apiFetch("/people");
    expect(sent().headers.has("x-amz-content-sha256")).toBe(false);
  });

  it("hashes the sign-in calls (postJson) the same way", async () => {
    const sent = capture();
    await postJson("/auth/code", { email: "meera.seedwell@seed.invalid" });
    const { init, headers } = sent();
    expect(init.method).toBe("POST");
    expect(init.body).toBe(BODY);
    expect(headers.get("x-amz-content-sha256")).toBe(BODY_HASH);
  });
});

// Request IDs (ADR-021, #148): each call carries a fresh one, which the API echoes and logs;
// the last one is remembered so an error report can name it.
describe("file uploads (ADR-033)", () => {
  it("sends a form as multipart bytes, hashed as sent, to the API origin only", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);
    const form = new FormData();
    form.append("label", "L");
    form.append("file", new File([new Uint8Array([1, 2, 3])], "a.png", { type: "image/png" }));

    await apiFetch("/ceremonies/c/assets", { method: "POST", form });

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const headers = new Headers(init.headers);
    expect(url).toBe("/api/ceremonies/c/assets");
    expect(headers.get("content-type")).toMatch(/^multipart\/form-data; boundary=/);
    const bytes = init.body as ArrayBuffer;
    expect(bytes.byteLength).toBeGreaterThan(3);
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    expect(headers.get("x-amz-content-sha256")).toBe(Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join(""));
  });
});

describe("request IDs", () => {
  const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

  function headersOf(fetchMock: ReturnType<typeof vi.fn>, call: number) {
    return new Headers((fetchMock.mock.calls[call][1] as RequestInit | undefined)?.headers);
  }

  it("sends a fresh UUID with every call, reads and writes alike, and remembers the last", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await apiFetch("/people");
    await postJson("/auth/code", { email: "x" });
    const first = headersOf(fetchMock, 0).get("x-request-id");
    const second = headersOf(fetchMock, 1).get("x-request-id");
    expect(first).toMatch(UUID);
    expect(second).toMatch(UUID);
    expect(first).not.toBe(second);
    expect(lastRequestId()).toBe(second);
  });

  it("can't be overridden by the caller", async () => {
    const fetchMock = vi.fn(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await apiFetch("/people", { headers: { "X-Request-ID": "chosen" } });
    const headers = headersOf(fetchMock, 0);
    expect(headers.get("x-request-id")).toMatch(UUID);
    expect(lastRequestId()).toBe(headers.get("x-request-id"));
  });
});

// A write that skips the wrapper would reach CloudFront without the hash and fail in
// staging only. So outside api.ts, the web app may only read: any raw fetch( must carry
// neither a method nor a body, and no other way of sending is allowed.
describe("no write bypasses the wrapper", () => {
  // Every source file of the app as text, tests and the wrapper itself left out.
  const all = import.meta.glob<string>(["./**/*.{ts,tsx}", "!./**/*.test.{ts,tsx}", "!./api.ts"], {
    query: "?raw",
    import: "default",
    eager: true,
  });

  /** The text of each fetch(...) call, brackets balanced. */
  function fetchCalls(source: string): string[] {
    const calls: string[] = [];
    for (const match of source.matchAll(/\bfetch\s*\(/g)) {
      let depth = 0;
      let end = match.index!;
      for (; end < source.length; end++) {
        if (source[end] === "(") depth++;
        else if (source[end] === ")" && --depth === 0) break;
      }
      calls.push(source.slice(match.index, end + 1));
    }
    return calls;
  }

  const sources = Object.entries(all);

  it("finds the app's source files", () => {
    expect(sources.map(([name]) => name)).toContain("./SignIn.tsx");
  });

  it.each(sources)("%s only reads", (_name, source) => {
    for (const call of fetchCalls(source)) {
      expect(call, "a write must go through apiFetch or postJson (api.ts)").not.toMatch(/\b(method|body)\b/);
    }
    expect(source).not.toMatch(/XMLHttpRequest|sendBeacon|new Request\(/);
    expect(source).not.toMatch(/<form[^>]*\b(method|action)=/i);
  });

  it("would catch a write that bypassed it", () => {
    const bad = `await fetch("/api/people", {\n  method: "POST",\n  body: JSON.stringify(x),\n});`;
    expect(fetchCalls(bad).some((c) => /\b(method|body)\b/.test(c))).toBe(true);
  });
});

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { linkToken } from "./api";

const TOKEN = "Ab".repeat(11); // token-shaped (22 base64url characters); real ones are random

type Call = { url: string; headers: Headers };

function serve(answer: (call: Call) => { status: number; body: unknown }) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const call = { url: String(input), headers: new Headers(init?.headers) };
      calls.push(call);
      if (call.url === "/config.json") return new Response(JSON.stringify({ environment: "dev", release: "x", apiBase: "/api" }));
      const { status, body } = answer(call);
      return new Response(JSON.stringify(body), { status });
    }),
  );
  return calls;
}

describe("the Magic Link landing (/h and /g)", () => {
  beforeEach(() => window.history.replaceState(null, "", "/"));

  it("sends the token from the address's fragment only in the X-Link-Token header", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    const calls = serve(() => ({ status: 200, body: { kind: "household" } }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Your family's invitation link works" })).toBeInTheDocument();
    const link = calls.filter((c) => c.url.startsWith("/api/"));
    expect(link.map((c) => c.url)).toEqual(["/api/link"]);
    expect(link[0].headers.get("X-Link-Token")).toBe(TOKEN);
    expect(calls.every((c) => !c.url.includes(TOKEN))).toBe(true);
  });

  it("says a Guest Link is the Guest's own", async () => {
    window.history.replaceState(null, "", `/g#${TOKEN}`);
    serve(() => ({ status: 200, body: { kind: "guest" } }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Your personal invitation link works" })).toBeInTheDocument();
  });

  it("shows the same friendly answer for a link the API doesn't know", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    serve(() => ({ status: 404, body: { error: "link_not_found" } }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "This link doesn't work" })).toBeInTheDocument();
  });

  it("asks the API nothing when the address has no token, and doesn't send a sign-in", async () => {
    window.history.replaceState(null, "", "/h");
    const calls = serve(() => ({ status: 500, body: {} }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "This link doesn't work" })).toBeInTheDocument();
    // Only the public Help Number (Spec 5.1, #273), never the link check or a session.
    expect(calls.filter((c) => c.url.startsWith("/api/") && c.url !== "/api/help-number")).toEqual([]);
    expect(window.location.pathname).toBe("/h");
  });
});

describe("linkToken", () => {
  it.each([
    [`#${TOKEN}`, TOKEN],
    ["", null],
    ["#", null],
    ["#not a token", null],
    [`#${TOKEN}extra`, null],
  ])("reads %j as %j", (hash, expected) => {
    expect(linkToken(hash)).toBe(expected);
  });
});

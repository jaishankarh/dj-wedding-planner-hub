import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

function serve(config: unknown | "network-error" | "missing") {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/config.json") {
        if (config === "network-error") throw new TypeError("Failed to fetch");
        if (config === "missing") return new Response("nope", { status: 404 });
        return new Response(JSON.stringify(config), { status: 200 });
      }
      if (url.endsWith("/health")) return new Response(JSON.stringify({ database: "ok" }), { status: 200 });
      return new Response(null, { status: 401 });
    }),
  );
}

const config = (environment: string) => ({ environment, release: "abc", apiBase: "/api" });

describe("environment banner", () => {
  beforeEach(() => window.history.replaceState(null, "", "/sign-in"));

  it("shows TEST on every page when the runtime config says staging", async () => {
    serve(config("staging"));
    render(<App />);

    expect(await screen.findByRole("note", { name: "Environment" })).toHaveTextContent("TEST");
    expect(screen.getByRole("note", { name: "Environment" })).toHaveTextContent(/nothing here is real/i);
  });

  it("shows the banner on the status page too", async () => {
    window.history.replaceState(null, "", "/status");
    serve(config("staging"));
    render(<App />);

    expect(await screen.findByRole("note", { name: "Environment" })).toHaveTextContent("TEST");
  });

  it("shows a small DEV marker in dev", async () => {
    serve(config("dev"));
    render(<App />);

    expect(await screen.findByRole("note", { name: "Environment" })).toHaveTextContent("DEV");
  });

  it("shows nothing in production", async () => {
    serve(config("production"));
    render(<App />);

    await screen.findByLabelText("Your email");
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith("/config.json", expect.anything()));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("note", { name: "Environment" })).toBeNull();
  });

  it.each(["network-error", "missing"] as const)("shows nothing, and breaks nothing, when the config can't be read (%s)", async (how) => {
    serve(how);
    render(<App />);

    expect(await screen.findByLabelText("Your email")).toBeInTheDocument();
    expect(screen.queryByRole("note", { name: "Environment" })).toBeNull();
  });
});

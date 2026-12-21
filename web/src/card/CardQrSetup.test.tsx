import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

// Spec 5.1 (#280): Setup -> Card QR, the artwork the card designer prints.

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const r = routes[String(input)];
      if (!r) return new Response(JSON.stringify({ error: "not_found" }), { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
}

const config = (environment: string) => ({ "/config.json": { body: { environment, release: "x", apiBase: "/api" } } });
const access = (permissions: string[]) => ({ "/api/my-access": { body: { role: "admin", role_label: "Admin", permissions, held: [] } } });
const origin = window.location.origin;
const printed = `${origin.replace(/^https?:\/\//, "")}/card`;

describe("Setup -> Card QR", () => {
  beforeEach(() => window.history.replaceState(null, "", "/card-qr"));

  it("is a Setup section for Manage Setup holders", async () => {
    window.history.replaceState(null, "", "/setup");
    serve({ ...config("production"), ...access(["manage_setup"]), "/api/ceremonies": { body: { ceremonies: [], first_ceremony_date: null, undated_count: 0 } } });
    render(<App />);

    expect(await screen.findByRole("link", { name: /Card QR/ })).toHaveAttribute("href", "/card-qr");
  });

  it("shows the address to print, the code, both downloads and the proof note", async () => {
    serve({ ...config("production"), ...access(["manage_setup"]) });
    render(<App />);

    expect(await screen.findByTestId("card-qr-address")).toHaveTextContent(printed);
    expect(screen.getByRole("img", { name: `QR code for ${printed}` })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download SVG" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download PNG" })).toBeInTheDocument();
    expect(screen.getByText(/Scan the printed proof with a phone before printing them all/)).toBeInTheDocument();
    expect(screen.queryByText(/TEST/)).not.toBeInTheDocument();
  });

  it("marks a staging address TEST, so it is never sent to the printer", async () => {
    serve({ ...config("staging"), ...access(["manage_setup"]) });
    render(<App />);

    expect(await screen.findByTestId("card-qr-test-mark")).toHaveTextContent("TEST");
  });

  it("tells a person without Manage Setup they don't have permission", async () => {
    serve({ ...config("production"), ...access(["manage_households"]) });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this/)).toBeInTheDocument();
    expect(screen.queryByTestId("card-qr-address")).not.toBeInTheDocument();
  });
});

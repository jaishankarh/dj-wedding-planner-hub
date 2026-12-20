import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route | ((init?: RequestInit) => Route)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const found = routes[String(input)];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const SINCE = "2027-01-04T09:00:00Z";
const people = [
  { id: "p1", name: "Nikhil Fakename", role: "inviter", reports_to_name: null, override: { since: SINCE } },
  { id: "p2", name: "Shruti Pretendia", role: "inviter", reports_to_name: null, override: null },
];
const holders = [
  { grant_id: "g1", person_id: "p1", name: "Nikhil Fakename", role: "inviter", scope: "all", note: null, granted_by: "Meera Seedwell", override: { since: SINCE } },
  { grant_id: "g2", person_id: "p2", name: "Shruti Pretendia", role: "inviter", scope: "all", note: null, granted_by: "Arvind Seedwell", override: null },
];

function screenFor(role: string) {
  return serve({
    ...config,
    "/api/auth/me": { body: { id: "me", name: "Me", email: "me@seed.invalid", role } },
    "/api/directory/staff": { body: { people } },
    "/api/directory/id-proof-holders": { body: { permission: "view_id_proofs", holders } },
    "/api/overrides": { status: 201, body: {} },
    "/api/overrides/view_id_proofs/p1": { body: {} },
    "/api/overrides/view_id_proofs/p1/lift": { body: {} },
  });
}

describe("ID Proofs access with Super Admin Overrides", () => {
  beforeEach(() => window.history.replaceState(null, "", "/id-proofs"));

  it("shows an Admin the marker and hides Revoke and Give for an overridden person", async () => {
    screenFor("admin");
    render(<App />);

    const nikhil = (await screen.findAllByTestId("id-proof-holder")).find((li) => li.textContent?.includes("Nikhil"))!;
    expect(within(nikhil).getByTestId("override-marker")).toHaveTextContent("Set by the Super Admin");
    expect(within(nikhil).queryByRole("button", { name: /Revoke/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Revoke Shruti Pretendia" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /Nikhil Fakename/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Override/ })).not.toBeInTheDocument();
  });

  it("lets the Super Admin override a person to not held, with a reason", async () => {
    const calls = screenFor("super_admin");
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Override Shruti Pretendia" }));
    await userEvent.click(screen.getByLabelText("Not held"));
    await userEvent.type(screen.getByLabelText("Reason (optional, only you see it)"), "Families agreed");
    await userEvent.click(screen.getByRole("button", { name: "Save override" }));

    const post = await vi.waitFor(() => calls.find((c) => c.path === "/api/overrides" && c.init?.method === "POST") ?? Promise.reject(new Error("the request was not sent yet")));
    expect(JSON.parse(String(post?.init?.body))).toEqual({ kind: "view_id_proofs", target: "p2", value: { held: false }, reason: "Families agreed" });
  });

  it("lets the Super Admin change and lift an overridden person", async () => {
    const calls = screenFor("super_admin");
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Change override for Nikhil Fakename" }));
    await userEvent.click(screen.getByLabelText("Held, chosen hotels"));
    await userEvent.type(screen.getByLabelText("Hotel identifiers for the override"), "h1, h2");
    await userEvent.click(screen.getByRole("button", { name: "Save override" }));
    const put = await vi.waitFor(() => calls.find((c) => c.path === "/api/overrides/view_id_proofs/p1" && c.init?.method === "PUT") ?? Promise.reject(new Error("the request was not sent yet")));
    expect(JSON.parse(String(put?.init?.body))).toEqual({ value: { held: true, scope: ["h1", "h2"] } });

    await userEvent.click(screen.getByRole("button", { name: "Lift override for Nikhil Fakename" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirm lift" }));
    expect(calls.some((c) => c.path === "/api/overrides/view_id_proofs/p1/lift" && c.init?.method === "POST")).toBe(true);
  });
});

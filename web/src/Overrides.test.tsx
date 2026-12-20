import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const r = routes[String(input)];
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const live = {
  overrides: [
    { id: "o1", kind: "view_id_proofs", kind_label: "View ID Proofs", target: "p1", target_name: "Nikhil Fakename", value_label: "Not held", reason: "Families agreed", set_at: "2027-01-04T09:00:00Z" },
  ],
};
const events = {
  events: [
    { event: "lifted", kind: "view_id_proofs", kind_label: "View ID Proofs", target: "p2", target_name: "Shruti Pretendia", old_label: "Held, all hotels", new_label: "Held, all hotels", note: "Done", by: "Meera Seedwell", at: "2027-01-05T09:00:00Z" },
    { event: "overridden", kind: "view_id_proofs", kind_label: "View ID Proofs", target: "p2", target_name: "Shruti Pretendia", old_label: "Not held", new_label: "Held, all hotels", note: null, by: "Meera Seedwell", at: "2027-01-04T09:00:00Z" },
  ],
};
const kinds = { kinds: [{ name: "view_id_proofs", label: "View ID Proofs", target_label: "Person" }] };

describe("the Overrides screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/overrides"));

  it("lists live overrides with their reason and lifts one with a note", async () => {
    const calls = serve({
      ...config,
      "/api/overrides": { body: live },
      "/api/overrides/kinds": { body: kinds },
      "/api/overrides/history": { body: events },
      "/api/overrides/view_id_proofs/p1/lift": { body: {} },
    });
    render(<App />);

    const row = await screen.findByTestId("live-override");
    expect(row).toHaveTextContent("View ID Proofs · Nikhil Fakename");
    expect(row).toHaveTextContent("Not held");
    expect(row).toHaveTextContent("Families agreed");

    await userEvent.click(screen.getByRole("button", { name: "Lift override for Nikhil Fakename" }));
    await userEvent.type(screen.getByLabelText("Note (optional)"), "Sorted out");
    await userEvent.click(screen.getByRole("button", { name: "Confirm lift" }));
    const post = await vi.waitFor(() => calls.find((c) => c.path === "/api/overrides/view_id_proofs/p1/lift") ?? Promise.reject(new Error("the request was not sent yet")));
    expect(JSON.parse(String(post?.init?.body))).toEqual({ note: "Sorted out" });
  });

  it("shows the history newest first and filters it by kind", async () => {
    const calls = serve({
      ...config,
      "/api/overrides": { body: { overrides: [] } },
      "/api/overrides/kinds": { body: kinds },
      "/api/overrides/history": { body: events },
      "/api/overrides/history?kind=view_id_proofs": { body: events },
    });
    render(<App />);

    const rows = await screen.findAllByTestId("override-event");
    expect(rows[0]).toHaveTextContent("Lifted");
    expect(rows[0]).toHaveTextContent("Shruti Pretendia");
    expect(rows[1]).toHaveTextContent("Not held → Held, all hotels");
    expect(screen.getByText("Nothing is overridden right now.")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Kind"), "view_id_proofs");
    expect(calls.some((c) => c.path === "/api/overrides/history?kind=view_id_proofs")).toBe(true);
  });

  it("shows the shared no-permission message to anyone else", async () => {
    const forbidden = { status: 403, body: { error: "forbidden", message: "You don't have permission to do this." } };
    serve({ ...config, "/api/overrides": forbidden, "/api/overrides/kinds": forbidden, "/api/overrides/history": forbidden });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this\. If you think you should/)).toBeInTheDocument();
  });
});

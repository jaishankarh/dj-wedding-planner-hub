import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      const key = Object.keys(routes).find((k) => url === k || url.startsWith(`${k}?`));
      const r = key ? routes[key] : undefined;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const counts = (not_sent: number, queued: number, sent: number, delivered: number, bounced: number) => ({
  not_sent, queued, sent, delivered, bounced, households: not_sent + queued + sent + delivered + bounced,
});
const progress = {
  total: counts(5, 1, 3, 0, 2),
  proposers: [
    { proposer: { id: "u1", name: "Nikhil Fakename" }, ...counts(4, 1, 1, 0, 0) },
    { proposer: null, ...counts(1, 0, 2, 0, 2) },
  ],
};
const access = { body: { permissions: ["manage_invitations", "manage_households"] } };

describe("Sending progress", () => {
  beforeEach(() => window.history.replaceState(null, "", "/sending-progress"));

  it("shows the counts overall and per Inviter, each opening its Households", async () => {
    serve({ "/api/sending-progress": { body: progress }, "/api/my-access": access });
    render(<App />);

    const overall = await screen.findByRole("region", { name: "All Households" });
    expect(within(overall).getByRole("link", { name: "Not sent: 5" })).toHaveAttribute("href", "/sending-progress/households?status=not_sent");
    expect(within(overall).getByRole("link", { name: "Bounced or complained: 2" })).toBeInTheDocument();
    expect(within(overall).queryByRole("link", { name: "Delivered: 0" })).not.toBeInTheDocument();
    const nikhil = screen.getByRole("region", { name: "Nikhil Fakename" });
    expect(within(nikhil).getByRole("link", { name: "Not sent: 4" })).toHaveAttribute("href", "/sending-progress/households?status=not_sent&proposer_id=u1");
    const nobody = screen.getByRole("region", { name: "No Proposer" });
    expect(within(nobody).getByRole("link", { name: "Sent: 2" })).toHaveAttribute("href", "/sending-progress/households?status=sent&proposer_id=none");
  });

  it("opens the Households behind a count, asking the API with the same filters", async () => {
    const calls = serve({
      "/api/sending-progress": { body: progress },
      "/api/sending-progress/households": {
        body: { total: 1, households: [{ id: "h1", name: "Rao family, Mysuru", proposer: { id: "u1", name: "Nikhil Fakename" }, invitation_status: { status: "not_sent", mode: null } }] },
      },
      "/api/my-access": access,
    });
    render(<App />);
    await userEvent.click(within(await screen.findByRole("region", { name: "Nikhil Fakename" })).getByRole("link", { name: "Not sent: 4" }));

    expect(await screen.findByRole("link", { name: /Rao family, Mysuru/ })).toHaveAttribute("href", "/households/h1");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Not sent");
    expect(screen.getByText("Inviter: Nikhil Fakename · 1 Household")).toBeInTheDocument();
    expect(calls).toContain("/api/sending-progress/households?status=not_sent&proposer_id=u1&limit=50&offset=0");
  });

  it("adds the next page once however fast Show more is tapped twice", async () => {
    const row = (id: string) => ({ id, name: `Household ${id}`, proposer: null, invitation_status: { status: "not_sent", mode: null } });
    const held: (() => void)[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/my-access") return new Response(JSON.stringify(access.body));
      if (!url.startsWith("/api/sending-progress/households")) return new Response("{}", { status: 404 });
      const first = url.endsWith("offset=0");
      if (!first) await new Promise<void>((release) => held.push(release));
      return new Response(JSON.stringify({ total: 2, households: [row(first ? "a" : "b")] }));
    }));
    window.history.replaceState(null, "", "/sending-progress/households?status=not_sent");
    render(<App />);
    const more = await screen.findByRole("button", { name: "Show more" });

    await userEvent.click(more);
    await userEvent.click(more);
    await act(async () => held.splice(0).forEach((release) => release()));

    await waitFor(() => expect(screen.queryByRole("button", { name: "Show more" })).not.toBeInTheDocument());
    expect(within(screen.getByRole("list", { name: "Households" })).getAllByRole("listitem")).toHaveLength(2);
  });

  it("shows the no-permission message when the API refuses", async () => {
    serve({ "/api/sending-progress": { status: 403, body: { error: "forbidden" } }, "/api/my-access": access });
    render(<App />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });

  it("is offered on Home only to holders of Manage Invitations", async () => {
    window.history.replaceState(null, "", "/");
    serve({ "/api/auth/me": { body: { id: "u", name: "A", email: "a@x", role: "admin" } }, "/api/my-access": access });
    const { unmount } = render(<App />);
    expect(await screen.findByRole("link", { name: "Sending progress" })).toHaveAttribute("href", "/sending-progress");
    unmount();

    serve({ "/api/auth/me": { body: { id: "u", name: "I", email: "i@x", role: "inviter" } }, "/api/my-access": { body: { permissions: ["send_to_circle"] } } });
    render(<App />);
    expect(await screen.findByText("I")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Sending progress" })).not.toBeInTheDocument();
  });
});

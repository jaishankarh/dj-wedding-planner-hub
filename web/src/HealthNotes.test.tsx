import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { type Call, sent } from "./test-calls";

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply | ((init?: RequestInit) => Reply)>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ path: url, init });
      const key = Object.keys(routes).find((k) => url === k || url.startsWith(`${k}?`));
      const found = key ? routes[key] : undefined;
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      if (r.status === 204) return new Response(null, { status: 204 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const guest = (id: string, name: string, age_group = "adult") => ({
  id, name, side: "bride", diet: null, food_needs: [], access_needs: [], staff_note: null, age_group, origin: "staff",
});
const HOUSEHOLD = {
  id: "h1", name: "Rao family", default_side: "bride", preferred_language: "kn", preferred_channel: "whatsapp", home_city: "Mysuru",
  guests: [guest("g1", "Suresh Rao"), guest("g2", "Padma Rao"), guest("g3", "Kid Rao", "child")], contacts: [], warnings: [],
};
const WORDING = { key: "health_note", version: 3, text: "We keep this note private." };
const access = (...permissions: string[]) => ({ "/api/my-access": { body: { role: "admin", permissions } } });
const base = { "/api/households/h1": { body: HOUSEHOLD }, "/api/health-notes/consent-wording": { body: WORDING } };

function row(name: string) {
  return screen.getAllByTestId("guest").find((li) => li.textContent?.includes(name))!;
}

describe("Health Note actions on a Household's Guests", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1"));

  it("shows both actions for every Guest, and nothing else Health Note, to a holder of Enter RSVPs", async () => {
    serve({ ...base, ...access("enter_rsvps", "manage_households") });
    render(<App />);
    await screen.findByText("Padma Rao");
    expect(screen.getAllByRole("button", { name: /^Add or replace Health Note for / })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: /^Withdraw any Health Note for / })).toHaveLength(3);
    expect(screen.queryByRole("button", { name: /Show Health Note/ })).toBeNull();
  });

  it("shows no Health Note control to someone with neither Permission", async () => {
    serve({ ...base, ...access("manage_households") });
    render(<App />);
    await screen.findByText("Padma Rao");
    expect(screen.queryByTestId("health-note-actions")).toBeNull();
  });

  it("opens the form only after the wording is read and confirmed, then PUTs the consent and shows only 'Health Note saved'", async () => {
    const calls = serve({ ...base, ...access("enter_rsvps"), "/api/guests/g1/health-note": { status: 204 } });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("Padma Rao");

    await user.click(within(row("Suresh Rao")).getByRole("button", { name: /Add or replace/ }));
    expect(await screen.findByRole("heading", { name: "Health Note consent" })).toBeInTheDocument();
    expect(await screen.findByText("We keep this note private.")).toBeInTheDocument();
    expect(screen.getByText("Read this to the Guest before they tell you anything.")).toBeInTheDocument();
    expect(screen.getByText("Suresh Rao agreed themself")).toBeInTheDocument();
    expect(screen.queryByLabelText(/^Note/)).toBeNull();
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();

    await user.click(screen.getByLabelText("I read this and they agreed"));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByText(/The Staff Note is not for diagnoses/)).toBeInTheDocument();
    await user.click(screen.getByLabelText("Diabetic"));
    await user.click(screen.getByLabelText("Other"));
    await user.type(screen.getByLabelText(/^Note/), "Needs sugar-free sweets");
    expect(screen.getByText("23 / 4096")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save Health Note" }));

    const put = await sent(calls, (c) => c.init?.method === "PUT");
    expect(put.path).toBe("/api/guests/g1/health-note");
    expect(JSON.parse(String(put.init?.body))).toEqual({
      conditions: ["diabetic", "other"], note: "Needs sugar-free sweets", consent: { given_by_guest_id: "g1", as: "self", wording_version: 3 },
    });
    expect(await screen.findByText("Health Note saved")).toBeInTheDocument();
    expect(screen.queryByText("Needs sugar-free sweets")).toBeNull();
    expect(screen.queryByLabelText(/^Note/)).toBeNull();
  });

  it("asks for an adult guardian of the same Household for a minor, and sends it as guardian", async () => {
    const calls = serve({ ...base, ...access("enter_rsvps"), "/api/guests/g3/health-note": { status: 204 } });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("Padma Rao");

    await user.click(within(row("Kid Rao")).getByRole("button", { name: /Add or replace/ }));
    const select = await screen.findByLabelText(/^Guardian/);
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose a guardian", "Suresh Rao", "Padma Rao"]);
    await user.click(screen.getByLabelText("I read this and they agreed"));
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
    await user.selectOptions(select, "g2");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(screen.getByLabelText("High BP"));
    await user.click(screen.getByRole("button", { name: "Save Health Note" }));

    const put = await sent(calls, (c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put.init?.body)).consent).toEqual({ given_by_guest_id: "g2", as: "guardian", wording_version: 3 });
  });

  it("says why a save was refused in plain words", async () => {
    serve({ ...base, ...access("enter_rsvps"), "/api/guests/g1/health-note": { status: 422, body: { error: "invalid_request", fields: { note: "note_required_with_other" } } } });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("Padma Rao");
    await user.click(within(row("Suresh Rao")).getByRole("button", { name: /Add or replace/ }));
    await screen.findByText("We keep this note private.");
    await user.click(screen.getByLabelText("I read this and they agreed"));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(screen.getByLabelText("Other"));
    await user.click(screen.getByRole("button", { name: "Save Health Note" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Write a note when you choose Other.");
  });

  it("asks before withdrawing and gives the same words whatever the server held", async () => {
    const calls = serve({ ...base, ...access("enter_rsvps"), "/api/guests/g2/health-note": { status: 204 } });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("Padma Rao");

    await user.click(within(row("Padma Rao")).getByRole("button", { name: /Withdraw any/ }));
    expect(screen.getByText("Withdraw any Health Note for Padma Rao? If there is one, it is deleted at once. This can't be undone.")).toBeInTheDocument();
    expect(calls.some((c) => c.init?.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Yes, withdraw" }));
    await sent(calls, (c) => c.init?.method === "DELETE" && c.path === "/api/guests/g2/health-note");
    expect(await screen.findByText("Done. Any Health Note for Padma Rao has been withdrawn.")).toBeInTheDocument();
  });

  it("fetches a note only when Show Health Note is tapped, for a holder of View Health Notes", async () => {
    const calls = serve({
      ...base, ...access("view_health_notes"),
      "/api/guests/g1/health-note": {
        body: {
          guest: { id: "g1", name: "Suresh Rao" }, household: { id: "h1", name: "Rao family" }, conditions: ["diabetic", "other"], note: "No sugar",
          entered_by: { id: "u1", name: "Asha Admin" }, entered_at: "2026-12-01T10:00:00Z", on_behalf: true,
          consent: { given_by: { id: "g1", name: "Suresh Rao" }, given_as: "self", given_via: "staff_on_behalf", relayed_by: { id: "u1", name: "Asha Admin" }, wording_version: 3, given_at: "2026-12-01T10:00:00Z" },
        },
      },
      "/api/guests/g2/health-note": { status: 404, body: { error: "not_found" } },
    });
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText("Padma Rao");
    expect(screen.queryByRole("button", { name: /Add or replace/ })).toBeNull();
    expect(screen.getAllByText("Every view is logged.").length).toBeGreaterThan(0);
    expect(calls.some((c) => c.path.endsWith("/health-note"))).toBe(false);

    await user.click(within(row("Suresh Rao")).getByRole("button", { name: /Show Health Note/ }));
    const shown = await screen.findByTestId("health-note-shown");
    expect(shown).toHaveTextContent("Diabetic, Other");
    expect(shown).toHaveTextContent("No sugar");
    expect(shown).toHaveTextContent("Consent given by Suresh Rao (themself) on 1 Dec 2026");
    expect(shown).toHaveTextContent("Entered on their behalf by Asha Admin");

    await user.click(within(row("Padma Rao")).getByRole("button", { name: /Show Health Note/ }));
    expect(await screen.findByText("No Health Note for Padma Rao.")).toBeInTheDocument();
  });
});

describe("Health Notes list and view log", () => {
  it("lists the notes with a notice that opening it records views", async () => {
    window.history.replaceState(null, "", "/health-notes");
    serve({
      "/api/health-notes": { body: { notes: [{ guest: { id: "g1", name: "Suresh Rao" }, household: { id: "h1", name: "Rao family" }, conditions: ["high_bp"], note: "Salt-free", consent: { given_by: { name: "Suresh Rao" }, given_as: "self" } }] } },
    });
    render(<App />);
    const item = await screen.findByTestId("health-note-row");
    expect(item).toHaveTextContent("Suresh Rao");
    expect(item).toHaveTextContent("Rao family");
    expect(item).toHaveTextContent("High BP");
    expect(item).toHaveTextContent("Salt-free");
    expect(screen.getByText("Opening this list records a view of every note shown.")).toBeInTheDocument();
  });

  it("shows the fixed refusal on the list and the view log to someone without the Permission", async () => {
    window.history.replaceState(null, "", "/health-notes");
    serve({ "/api/health-notes": { status: 403, body: { error: "forbidden" } } });
    const first = render(<App />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
    first.unmount();
    window.history.replaceState(null, "", "/health-notes/views");
    serve({ "/api/health-notes/views": { status: 403, body: { error: "forbidden" } } });
    render(<App />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });

  it("lists the views and re-queries when a filter is chosen", async () => {
    window.history.replaceState(null, "", "/health-notes/views");
    const view = { viewer_id: "u2", viewer_name: "Karthik Mockwal", guest_id: "g1", guest_name: "Suresh Rao", household_name: "Rao family", via: "list", viewed_at: "2026-12-02T09:30:00Z" };
    const calls = serve({ "/api/health-notes/views": { body: { views: [view, { ...view, via: "guest_page" }] } } });
    const user = userEvent.setup();
    render(<App />);
    const rows = await screen.findAllByTestId("health-note-view");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("Karthik Mockwal looked at Suresh Rao");
    expect(rows[1]).toHaveTextContent("Guest page");
    expect(rows[0]).toHaveTextContent("List");

    await user.selectOptions(screen.getByLabelText("Viewer"), "u2");
    await vi.waitFor(() => expect(calls.some((c) => c.path === "/api/health-notes/views?viewer=u2")).toBe(true));
  });

  it("shows the Home links only to holders", async () => {
    window.history.replaceState(null, "", "/");
    serve({ "/api/auth/me": { body: { id: "u", name: "A", email: "a@x", role: "coordinator" } }, "/api/auth/sessions": { body: { sessions: [] } }, ...access("view_health_notes") });
    render(<App />);
    expect(await screen.findByRole("link", { name: "Health Notes" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Health Note views" })).toBeNull();
  });
});

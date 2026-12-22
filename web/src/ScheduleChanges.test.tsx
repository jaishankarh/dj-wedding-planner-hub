import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";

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
const access = (role: string, permissions: string[]) => ({ "/api/my-access": { body: { role, role_label: role, permissions, held: [] } } });
const kinds = { kinds: [], city_suggestions: ["Bengaluru", "Puducherry", "Mysuru"] };
const muhurtham = {
  id: "c2", name: "Muhurtham", kind: "marriage", kind_label: "Marriage", city: "Bengaluru", date: "2027-02-14", start_time: "07:30",
  venue: "Seed Palace Grounds", dated: true, has_proposed_change: false, proposed_change_id: null, history: [],
};
const before = { date: "2027-02-14", start_time: "07:30", venue: "Seed Palace Grounds", city: "Bengaluru" };
const after = { ...before, date: "2027-02-15", venue: "Seed Lakeside Mandapa" };
const change = {
  id: "s1", ceremony: { id: "c2", name: "Muhurtham" }, status: "proposed", before, after, changed: ["date", "venue"],
  proposed_by: { id: "a1", name: "Arvind Seedwell" }, proposed_at: "2027-01-04T09:00:00Z", reason: "The priest moved it", mine: true,
  decided_by: null, decided_at: null, decision_note: null, reach_seen: null,
};

describe("proposing a Schedule Change", () => {
  beforeEach(() => window.history.replaceState(null, "", "/ceremonies/c2/propose"));

  it("starts from the current schedule and sends only what changed, with the reason", async () => {
    const calls = serve({
      ...config, ...access("admin", ["propose_schedule_change"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/schedule-changes": { status: 201, body: change },
    });
    render(<App />);

    const venue = await screen.findByLabelText("Venue");
    expect(venue).toHaveValue("Seed Palace Grounds");
    expect(screen.getByLabelText("Date")).toHaveValue("2027-02-14");
    await userEvent.clear(venue);
    await userEvent.type(venue, "Seed Lakeside Mandapa");
    await userEvent.type(screen.getByLabelText("Reason"), "The priest moved it");
    await userEvent.click(screen.getByRole("button", { name: "Propose" }));

    const post = await sent(calls, (c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ venue: "Seed Lakeside Mandapa", reason: "The priest moved it" });
    expect(await screen.findByRole("status")).toHaveTextContent("Proposed. The Super Admin will confirm it");
  });

  it("sends a venue Place picked with the place picker and shows it to the Super Admin on the confirm screen", async () => {
    const hall = { id: "p9", name: "Seed Lakeside Mandapa", city: "Bengaluru", kind: "venue", lat: 12.97, lng: 77.59, pin_source: "google", unpinned: false };
    const calls = serve({
      ...config, ...access("admin", ["propose_schedule_change"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/places/search?q=lake&session=SESSION&city=Bengaluru": { body: { suggestions: [{ place_ref: "fake:lake", name: hall.name, secondary: "Bengaluru", city: "Bengaluru" }] } },
      "/api/places": { status: 201, body: hall },
      "/api/ceremonies/c2/schedule-changes": { status: 201, body: change },
    });
    vi.spyOn(crypto, "randomUUID").mockReturnValue("SESSION" as `${string}-${string}-${string}-${string}-${string}`);
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Choose the venue on the map (optional)"), "lake");
    await userEvent.click(await screen.findByRole("button", { name: /Seed Lakeside Mandapa/ }));
    // Picking saves the Place first (a request), so the line changes a moment after the click.
    await waitFor(() => expect(screen.getByText(/Venue place:/)).toHaveTextContent("Seed Lakeside Mandapa"));
    await userEvent.type(screen.getByLabelText("Reason"), "Better hall");
    await userEvent.click(screen.getByRole("button", { name: "Propose" }));

    const post = await sent(calls, (c) => c.path === "/api/ceremonies/c2/schedule-changes");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ venue_place_id: "p9", reason: "Better hall" });
  });

  it("puts a dated Ceremony back to Date to be announced, clearing the time too", async () => {
    const calls = serve({
      ...config, ...access("admin", ["propose_schedule_change"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/schedule-changes": { status: 201, body: change },
    });
    render(<App />);

    await userEvent.click(await screen.findByLabelText("Date to be announced"));
    expect(screen.queryByLabelText("Date")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Reason"), "Postponed");
    await userEvent.click(screen.getByRole("button", { name: "Propose" }));

    const post = await sent(calls, (c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ date: null, start_time: null, reason: "Postponed" });
  });

  it("says when another proposal is already waiting, with a link to it", async () => {
    serve({
      ...config, ...access("admin", ["propose_schedule_change"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/schedule-changes": { status: 409, body: { error: "change_already_proposed", change_id: "s9" } },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Reason"), "Moved");
    await userEvent.clear(screen.getByLabelText("Venue"));
    await userEvent.type(screen.getByLabelText("Venue"), "Elsewhere");
    await userEvent.click(screen.getByRole("button", { name: "Propose" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("already has a Schedule Change waiting");
    expect(screen.getByRole("link", { name: "See the waiting change" })).toHaveAttribute("href", "/schedule-changes");
  });

  it("takes the Super Admin straight to the confirm screen, without needing a reason", async () => {
    const calls = serve({
      ...config, ...access("super_admin", ["confirm_schedule_change", "propose_schedule_change", "manage_setup"]),
      "/api/ceremony-kinds": { body: kinds },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/schedule-changes": { status: 201, body: change },
      "/api/schedule-changes/s1/preview": { body: { ...change, reach: 0, no_invitations_sent_yet: true, stale: false } },
    });
    render(<App />);

    await userEvent.clear(await screen.findByLabelText("Venue"));
    await userEvent.type(screen.getByLabelText("Venue"), "Seed Lakeside Mandapa");
    await userEvent.click(screen.getByRole("button", { name: "Check and confirm" }));

    expect(JSON.parse(String((await sent(calls, (c) => c.init?.method === "POST")).init?.body))).toEqual({ venue: "Seed Lakeside Mandapa" });
    expect(await screen.findByRole("heading", { name: "Confirm a Schedule Change" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/schedule-changes/s1");
  });
});

describe("the confirm screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/schedule-changes/s1"));

  it("shows before and after with the changes marked, the proposer, the reason and the reach, and confirms with the reach seen", async () => {
    const calls = serve({
      ...config, ...access("super_admin", ["confirm_schedule_change"]),
      "/api/schedule-changes/s1/preview": { body: { ...change, reach: 0, no_invitations_sent_yet: true, stale: false } },
      "/api/schedule-changes/s1/confirm": { body: { ...change, status: "confirmed", reach_seen: 0 } },
      "/api/ceremonies/c2": { body: muhurtham },
    });
    render(<App />);

    const date = await screen.findByTestId("field-date");
    expect(date).toHaveAttribute("data-changed", "true");
    expect(date).toHaveTextContent("Sun, 14 Feb 2027");
    expect(date).toHaveTextContent("Mon, 15 Feb 2027");
    expect(screen.getByTestId("field-start_time")).toHaveAttribute("data-changed", "false");
    expect(screen.getByText(/Arvind Seedwell/)).toBeInTheDocument();
    expect(screen.getByText(/The priest moved it/)).toBeInTheDocument();
    expect(screen.getByTestId("reach")).toHaveTextContent("No Invitations have been sent to this Ceremony yet, so this change reaches no Household.");

    await userEvent.click(screen.getByRole("button", { name: "Confirm Schedule Change" }));

    const post = await sent(calls, (c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ reach_seen: 0 });
    expect(window.location.pathname).toBe("/ceremonies/c2");
  });

  it("refuses on a changed reach and shows the new count to check again", async () => {
    let previews = 0;
    serve({
      ...config, ...access("super_admin", ["confirm_schedule_change"]),
      "/api/schedule-changes/s1/preview": () => ({ body: { ...change, reach: previews++ === 0 ? 0 : 3, no_invitations_sent_yet: previews > 1 ? false : true, stale: false } }),
      "/api/schedule-changes/s1/confirm": { status: 409, body: { error: "reach_changed", reach: 3 } },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Confirm Schedule Change" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The number of Households this reaches has changed");
    expect(await screen.findByTestId("reach")).toHaveTextContent("3 Households");
  });

  it("tells anyone else they don't have permission", async () => {
    serve({ ...config, ...access("admin", ["propose_schedule_change"]), "/api/schedule-changes/s1/preview": { status: 403, body: { error: "forbidden" } } });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this/)).toBeInTheDocument();
  });
});

describe("the confirm screen shows a venue Place", () => {
  it("shows the venue Place now and after with where its pin came from", async () => {
    window.history.replaceState(null, "", "/schedule-changes/s1");
    const hall = { id: "p9", name: "Seed Lakeside Mandapa", city: "Bengaluru", lat: 12.97, lng: 77.59, pin_source: "hand" };
    serve({
      ...config, ...access("super_admin", ["confirm_schedule_change"]),
      "/api/schedule-changes/s1/preview": {
        body: { ...change, changed: ["venue_place_id"], after: { ...after, venue_place_id: "p9" }, before_venue_place: null, after_venue_place: hall, reach: 0, no_invitations_sent_yet: true, stale: false },
      },
    });
    render(<App />);

    const row = await screen.findByTestId("field-venue_place_id");
    expect(row).toHaveAttribute("data-changed", "true");
    expect(within(row).getByText("Seed Lakeside Mandapa, Bengaluru · Hand pin")).toBeInTheDocument();
  });
});

describe("the Schedule Changes list", () => {
  beforeEach(() => window.history.replaceState(null, "", "/schedule-changes"));

  it("shows the Super Admin the queue with a link to each confirm screen", async () => {
    serve({ ...config, ...access("super_admin", ["confirm_schedule_change"]), "/api/schedule-changes": { body: { changes: [change] } } });
    render(<App />);

    const item = await screen.findByTestId("schedule-change");
    expect(item).toHaveTextContent("Muhurtham");
    expect(item).toHaveTextContent("Arvind Seedwell");
    expect(within(item).getByRole("link", { name: "Check and confirm" })).toHaveAttribute("href", "/schedule-changes/s1");
  });

  it("shows an Admin what is waiting and their own proposals' status, with no confirm", async () => {
    const declined = { ...change, id: "s2", status: "declined", decided_by: "Meera Seedwell", decision_note: "Wrong year" };
    serve({ ...config, ...access("admin", ["propose_schedule_change"]), "/api/schedule-changes": { body: { changes: [change, declined] } } });
    render(<App />);

    const items = await screen.findAllByTestId("schedule-change");
    expect(items[0]).toHaveTextContent("Proposed");
    expect(items[1]).toHaveTextContent("Declined");
    expect(items[1]).toHaveTextContent("Wrong year");
    expect(screen.queryByRole("link", { name: "Check and confirm" })).not.toBeInTheDocument();
  });
});

describe("a Ceremony's schedule history and waiting change", () => {
  it("shows confirmed changes and the waiting one, and offers to propose", async () => {
    window.history.replaceState(null, "", "/ceremonies/c2");
    const history = [{ id: "s0", before: { ...before, date: null, start_time: null }, after: before, changed: ["date", "start_time"], proposed_by: "Arvind Seedwell", proposed_at: "2027-01-02T09:00:00Z", confirmed_by: "Meera Seedwell", confirmed_at: "2027-01-03T09:00:00Z", reason: null }];
    serve({ ...config, ...access("admin", ["propose_schedule_change"]), "/api/ceremonies/c2": { body: { ...muhurtham, has_proposed_change: true, proposed_change_id: "s1", history } } });
    render(<App />);

    const entry = await screen.findByTestId("schedule-history");
    expect(entry).toHaveTextContent("Date: Date to be announced → Sun, 14 Feb 2027");
    expect(entry).toHaveTextContent("Confirmed by Meera Seedwell");
    expect(screen.getByText("A Schedule Change is waiting for the Super Admin.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Propose a Schedule Change" })).not.toBeInTheDocument();
  });

  it("offers to propose when nothing is waiting", async () => {
    window.history.replaceState(null, "", "/ceremonies/c2");
    serve({ ...config, ...access("admin", ["propose_schedule_change"]), "/api/ceremonies/c2": { body: muhurtham } });
    render(<App />);

    expect(await screen.findByRole("link", { name: "Propose a Schedule Change" })).toHaveAttribute("href", "/ceremonies/c2/propose");
  });
});

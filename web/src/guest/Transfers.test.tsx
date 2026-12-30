import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearBundles } from "./i18n";

const TOKEN = "Ab".repeat(11);
const HOME = {
  kind: "household", language: "en", opens_on: null, household: { name: "Fakename family" },
  guests: [{ id: "g1", name: "Asha Fakename", age_group: "adult", ceremonies: ["c1"] }],
  ceremonies: [
    { id: "c1", name: "Muhurtham", kind: "marriage", city: "Bengaluru", date: "14 February", date_tba: false, start_time: null, venue: "Grounds", venue_tba: false, assets: [], external_links: {} },
  ],
};
const STAY = { guest_id: "g1", open: true, first_date: "2027-02-14", last_date: "2027-02-14", window: null, need: null, request: null };
type Ride = { ceremony_id: string; kind: string; city: string; need: object | null; request: string | null };
const KINDS = ["arrival", "to_ceremony", "from_ceremony", "departure"];
const who = { by: { kind: "household_link" }, at: "2026-12-20T10:00:00+00:00", on_behalf: false };
const RIDES: Ride[] = KINDS.map((kind) => ({ ceremony_id: "c1", kind, city: "Bengaluru", need: null, request: null }));

function serve(initial: Ride[] = RIDES) {
  const api = { sent: [] as { path: string; body: unknown }[], refuse: null as null | { status: number; error: string }, hold: null as Promise<void> | null };
  let rides = initial;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
      const answers = () => reply({ answers: [], stays: [STAY], travel: [], transfers: [{ guest_id: "g1", open: true, rides }] });
      if (url === "/config.json") return reply({ environment: "dev", release: "x", apiBase: "/api" });
      if (url.startsWith("/api/link/home")) return reply(HOME);
      if (url === "/api/link/rsvp") return answers();
      if (url === "/api/link/rsvp/guests/g1/transfers") {
        const body = JSON.parse(String(init!.body));
        api.sent.push({ path: url, body });
        if (api.hold) await api.hold;
        if (api.refuse) return reply({ error: api.refuse.error }, api.refuse.status);
        rides = rides.map((r) => {
          const sent = body.transfers.find((s: { kind: string }) => s.kind === r.kind);
          if (!sent) return r;
          const need = { value: sent.need, place: sent.place ?? null, city: sent.city ?? null, time: sent.time ?? null, ...who };
          return { ...r, need, request: sent.need === "needed" ? "requested" : null };
        });
        return answers();
      }
      return reply({}, 404);
    }),
  );
  return api;
}

async function visit() {
  window.history.replaceState(null, "", `/h#${TOKEN}`);
  render(<App />);
  return within(await screen.findByRole("group", { name: "Local rides for Asha Fakename" }));
}

const rideNamed = (card: Awaited<ReturnType<typeof visit>>, name: string) => within(card.getByRole("group", { name }));

describe("local rides on the link pages", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", "/");
  });

  it("asks about the four rides of a Ceremony and saves a needed one with its place, city and time", async () => {
    const api = serve();
    const card = await visit();
    expect(card.getByRole("heading", { name: "Muhurtham" })).toBeInTheDocument();
    for (const name of ["Muhurtham: When you arrive", "Muhurtham: To the Ceremony", "Muhurtham: From the Ceremony", "Muhurtham: When you leave"]) {
      expect(card.getByRole("group", { name })).toHaveTextContent("Not answered yet");
    }
    expect(card.getByRole("button", { name: "Save local rides" })).toBeDisabled();

    const arrival = rideNamed(card, "Muhurtham: When you arrive");
    await userEvent.click(arrival.getByRole("button", { name: "Needed" }));
    await userEvent.type(arrival.getByLabelText("Where to pick you up"), "Fakepur Junction");
    expect(arrival.getByLabelText("City")).toHaveValue("Bengaluru");
    await userEvent.type(arrival.getByLabelText("Arrival time"), "06:45");
    await userEvent.click(rideNamed(card, "Muhurtham: To the Ceremony").getByRole("button", { name: "Not needed" }));
    await userEvent.click(card.getByRole("button", { name: "Save local rides" }));

    await waitFor(() => expect(card.getByRole("group", { name: "Muhurtham: When you arrive" })).toHaveTextContent("Requested. The families will confirm."));
    expect(api.sent).toEqual([{
      path: "/api/link/rsvp/guests/g1/transfers",
      body: { transfers: [
        { ceremony_id: "c1", kind: "arrival", need: "needed", place: "Fakepur Junction", city: "Bengaluru", time: "06:45" },
        { ceremony_id: "c1", kind: "to_ceremony", need: "not_needed" },
      ] },
    }]);
    expect(card.getByRole("button", { name: "Save local rides" })).toBeDisabled();
  });

  it("asks for the place, city and time before sending a needed ride", async () => {
    const api = serve();
    const card = await visit();

    await userEvent.click(rideNamed(card, "Muhurtham: From the Ceremony").getByRole("button", { name: "Needed" }));
    await userEvent.click(card.getByRole("button", { name: "Save local rides" }));

    expect(card.getByRole("alert")).toHaveTextContent("Please give the place, city and time");
    expect(api.sent).toEqual([]);
  });

  it("says when the rides asked about have changed", async () => {
    const api = serve();
    const card = await visit();
    api.refuse = { status: 409, error: "transfer_not_open" };

    await userEvent.click(rideNamed(card, "Muhurtham: When you leave").getByRole("button", { name: "Not needed" }));
    await userEvent.click(card.getByRole("button", { name: "Save local rides" }));

    expect(await card.findByRole("alert")).toHaveTextContent("Your plans have changed");
  });

  it("keeps what is typed and chosen while a save is on its way, to be saved next", async () => {
    const api = serve();
    const card = await visit();
    const save = () => card.getByRole("button", { name: "Save local rides" });
    const arrival = rideNamed(card, "Muhurtham: When you arrive");
    await userEvent.click(arrival.getByRole("button", { name: "Needed" }));
    await userEvent.type(arrival.getByLabelText("Where to pick you up"), "Fakepur Junction");
    await userEvent.type(arrival.getByLabelText("Arrival time"), "06:45");
    await userEvent.click(save());
    await waitFor(() => expect(card.getByRole("status")).toHaveTextContent("Saved"));
    let release = () => {};
    api.hold = new Promise((resolve) => (release = resolve));

    // Send Not needed, which drops the details; then want the ride again while that is on its way.
    await userEvent.click(arrival.getByRole("button", { name: "Not needed" }));
    await userEvent.click(save());
    await userEvent.click(arrival.getByRole("button", { name: "Needed" }));
    await userEvent.click(rideNamed(card, "Muhurtham: When you leave").getByRole("button", { name: "Not needed" }));
    expect(save()).toBeDisabled(); // one save at a time
    expect(card.getByRole("status")).toHaveTextContent("Saving");
    api.hold = null;
    release();

    await waitFor(() => expect(card.getByRole("status")).toHaveTextContent("Changes not saved yet"));
    expect(arrival.getByLabelText("Where to pick you up")).toHaveValue("Fakepur Junction");
    expect(arrival.getByLabelText("Arrival time")).toHaveValue("06:45");
    await userEvent.click(save());
    await waitFor(() => expect(card.getByRole("status")).toHaveTextContent("Saved"));
    expect((api.sent.at(-1)!.body as { transfers: object[] }).transfers).toEqual([
      { ceremony_id: "c1", kind: "arrival", need: "needed", place: "Fakepur Junction", city: "Bengaluru", time: "06:45" },
      { ceremony_id: "c1", kind: "departure", need: "not_needed" },
    ]);
  });

  it("says who answered and when under a saved ride", async () => {
    serve([{ ...RIDES[0], need: { value: "not_needed", place: null, city: null, time: null, ...who } }]);
    const card = await visit();

    const when = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(who.at));
    const line = card.getByText(/^Updated on/);
    expect(line.outerHTML).toBe(`<p class="text-sm text-stone-600">Updated on the Household Link, ${when}</p>`);
  });
});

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
const leg = (direction: string, from: string, to: string) => ({ direction, from, to, need: null, request: null, split_from: null });
const OUT = leg("outbound", "Chennai", "Bengaluru");
const BACK = leg("return", "Bengaluru", "Chennai");
const who = { by: { kind: "household_link" }, at: "2026-12-20T10:00:00+00:00", on_behalf: false };

function serve(journey: { legs: ReturnType<typeof leg>[]; home_known?: boolean }) {
  const api = {
    travel: [{ guest_id: "g1", open: true, home_known: true, ...journey }] as object[],
    sent: [] as { path: string; body: unknown }[],
    refuse: null as null | { status: number; error: string },
    hold: null as Promise<void> | null,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
      if (url === "/config.json") return reply({ environment: "dev", release: "x", apiBase: "/api" });
      if (url.startsWith("/api/link/home")) return reply(HOME);
      if (url === "/api/link/rsvp") return reply({ answers: [], stays: [STAY], travel: api.travel });
      if (url === "/api/link/rsvp/guests/g1/travel") {
        const body = JSON.parse(String(init!.body));
        api.sent.push({ path: url, body });
        if (api.hold) await api.hold;
        if (api.refuse) return reply({ error: api.refuse.error }, api.refuse.status);
        api.travel = [{
          guest_id: "g1", open: true, home_known: true,
          legs: journey.legs.map((l) => {
            const sent = body.legs.find((s: { from: string }) => s.from === l.from);
            return sent ? { ...l, need: { value: sent.need, ...who }, request: sent.need === "host_arranged" ? "requested" : null } : l;
          }),
        }];
        return reply({ answers: [], stays: [STAY], travel: api.travel });
      }
      return reply({}, 404);
    }),
  );
  return api;
}

async function visit() {
  window.history.replaceState(null, "", `/h#${TOKEN}`);
  render(<App />);
  return within(await screen.findByRole("group", { name: "Journey for Asha Fakename" }));
}

describe("travel legs on the link pages", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", "/");
  });

  it("asks about each leg of the journey and saves only what was chosen", async () => {
    const api = serve({ legs: [OUT, BACK] });
    const journey = await visit();
    expect(journey.getByRole("button", { name: "Save journey" })).toBeDisabled();
    const out = within(journey.getByRole("group", { name: "Chennai to Bengaluru" }));
    expect(journey.getByRole("group", { name: "Bengaluru to Chennai" })).toHaveTextContent("Not answered yet");

    await userEvent.click(out.getByRole("button", { name: "Please arrange it for us" }));
    await userEvent.click(journey.getByRole("button", { name: "Save journey" }));

    await waitFor(() => expect(journey.getByRole("group", { name: "Chennai to Bengaluru" })).toHaveTextContent("Requested. The families will confirm."));
    expect(api.sent).toEqual([{
      path: "/api/link/rsvp/guests/g1/travel",
      body: { legs: [{ direction: "outbound", from: "Chennai", to: "Bengaluru", need: "host_arranged" }] },
    }]);
    expect(journey.getByRole("button", { name: "Save journey" })).toBeDisabled();
  });

  it("says when the journey has changed since the page was loaded", async () => {
    const api = serve({ legs: [OUT] });
    const journey = await visit();
    api.refuse = { status: 409, error: "travel_leg_changed" };

    await userEvent.click(journey.getByRole("button", { name: "Not needed" }));
    await userEvent.click(journey.getByRole("button", { name: "Save journey" }));

    expect(await journey.findByRole("alert")).toHaveTextContent("Your journey has changed");
  });

  it("says that the families need the home city for the journeys from home", async () => {
    serve({ legs: [], home_known: false });
    const journey = await visit();

    expect(journey.getByText(/don't have your home city yet/)).toBeInTheDocument();
    expect(journey.queryByRole("button", { name: "Save journey" })).toBeNull();
  });

  it("keeps what is chosen while a save is on its way, to be saved next", async () => {
    const api = serve({ legs: [OUT, BACK] });
    const journey = await visit();
    const leg = (name: string) => within(journey.getByRole("group", { name }));
    const save = () => journey.getByRole("button", { name: "Save journey" });
    let release = () => {};
    api.hold = new Promise((resolve) => (release = resolve));

    await userEvent.click(leg("Chennai to Bengaluru").getByRole("button", { name: "Please arrange it for us" }));
    await userEvent.click(save());
    await userEvent.click(leg("Chennai to Bengaluru").getByRole("button", { name: "Not needed" }));
    await userEvent.click(leg("Bengaluru to Chennai").getByRole("button", { name: "Please arrange it for us" }));
    expect(save()).toBeDisabled(); // one save at a time
    expect(journey.getByRole("status")).toHaveTextContent("Saving");
    api.hold = null;
    release();

    await waitFor(() => expect(journey.getByRole("status")).toHaveTextContent("Changes not saved yet"));
    expect(leg("Chennai to Bengaluru").getByRole("button", { name: "Not needed" })).toHaveAttribute("aria-pressed", "true");
    expect(leg("Bengaluru to Chennai").getByRole("button", { name: "Please arrange it for us" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(save());
    await waitFor(() => expect(journey.getByRole("status")).toHaveTextContent("Saved"));
    expect(api.sent.map((s) => (s.body as { legs: { from: string; need: string }[] }).legs.map((l) => `${l.from} ${l.need}`))).toEqual([
      ["Chennai host_arranged"],
      ["Chennai not_needed", "Bengaluru host_arranged"],
    ]);
  });

  it("says who answered and when under a saved leg", async () => {
    serve({ legs: [{ ...OUT, need: { value: "self_arranged", ...who, by: { kind: "guest_link", name: "Asha Fakename" } } } as never] });
    const journey = await visit();

    const when = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(who.at));
    const line = journey.getByText(/^Updated on/);
    expect(line.outerHTML).toBe(`<p class="text-sm text-stone-600">Updated on Asha Fakename's Guest Link, ${when}</p>`);
  });
});

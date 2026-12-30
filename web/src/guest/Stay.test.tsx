import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearBundles } from "./i18n";

const TOKEN = "Ab".repeat(11);
const HOME = {
  kind: "household", language: "en", opens_on: null, household: { name: "Fakename family" },
  guests: [
    { id: "g1", name: "Asha Fakename", age_group: "adult", ceremonies: ["c1"] },
    { id: "g2", name: "Bala Fakename", age_group: "child", ceremonies: ["c2"] },
  ],
  ceremonies: [
    { id: "c1", name: "Muhurtham", kind: "marriage", city: "Bengaluru", date: "14 February", date_tba: false, start_time: null, venue: "Grounds", venue_tba: false, assets: [], external_links: {} },
    { id: "c2", name: "Beach Party", kind: "reception_party", city: "Puducherry", date: "Date to be announced", date_tba: true, start_time: null, venue: "TBA", venue_tba: true, assets: [], external_links: {} },
  ],
};
const open = (guest_id: string) => ({ guest_id, open: true, first_date: "2027-02-14", last_date: "2027-02-14", window: null, need: null, request: null });
const closed = (guest_id: string) => ({ guest_id, open: false, first_date: null, last_date: null, window: null, need: null, request: null });
const who = { by: { kind: "household_link" }, at: "2026-12-20T10:00:00+00:00", on_behalf: false };

function serve(stays: unknown[]) {
  const api = { stays, sent: [] as { path: string; body: unknown }[], refuse: null as null | { status: number; error: string }, hold: null as Promise<void> | null };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
      if (url === "/config.json") return reply({ environment: "dev", release: "x", apiBase: "/api" });
      if (url.startsWith("/api/link/home")) return reply(HOME);
      if (url === "/api/link/rsvp") return reply({ answers: [], stays: api.stays });
      if (url.startsWith("/api/link/rsvp/guests/")) {
        const body = JSON.parse(String(init!.body));
        api.sent.push({ path: url, body });
        if (api.hold) await api.hold;
        if (api.refuse) return reply({ error: api.refuse.error }, api.refuse.status);
        api.stays = [{
          ...(api.stays[0] as object), ...(body.window && { window: { ...body.window, ...who } }),
          ...(body.need && { need: { value: body.need, ...who }, request: body.need === "host_arranged" ? "requested" : null }),
        }];
        return reply({ answers: [], stays: api.stays });
      }
      return reply({}, 404);
    }),
  );
  return api;
}

async function visit() {
  window.history.replaceState(null, "", `/h#${TOKEN}`);
  render(<App />);
  return screen.findByRole("region", { name: "Travel and stay" });
}

const form = (guest: string) => screen.getByRole("group", { name: `Travel and stay for ${guest}` });

describe("travel and stay on the link pages", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", "/");
  });

  it("asks only those coming, and says they open once the date is announced", async () => {
    serve([open("g1"), closed("g2")]);
    const section = await visit();

    expect(section).toHaveTextContent("These are requests the families will confirm, not bookings.");
    expect(within(form("Asha Fakename")).getByLabelText("Arrival date")).toBeInTheDocument();
    expect(within(section).queryByRole("group", { name: "Travel and stay for Bala Fakename" })).toBeNull();
    expect(section).toHaveTextContent("Bala Fakename: travel and stay questions open once the date is announced.");
  });

  it("says who it is for when nobody is coming yet", async () => {
    serve([]);
    expect(await visit()).toHaveTextContent("Say who is attending and save first");
  });

  it("saves the dates and the need, and shows the request as one the families will confirm", async () => {
    const api = serve([open("g1")]);
    await visit();
    const asha = within(form("Asha Fakename"));
    expect(asha.getByRole("button", { name: "Save travel and stay" })).toBeDisabled();

    await userEvent.type(asha.getByLabelText("Arrival date"), "2027-02-13");
    await userEvent.type(asha.getByLabelText("Departure date"), "2027-02-15");
    await userEvent.click(asha.getByRole("button", { name: "Please arrange it for us" }));
    await userEvent.click(asha.getByRole("button", { name: "Save travel and stay" }));

    await waitFor(() => expect(form("Asha Fakename")).toHaveTextContent("Requested. The families will confirm."));
    expect(api.sent).toEqual([{
      path: "/api/link/rsvp/guests/g1/stay",
      body: { window: { arrival: "2027-02-13", departure: "2027-02-15" }, need: "host_arranged" },
    }]);
  });

  it("takes one date for arriving and leaving the same day", async () => {
    const api = serve([open("g1")]);
    await visit();
    const asha = within(form("Asha Fakename"));

    await userEvent.click(asha.getByLabelText("Arriving and leaving the same day"));
    expect(asha.queryByLabelText("Departure date")).toBeNull();
    await userEvent.type(asha.getByLabelText("Date"), "2027-02-14");
    await userEvent.click(asha.getByRole("button", { name: "Save travel and stay" }));

    await waitFor(() => expect(api.sent).toHaveLength(1));
    expect(api.sent[0].body).toEqual({ window: { arrival: "2027-02-14", departure: "2027-02-14" } });
  });

  it("says which days the dates must include, and keeps what was typed", async () => {
    const api = serve([open("g1")]);
    await visit();
    const asha = within(form("Asha Fakename"));
    api.refuse = { status: 422, error: "stay_window_misses_ceremony" };

    await userEvent.type(asha.getByLabelText("Arrival date"), "2027-02-15");
    await userEvent.type(asha.getByLabelText("Departure date"), "2027-02-16");
    await userEvent.click(asha.getByRole("button", { name: "Save travel and stay" }));

    expect(await asha.findByRole("alert")).toHaveTextContent("must include 14 Feb");
    expect(asha.getByLabelText("Arrival date")).toHaveValue("2027-02-15");
  });

  it("names the days as they are now after a refusal, keeping what was typed", async () => {
    const api = serve([open("g1")]);
    await visit();
    const asha = within(form("Asha Fakename"));
    api.refuse = { status: 422, error: "stay_window_misses_ceremony" };
    await userEvent.type(asha.getByLabelText("Arrival date"), "2027-02-14");
    await userEvent.type(asha.getByLabelText("Departure date"), "2027-02-14");
    await userEvent.click(asha.getByRole("button", { name: "Please arrange it for us" }));
    api.stays = [{ ...open("g1"), first_date: "2027-02-20", last_date: "2027-02-21" }]; // moved while the page was open

    await userEvent.click(asha.getByRole("button", { name: "Save travel and stay" }));

    await waitFor(() => expect(asha.getByRole("alert")).toHaveTextContent("must include 20 Feb – 21 Feb"));
    expect(asha.getByLabelText("Arrival date")).toHaveValue("2027-02-14");
    expect(asha.getByRole("button", { name: "Please arrange it for us" })).toHaveAttribute("aria-pressed", "true");
    expect(asha.getByRole("button", { name: "Save travel and stay" })).toBeEnabled();
  });

  it("flags saved dates that no longer include the days they are coming to", async () => {
    const window = { arrival: "2027-02-12", departure: "2027-02-13", ...who };
    serve([{ ...open("g1"), window, misses_ceremony: true }]);
    await visit();

    expect(form("Asha Fakename")).toHaveTextContent("Your dates must include 14 Feb");
  });

  it("keeps what is changed while a save is on its way, to be saved next", async () => {
    const api = serve([open("g1")]);
    await visit();
    const asha = within(form("Asha Fakename"));
    const save = () => asha.getByRole("button", { name: "Save travel and stay" });
    let release = () => {};
    api.hold = new Promise((resolve) => (release = resolve));

    await userEvent.type(asha.getByLabelText("Arrival date"), "2027-02-14");
    await userEvent.type(asha.getByLabelText("Departure date"), "2027-02-14");
    await userEvent.click(asha.getByRole("button", { name: "Please arrange it for us" }));
    await userEvent.click(save());
    await userEvent.clear(asha.getByLabelText("Departure date"));
    await userEvent.type(asha.getByLabelText("Departure date"), "2027-02-16");
    await userEvent.click(asha.getByRole("button", { name: "Not needed" }));
    expect(save()).toBeDisabled(); // one save at a time
    expect(asha.getByRole("status")).toHaveTextContent("Saving");
    api.hold = null;
    release();

    // The dates sent are one day; the change made since stays on the two fields.
    await waitFor(() => expect(asha.getByRole("status")).toHaveTextContent("Changes not saved yet"));
    expect(asha.getByLabelText("Arrival date")).toHaveValue("2027-02-14");
    expect(asha.getByLabelText("Departure date")).toHaveValue("2027-02-16");
    expect(asha.getByRole("button", { name: "Not needed" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(save());
    await waitFor(() => expect(asha.getByRole("status")).toHaveTextContent("Saved"));
    expect(api.sent.at(-1)!.body).toEqual({ window: { arrival: "2027-02-14", departure: "2027-02-16" }, need: "not_needed" });
  });

  it("says who answered and when under a saved stay", async () => {
    serve([{ ...open("g1"), need: { value: "not_needed", ...who } }]);
    await visit();

    const when = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(who.at));
    const line = within(form("Asha Fakename")).getByText(/^Updated on/);
    expect(line.outerHTML).toBe(`<p class="text-sm text-stone-600">Updated on the Household Link, ${when}</p>`);
  });
});

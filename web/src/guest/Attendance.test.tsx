import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearBundles } from "./i18n";

const TOKEN = "Ab".repeat(11);

const HOME = {
  kind: "household", language: "en", opens_on: null, household: { name: "Fakename family" },
  guests: [
    { id: "g1", name: "Asha Fakename", age_group: "adult", ceremonies: ["c1", "c2"] },
    { id: "g2", name: "Bala Fakename", age_group: "child", ceremonies: ["c2"] },
  ],
  ceremonies: [
    { id: "c1", name: "Muhurtham", kind: "marriage", city: "Bengaluru", date: "14 February", date_tba: false, start_time: null, venue: "Grounds", venue_tba: false },
    { id: "c2", name: "Beach Party", kind: "reception_party", city: "Puducherry", date: "Date to be announced", date_tba: true, start_time: null, venue: "Venue to be announced", venue_tba: true },
  ],
};

type Answer = { guest_id: string; ceremony_id: string; answer: string; by?: { kind: string; name?: string }; overridden?: boolean };
const entry = (a: Answer) => ({ by: { kind: "household_link" }, at: "2026-12-20T10:00:00+00:00", on_behalf: false, overridden: false, ...a });

/** A stand-in API holding the answers; `fail` sets the status the next saves answer with. */
function serve(initial: Answer[] = []) {
  const api = { answers: initial.map(entry), sent: [] as Answer[][], fail: 0, hold: null as Promise<void> | null, home: { status: 200, body: HOME as unknown } };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
      if (url === "/config.json") return reply({ environment: "dev", release: "x", apiBase: "/api" });
      if (url.startsWith("/api/link/home")) return reply(api.home.body, api.home.status);
      if (url === "/api/link/rsvp") return reply({ answers: api.answers });
      if (url === "/api/link/consents") return reply({ consents: [] });
      if (url === "/api/link/rsvp/attendance") {
        const sent: Answer[] = JSON.parse(String(init!.body)).answers;
        api.sent.push(sent);
        if (api.hold) await api.hold;
        if (api.fail) return reply({ error: api.fail === 409 ? "overridden" : "x" }, api.fail);
        for (const a of sent) api.answers = [...api.answers.filter((o) => o.guest_id !== a.guest_id || o.ceremony_id !== a.ceremony_id), entry(a)];
        return reply({ answers: api.answers });
      }
      return reply({}, 404);
    }),
  );
  return api;
}

async function open() {
  window.history.replaceState(null, "", `/h#${TOKEN}`);
  render(<App />);
  await screen.findByRole("button", { name: "Save answers" });
}

const row = (guest: string, ceremony: string) => screen.getByRole("group", { name: `${guest}, ${ceremony}` });
const button = (guest: string, ceremony: string, name: string) => within(row(guest, ceremony)).getByRole("button", { name });
const pressed = (guest: string, ceremony: string) =>
  within(row(guest, ceremony)).queryAllByRole("button", { pressed: true }).map((b) => b.textContent);
const save = () => screen.getByRole("button", { name: "Save answers" });

describe("answering who is coming", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", "/");
  });

  it("has a row for each invited Guest in each Ceremony, with Not answered yet apart from Not attending", async () => {
    serve([{ guest_id: "g1", ceremony_id: "c1", answer: "not_attending" }]);
    await open();

    expect(pressed("Asha Fakename", "Muhurtham")).toEqual(["Not attending"]);
    expect(row("Asha Fakename", "Muhurtham")).toHaveTextContent("Updated on the Household Link");
    expect(pressed("Bala Fakename", "Beach Party")).toEqual([]);
    expect(row("Bala Fakename", "Beach Party")).toHaveTextContent("Not answered yet");
    expect(screen.queryByRole("group", { name: "Bala Fakename, Muhurtham" })).not.toBeInTheDocument();
    expect(save()).toBeDisabled();
  });

  it("saves only what was changed, and says so", async () => {
    const api = serve();
    await open();

    await userEvent.click(button("Asha Fakename", "Muhurtham", "Attending"));
    expect(screen.getByRole("status")).toHaveTextContent("Changes not saved yet");
    await userEvent.click(save());

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved"));
    expect(api.sent).toEqual([[{ guest_id: "g1", ceremony_id: "c1", answer: "attending" }]]);
    expect(pressed("Asha Fakename", "Muhurtham")).toEqual(["Attending"]);
    expect(save()).toBeDisabled();
  });

  it("fills every row that can change with Attending, to adjust before saving", async () => {
    const api = serve([{ guest_id: "g1", ceremony_id: "c1", answer: "not_attending", by: { kind: "staff", name: "Ravi Admin" }, overridden: true }]);
    await open();

    await userEvent.click(screen.getByRole("button", { name: "Everyone is coming to everything" }));
    expect(pressed("Asha Fakename", "Beach Party")).toEqual(["Attending"]);
    expect(pressed("Asha Fakename", "Muhurtham")).toEqual(["Not attending"]); // overridden: left alone
    expect(api.sent).toEqual([]);
    await userEvent.click(button("Bala Fakename", "Beach Party", "Not attending"));
    await userEvent.click(save());

    await waitFor(() => expect(api.sent).toHaveLength(1));
    expect(api.sent[0]).toEqual([
      { guest_id: "g1", ceremony_id: "c2", answer: "attending" },
      { guest_id: "g2", ceremony_id: "c2", answer: "not_attending" },
    ]);
  });

  it("shows an overridden answer read only, with who and why", async () => {
    serve([{ guest_id: "g1", ceremony_id: "c1", answer: "attending", by: { kind: "staff", name: "Ravi Admin" }, overridden: true }]);
    await open();

    expect(button("Asha Fakename", "Muhurtham", "Attending")).toBeDisabled();
    expect(button("Asha Fakename", "Muhurtham", "Not attending")).toBeDisabled();
    expect(row("Asha Fakename", "Muhurtham")).toHaveTextContent("Ravi Admin");
    expect(row("Asha Fakename", "Muhurtham")).toHaveTextContent("Please ask them if it needs to change");
  });

  it("keeps the choices when saving fails, and saves them on the next try", async () => {
    const api = serve();
    await open();
    await userEvent.click(button("Asha Fakename", "Muhurtham", "Attending"));
    api.fail = 503;

    await userEvent.click(save());

    expect(await screen.findByRole("alert")).toHaveTextContent("Not saved");
    expect(pressed("Asha Fakename", "Muhurtham")).toEqual(["Attending"]);
    api.fail = 0;
    await userEvent.click(save());
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved"));
  });

  it("reloads after an answer was overridden meanwhile, keeping the other choices", async () => {
    const api = serve();
    await open();
    await userEvent.click(button("Asha Fakename", "Muhurtham", "Attending"));
    await userEvent.click(button("Asha Fakename", "Beach Party", "Attending"));
    api.fail = 409;
    api.answers = [entry({ guest_id: "g1", ceremony_id: "c1", answer: "not_attending", overridden: true })];

    await userEvent.click(save());

    expect(await screen.findByRole("alert")).toHaveTextContent("Save again");
    expect(pressed("Asha Fakename", "Muhurtham")).toEqual(["Not attending"]);
    api.fail = 0;
    await userEvent.click(save());
    await waitFor(() => expect(api.sent.at(-1)).toEqual([{ guest_id: "g1", ceremony_id: "c2", answer: "attending" }]));
  });

  it("keeps a choice changed back while the save is on its way, and sends one save at a time", async () => {
    const api = serve([{ guest_id: "g1", ceremony_id: "c1", answer: "not_attending" }]);
    await open();
    let release = () => {};
    api.hold = new Promise((resolve) => (release = resolve));

    await userEvent.click(button("Asha Fakename", "Muhurtham", "Attending"));
    await userEvent.click(save());
    await userEvent.click(button("Asha Fakename", "Muhurtham", "Not attending"));
    expect(screen.getByRole("status")).toHaveTextContent("Saving");
    expect(save()).toBeDisabled();
    release();

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Changes not saved yet"));
    expect(pressed("Asha Fakename", "Muhurtham")).toEqual(["Not attending"]);
    await userEvent.click(save());
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved"));
    expect(api.sent.map((sent) => sent[0].answer)).toEqual(["attending", "not_attending"]);
  });

  it("shows that the link doesn't work when it was stopped while the page was open", async () => {
    const api = serve();
    await open();
    api.fail = 404;
    api.home = { status: 404, body: { error: "link_not_found" } };

    await userEvent.click(button("Asha Fakename", "Muhurtham", "Attending"));
    await userEvent.click(save());

    expect(await screen.findByRole("heading", { name: "This link doesn't work" })).toBeInTheDocument();
  });

  it("shows the invitation again, keeping the other choices, when it changed while the page was open", async () => {
    const api = serve();
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Everyone is coming to everything" }));
    api.fail = 404;
    api.home = { status: 200, body: { ...HOME, guests: [HOME.guests[0]] } };

    await userEvent.click(save());

    expect(await screen.findByRole("alert")).toHaveTextContent("The invitation has changed");
    await waitFor(() => expect(screen.queryByRole("group", { name: "Bala Fakename, Beach Party" })).not.toBeInTheDocument());
    expect(pressed("Asha Fakename", "Muhurtham")).toEqual(["Attending"]);
    api.fail = 0;
    await userEvent.click(save());
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved"));
    expect(api.sent.at(-1)!.map((a) => a.guest_id)).toEqual(["g1", "g1"]);
  });

  it("says who answered and when under a saved answer", async () => {
    serve([{ guest_id: "g1", ceremony_id: "c1", answer: "attending", by: { kind: "staff", name: "Ravi Admin" } }]);
    await open();

    const when = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date("2026-12-20T10:00:00+00:00"));
    const line = within(row("Asha Fakename", "Muhurtham")).getByText(/^Entered for you/);
    expect(line.outerHTML).toBe(`<p class="text-sm text-stone-600">Entered for you by Ravi Admin, ${when}</p>`);
  });
});

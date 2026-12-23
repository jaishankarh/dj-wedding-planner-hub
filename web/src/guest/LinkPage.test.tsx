import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { linkToken } from "../api";
import { clearBundles } from "./i18n";

const TOKEN = "Ab".repeat(11); // token-shaped (22 base64url characters); real ones are random

type Call = { url: string; headers: Headers };

function serve(answer: (call: Call) => { status: number; body: unknown }, bundles: Record<string, Record<string, string>> = {}) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const call = { url: String(input), headers: new Headers(init?.headers) };
      if (call.url === "/config.json") return new Response(JSON.stringify({ environment: "dev", release: "x", apiBase: "/api" }));
      const language = call.url.match(/^\/api\/translations\/(\w+)$/)?.[1];
      if (language) return new Response(JSON.stringify(bundles[language] ?? {}));
      if (call.url === "/api/link/rsvp") return new Response(JSON.stringify({ answers: [] }));
      calls.push(call);
      const { status, body } = answer(call);
      return new Response(JSON.stringify(body), { status });
    }),
  );
  return calls;
}

const MUHURTHAM = {
  id: "c1", name: "Muhurtham", kind: "marriage", city: "Bengaluru", date: "Sunday, 14 February 2027", date_tba: false,
  start_time: "7:30 AM", venue: "Seed Palace Grounds", venue_tba: false,
};
const PARTY = {
  id: "c2", name: "Beach Party", kind: "reception_party", city: "Puducherry", date: "Date to be announced", date_tba: true,
  start_time: null, venue: "Venue to be announced", venue_tba: true,
};
const HOME = {
  kind: "household", language: "en", opens_on: null, household: { name: "Fakename family" },
  guests: [
    { id: "g1", name: "Asha Fakename", age_group: "adult", ceremonies: ["c1", "c2"] },
    { id: "g2", name: "Bala Fakename", age_group: "child", ceremonies: ["c2"] },
    { id: "g3", name: "Chitra Fakename", age_group: "teen", ceremonies: [] },
  ],
  ceremonies: [MUHURTHAM, PARTY],
};

const card = (name: string) => screen.getByRole("heading", { name }).closest("article")!;

describe("the link pages (/h and /g)", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", "/");
  });

  it("sends the token from the address's fragment only in the X-Link-Token header", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    const calls = serve(() => ({ status: 200, body: HOME }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Fakename family" })).toBeInTheDocument();
    expect(calls.map((c) => c.url)).toEqual(["/api/link/home"]);
    expect(calls[0].headers.get("X-Link-Token")).toBe(TOKEN);
  });

  it("shows each Guest with their Age Group and the Ceremonies they are invited to", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    serve(() => ({ status: 200, body: HOME }));
    render(<App />);

    const guest = (await screen.findAllByRole("listitem")).find((li) => within(li).queryByText("Bala Fakename"))!;
    expect(within(guest).getByText("Child")).toBeInTheDocument();
    expect(within(guest).getByText("Beach Party")).toBeInTheDocument();
    expect(within(guest).queryByText("Muhurtham")).not.toBeInTheDocument();
    expect(screen.getByText("No Ceremonies yet")).toBeInTheDocument(); // Chitra
  });

  it("shows each Ceremony with its Kind, day, time, venue, city and who is invited", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    serve(() => ({ status: 200, body: HOME }));
    render(<App />);
    await screen.findByRole("heading", { name: "Muhurtham" });

    const muhurtham = card("Muhurtham");
    expect(muhurtham).toHaveTextContent("Marriage");
    expect(muhurtham).toHaveTextContent("Sunday, 14 February 2027 · 7:30 AM");
    expect(muhurtham).toHaveTextContent("Seed Palace Grounds, Bengaluru");
    expect(muhurtham).toHaveTextContent("Asha Fakename");
    expect(muhurtham).not.toHaveTextContent("Bala Fakename");
    const party = card("Beach Party");
    expect(party).toHaveTextContent("Date to be announced");
    expect(party).toHaveTextContent("Venue to be announced, Puducherry");
  });

  it("puts the gate slot before the Ceremonies, where answers go", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    serve(() => ({ status: 200, body: HOME }));
    render(<App />);

    const slot = await screen.findByTestId("gate-slot");
    expect(slot.compareDocumentPosition(card("Muhurtham")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("opens a Guest Link on its own Guest, with the rest of the Household after", async () => {
    window.history.replaceState(null, "", `/g#${TOKEN}`);
    const guests = [HOME.guests[1], HOME.guests[0], HOME.guests[2]];
    serve(() => ({ status: 200, body: { ...HOME, kind: "guest", opens_on: "g2", guests } }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Bala Fakename" })).toBeInTheDocument();
    const own = screen.getByRole("region", { name: "Your Ceremonies" });
    expect(within(own).getByRole("heading", { name: "Beach Party" })).toBeInTheDocument();
    expect(within(own).queryByRole("heading", { name: "Muhurtham" })).not.toBeInTheDocument();
    const others = screen.getByRole("region", { name: "Others in your Household" });
    expect(within(others).getByRole("heading", { name: "Muhurtham" })).toBeInTheDocument();
  });

  it("opens in the Household's Preferred Language and switches on the page, keeping the link", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    const bundles = { ta: { "link.ceremonies": "[த] Ceremonies" }, kn: { "link.ceremonies": "[ಕ] Ceremonies" } };
    const calls = serve(({ url }) => ({ status: 200, body: { ...HOME, language: url.endsWith("lang=kn") ? "kn" : "ta" } }), bundles);
    render(<App />);
    expect(await screen.findByText("[த] Ceremonies")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "ಕನ್ನಡ" }));

    expect(await screen.findByText("[ಕ] Ceremonies")).toBeInTheDocument();
    expect(calls.at(-1)!.url).toBe("/api/link/home?lang=kn");
    expect(document.documentElement.lang).toBe("kn");
    expect(window.location.search + window.location.hash).toBe(`?lang=kn#${TOKEN}`);
  });

  it("shows the same friendly answer for a link the API doesn't know", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    serve(() => ({ status: 404, body: { error: "link_not_found" } }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "This link doesn't work" })).toBeInTheDocument();
  });

  it("doesn't call a working link broken when the server can't be reached, and tries again", async () => {
    window.history.replaceState(null, "", `/h#${TOKEN}`);
    let up = false;
    serve(() => (up ? { status: 200, body: HOME } : { status: 503, body: {} }));
    render(<App />);
    expect(await screen.findByText("Something went wrong. Please try again in a minute.")).toBeInTheDocument();
    expect(screen.queryByText("This link doesn't work")).not.toBeInTheDocument();

    up = true;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("heading", { name: "Fakename family" })).toBeInTheDocument();
  });

  it("asks the API nothing when the address has no token, and doesn't send a sign-in", async () => {
    window.history.replaceState(null, "", "/h");
    const calls = serve(() => ({ status: 500, body: {} }));
    render(<App />);

    expect(await screen.findByRole("heading", { name: "This link doesn't work" })).toBeInTheDocument();
    // Only the public Help Number (Spec 5.1, #273), never the link check or a session.
    expect(calls.filter((c) => c.url !== "/api/help-number")).toEqual([]);
    expect(window.location.pathname).toBe("/h");
  });
});

describe("linkToken", () => {
  it.each([
    [`#${TOKEN}`, TOKEN],
    ["", null],
    ["#", null],
    ["#not a token", null],
    [`#${TOKEN}extra`, null],
  ])("reads %j as %j", (hash, expected) => {
    expect(linkToken(hash)).toBe(expected);
  });
});

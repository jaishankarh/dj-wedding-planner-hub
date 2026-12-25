import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearBundles } from "./i18n";

// Health Notes and Your consents on the link pages (Spec 4.1, #210).

const TOKEN = "Ab".repeat(11);
const PADMA = { id: "g-padma", name: "Padma Fakename", age_group: "adult", ceremonies: [] };
const KIRAN = { id: "g-kiran", name: "Kiran Fakename", age_group: "child", ceremonies: [] };
const HOME = { kind: "household", language: "en", opens_on: null, household: { name: "Fakename family" }, guests: [PADMA, KIRAN], ceremonies: [] };

type Consent = Record<string, unknown>;
const consent = (over: Consent): Consent => ({
  id: "c1", kind: "health_note", guest: { id: PADMA.id, name: PADMA.name }, given_by: { id: PADMA.id, name: PADMA.name },
  given_as: "self", via: "household_link", version: 2, language: "en", given_at: "2027-01-04T09:00:00+00:00",
  current: true, withdrawn_at: null, withdrawable: true, ...over,
});
const NOTICE = consent({ id: "c0", kind: "privacy_notice", guest: null, given_by: null, given_as: null, withdrawable: false });

type Server = { consents: Consent[]; home: typeof HOME; calls: { method: string; url: string; body: unknown }[]; refusePut: number | null };

function serve(home: Record<string, unknown> = HOME, consents: Consent[] = [NOTICE]) {
  const server: Server = { consents, home: home as typeof HOME, calls: [], refusePut: null };
  const reply = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === "/config.json") return reply({ environment: "dev", release: "x", apiBase: "/api" });
      if (url.startsWith("/api/translations/") || url === "/api/help-number") return reply({});
      server.calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : null });
      if (url.startsWith("/api/link/home")) return reply(server.home);
      if (url === "/api/link/rsvp") return reply({ answers: [] });
      if (url === "/api/link/consents") return reply({ consents: server.consents });
      if (url.startsWith("/api/link/consent-wording/"))
        return reply({ kind: "health_note", version: 2, language: "en", text: ["Health Note for Padma Fakename.", "Every look is recorded."] });
      if (url.endsWith("/guardian-consent")) {
        server.consents = [agreedFor(KIRAN), ...server.consents];
        return reply(null, 204);
      }
      if (url.endsWith("/health-note") && method === "PUT") {
        if (server.refusePut) {
          const status = server.refusePut;
          server.refusePut = null;
          return reply({ error: "wording_changed", version: 3 }, status);
        }
        server.consents = [consent({ id: "c2" }), ...server.consents];
        return reply(null, 204);
      }
      if (url.endsWith("/health-note") && method === "DELETE") {
        server.consents = server.consents.map((c) => (c.kind === "health_note" ? { ...c, withdrawn_at: "2027-01-05T09:00:00+00:00", withdrawable: false } : c));
        return reply(null, 204);
      }
      if (url.endsWith("/withdraw")) {
        server.consents = server.consents.map((c) => (url.includes(String(c.id)) ? { ...c, withdrawn_at: "2027-01-05T09:00:00+00:00", withdrawable: false } : c));
        return reply(null, 204);
      }
      return reply({}, 404);
    }),
  );
  return server;
}

const agreedFor = (child: typeof KIRAN) => consent({
  id: "cg", kind: "guardian", guest: { id: child.id, name: child.name }, given_as: "guardian", version: 1,
});

const open = () => render(<App />);
const writes = (server: Server) => server.calls.filter((c) => c.method !== "GET");

describe("Health Notes on a link", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", `/h#${TOKEN}`);
  });

  it("opens the form only after the consent step, and says saved without showing the note", async () => {
    const server = serve();
    open();

    await userEvent.click(await screen.findByRole("button", { name: "Add a Health Note for Padma Fakename" }));
    expect(await screen.findByText("Every look is recorded.")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Diabetic" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "I agree" }));

    await userEvent.click(screen.getByRole("checkbox", { name: "Diabetic" }));
    await userEvent.type(screen.getByRole("textbox"), "insulin at noon");
    await userEvent.click(screen.getByRole("button", { name: "Save Health Note" }));

    expect(await screen.findByText("A Health Note is saved for Padma Fakename.")).toBeInTheDocument();
    expect(screen.queryByText("insulin at noon")).not.toBeInTheDocument();
    expect(writes(server)).toEqual([
      {
        method: "PUT", url: "/api/link/guests/g-padma/health-note",
        body: { conditions: ["diabetic"], note: "insulin at noon", consent: { wording_version: 2, language: "en" } },
      },
    ]);
  });

  it("asks for a condition, and for words with Other, before sending anything", async () => {
    const server = serve();
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Add a Health Note for Padma Fakename" }));
    await userEvent.click(await screen.findByRole("button", { name: "I agree" }));

    await userEvent.click(screen.getByRole("button", { name: "Save Health Note" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose at least one condition.");
    await userEvent.click(screen.getByRole("checkbox", { name: "Other" }));
    await userEvent.click(screen.getByRole("button", { name: "Save Health Note" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Please write a few words when you choose Other.");
    expect(writes(server)).toEqual([]);
  });

  it("goes back to the consent step when the wording changed", async () => {
    const server = serve();
    server.refusePut = 409;
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Add a Health Note for Padma Fakename" }));
    await userEvent.click(await screen.findByRole("button", { name: "I agree" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Diabetic" }));
    await userEvent.click(screen.getByRole("button", { name: "Save Health Note" }));

    expect(await screen.findByText("This has just changed. Please read it again.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "I agree" })).toBeInTheDocument();
  });

  it("offers Replace and Withdraw for a saved note, and withdraws after one confirmation", async () => {
    const server = serve(HOME, [consent({}), NOTICE]);
    open();

    expect(await screen.findByText("A Health Note is saved for Padma Fakename.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replace the Health Note for Padma Fakename" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Withdraw the Health Note for Padma Fakename" }));
    expect(writes(server)).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Yes, delete it" }));

    expect(await screen.findByRole("button", { name: "Add a Health Note for Padma Fakename" })).toBeInTheDocument();
    expect(writes(server).map((c) => [c.method, c.url])).toEqual([["DELETE", "/api/link/guests/g-padma/health-note"]]);
  });

  it("asks an adult of the family, picked by name, before a child's note can be added", async () => {
    const server = serve();
    open();

    await userEvent.click(await screen.findByRole("button", { name: "Give consent for Kiran Fakename" }));
    expect(screen.queryByRole("button", { name: "Add a Health Note for Kiran Fakename" })).not.toBeInTheDocument();
    const who = await screen.findByRole("combobox", { name: "Who is agreeing?" });
    expect(within(who).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose a name", "Padma Fakename"]);
    await screen.findByText("Every look is recorded.");
    expect(screen.getByRole("button", { name: "I agree" })).toBeDisabled();
    await userEvent.selectOptions(who, PADMA.id);
    await userEvent.click(screen.getByRole("button", { name: "I agree" }));

    expect(await screen.findByRole("button", { name: "Add a Health Note for Kiran Fakename" })).toBeInTheDocument();
    expect(writes(server)).toEqual([
      {
        method: "POST", url: "/api/link/guests/g-kiran/guardian-consent",
        body: { given_by_guest_id: PADMA.id, version: 2, language: "en" },
      },
    ]);
    expect(server.calls.map((c) => c.url)).toContain("/api/link/consent-wording/guardian?guest=g-kiran&lang=en");
  });

  it("asks again when the consent was given on an older wording", async () => {
    serve(HOME, [{ ...agreedFor(KIRAN), current: false }, NOTICE]);
    open();
    expect(await screen.findByRole("button", { name: "Give consent for Kiran Fakename" })).toBeInTheDocument();
  });

  it("says what taking back a guardian consent deletes, then asks for it again", async () => {
    const server = serve(HOME, [agreedFor(KIRAN), NOTICE]);
    open();
    const region = within(await screen.findByRole("region", { name: "Your consents" }));

    await userEvent.click(await region.findByRole("button", { name: "Take back Consent for a child for Kiran Fakename" }));
    expect(region.getByText(/Kiran Fakename's age, food and access needs and any Health Note are deleted/)).toBeInTheDocument();
    await userEvent.click(region.getByRole("button", { name: "Yes, take it back" }));

    expect(await screen.findByRole("button", { name: "Give consent for Kiran Fakename" })).toBeInTheDocument();
    expect(writes(server).map((c) => c.url)).toEqual(["/api/link/consents/cg/withdraw"]);
  });

  it("on a Guest Link shows its own Guest and the children, agreeing in that Guest's name", async () => {
    window.history.replaceState(null, "", `/g#${TOKEN}`);
    const other = { id: "g-other", name: "Other Fakename", age_group: "adult", ceremonies: [] };
    const server = serve({ ...HOME, kind: "guest", opens_on: PADMA.id, guests: [PADMA, KIRAN, other] });
    open();

    expect(await screen.findByRole("button", { name: "Add a Health Note for Padma Fakename" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Health Note for Other/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Give consent for Kiran Fakename" }));
    expect(await screen.findByText("You are agreeing as Padma Fakename.")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    await screen.findByText("Every look is recorded.");
    await userEvent.click(screen.getByRole("button", { name: "I agree" }));

    expect(await screen.findByRole("button", { name: "Add a Health Note for Kiran Fakename" })).toBeInTheDocument();
    expect(writes(server)[0].body).toMatchObject({ given_by_guest_id: PADMA.id });
  });
});

describe("Your consents", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", `/h#${TOKEN}`);
  });

  const yours = async () => within(await screen.findByRole("region", { name: "Your consents" }));

  it("lists what was agreed, for whom, when and by whom; the notice can't be taken back", async () => {
    serve(HOME, [consent({}), NOTICE]);
    open();
    const region = await yours();

    expect(await region.findByText("Health Note")).toBeInTheDocument();
    expect(region.getByText("For Padma Fakename")).toBeInTheDocument();
    expect(region.getByText("Agreed by Padma Fakename")).toBeInTheDocument();
    expect(region.getAllByText(/4 Jan.*on your Household Link/)).toHaveLength(2);
    expect(region.getByText("Privacy Notice")).toBeInTheDocument();
    expect(region.getByText(/Delete our details/)).toBeInTheDocument();
    expect(region.getAllByRole("button", { name: /Take back/ })).toHaveLength(1);
  });

  it("takes an optional one back after one confirmation and says when", async () => {
    const server = serve(HOME, [consent({}), NOTICE]);
    open();
    const region = await yours();

    await userEvent.click(await region.findByRole("button", { name: "Take back Health Note for Padma Fakename" }));
    expect(writes(server)).toEqual([]);
    await userEvent.click(region.getByRole("button", { name: "Yes, take it back" }));

    expect(await region.findByText(/Taken back on 5 Jan/)).toBeInTheDocument();
    expect(writes(server).map((c) => c.url)).toEqual(["/api/link/consents/c1/withdraw"]);
    expect(screen.getByRole("button", { name: "Add a Health Note for Padma Fakename" })).toBeInTheDocument();
  });
});

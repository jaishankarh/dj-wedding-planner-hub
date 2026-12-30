import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearBundles } from "./i18n";

// The Privacy Notice as the first screen of the link pages (Spec 4.1, #207).

const TOKEN = "Ab".repeat(11);

const HOME = { kind: "household", language: "en", opens_on: null, household: { name: "Fakename family" }, guests: [], ceremonies: [] };
const NOTICE = {
  version: 2,
  language: "en",
  accepted: false,
  update: false,
  change: null,
  summary: ["We keep what you tell us.", "Write to family@seed.invalid."],
  more: [{ title: "Who is responsible", text: ["Jaishankar Hebballi is responsible."] }],
  contact: "family@seed.invalid",
};

type Server = { notice: Record<string, unknown>; accepted: boolean; refuse: number | null; posts: unknown[]; urls: string[] };

function serve(notice: Record<string, unknown> = NOTICE, bundles: Record<string, Record<string, string>> = {}) {
  const server: Server = { notice, accepted: false, refuse: null, posts: [], urls: [] };
  const reply = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/config.json") return reply({ environment: "dev", release: "x", apiBase: "/api" });
      const language = url.match(/^\/api\/translations\/(\w+)$/)?.[1];
      if (language) return reply(bundles[language] ?? {});
      if (url === "/api/help-number") return reply({});
      server.urls.push(url);
      if (url.startsWith("/api/link/home"))
        return server.accepted ? reply(HOME) : reply({ error: "privacy_notice_required", version: 2 }, 409);
      if (url === "/api/link/rsvp") return reply({ answers: [] });
      if (url === "/api/link/consents") return reply({ consents: [] });
      if (url.startsWith("/api/link/privacy-notice/accept")) {
        server.posts.push(JSON.parse(String(init?.body)));
        if (server.refuse === 409) {
          server.notice = { ...server.notice, version: 3, summary: ["New words."], update: true, change: "We added something." };
          server.refuse = null;
          return reply({ error: "wording_changed", version: 3 }, 409);
        }
        if (server.refuse) return reply({}, server.refuse);
        server.accepted = true;
        return reply(null, 204);
      }
      return reply(server.notice);
    }),
  );
  return server;
}

const open = () => render(<App />);

describe("the Privacy Notice on a link", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", `/h#${TOKEN}`);
  });

  it("comes first, and shows the invitation after I agree", async () => {
    const server = serve();
    open();

    expect(await screen.findByRole("heading", { name: "Privacy Notice" })).toBeInTheDocument();
    expect(screen.getByText("We keep what you tell us.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Fakename family" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "I agree" }));

    expect(await screen.findByRole("heading", { name: "Fakename family" })).toBeInTheDocument();
    expect(server.posts).toEqual([{ version: 2, language: "en" }]);
  });

  it("has a Read more page with the full detail and a way back", async () => {
    serve();
    open();

    await userEvent.click(await screen.findByRole("button", { name: "Read more" }));

    expect(screen.getByRole("heading", { name: "Who is responsible" })).toBeInTheDocument();
    expect(screen.getByText("Jaishankar Hebballi is responsible.")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Back" })[0]);
    expect(screen.getByRole("button", { name: "I agree" })).toBeInTheDocument();
  });

  it("saves nothing on I don't agree and says how to reach the families", async () => {
    const server = serve();
    open();

    await userEvent.click(await screen.findByRole("button", { name: "I don't agree" }));

    expect(screen.getByRole("heading", { name: "Nothing has been saved" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "family@seed.invalid" })).toHaveAttribute("href", "mailto:family@seed.invalid");
    expect(server.posts).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Read the notice again" }));
    expect(screen.getByRole("button", { name: "I agree" })).toBeInTheDocument();
  });

  it("says it was updated, with what changed", async () => {
    serve({ ...NOTICE, update: true, change: "We have added a line about bills." });
    open();

    expect(await screen.findByRole("heading", { name: "We've updated our Privacy Notice" })).toBeInTheDocument();
    expect(screen.getByText("We have added a line about bills.")).toBeInTheDocument();
  });

  it("shows the new words when they changed while it was being read", async () => {
    const server = serve();
    open();
    await screen.findByRole("button", { name: "I agree" });
    server.refuse = 409;

    await userEvent.click(screen.getByRole("button", { name: "I agree" }));

    expect(await screen.findByText("New words.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("The notice has just changed");
    await userEvent.click(screen.getByRole("button", { name: "I agree" }));
    await waitFor(() => expect(server.posts.at(-1)).toEqual({ version: 3, language: "en" })); // hashed before it is sent
  });

  it("keeps the notice and says so when saving fails", async () => {
    const server = serve();
    open();
    await screen.findByRole("button", { name: "I agree" });
    server.refuse = 500;

    await userEvent.click(screen.getByRole("button", { name: "I agree" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That didn't work");
    expect(screen.getByRole("button", { name: "I agree" })).toBeEnabled();
  });

  it("opens in the Household's language, and switches, recording the language shown", async () => {
    const server = serve({ ...NOTICE, language: "ta" }, { ta: { "privacy_notice.agree": "[த] I agree" }, kn: { "privacy_notice.agree": "[ಕ] I agree" } });
    open();
    expect(await screen.findByRole("button", { name: "[த] I agree" })).toBeInTheDocument();

    server.notice = { ...NOTICE, language: "kn" };
    await userEvent.click(screen.getByRole("button", { name: "ಕನ್ನಡ" }));

    expect(await screen.findByRole("button", { name: "[ಕ] I agree" })).toBeInTheDocument();
    expect(server.urls.at(-1)).toBe("/api/link/privacy-notice?lang=kn");
    await userEvent.click(screen.getByRole("button", { name: "[ಕ] I agree" }));
    await waitFor(() => expect(server.posts).toEqual([{ version: 2, language: "kn" }])); // hashed before it is sent
  });
});

describe("answering when the notice has changed meanwhile", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", `/h#${TOKEN}`);
  });

  it("shows the notice again instead of saving", async () => {
    const server = serve();
    server.accepted = true;
    const home = {
      ...HOME,
      guests: [{ id: "g1", name: "Asha Fakename", age_group: "adult", ceremonies: ["c1"] }],
      ceremonies: [{ id: "c1", name: "Muhurtham", kind: "marriage", city: "B", date: "d", date_tba: false, start_time: null, venue: "v", venue_tba: false, assets: [], external_links: {} }],
    };
    const original = window.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).startsWith("/api/link/home") && server.accepted) return new Response(JSON.stringify(home));
      if (String(input) === "/api/link/rsvp/attendance") {
        server.accepted = false;
        return new Response(JSON.stringify({ error: "privacy_notice_required", version: 3 }), { status: 409 });
      }
      return original(input, init);
    }));
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Attending" }));

    await userEvent.click(screen.getByRole("button", { name: "Save answers" }));

    expect(await screen.findByRole("button", { name: "I agree" })).toBeInTheDocument();
  });
});

describe("travel and stay answers when the notice has changed meanwhile", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", `/h#${TOKEN}`);
  });

  it("shows the notice again instead of failing", async () => {
    const server = serve();
    server.accepted = true;
    const home = {
      ...HOME,
      guests: [{ id: "g1", name: "Asha Fakename", age_group: "adult", ceremonies: ["c1"] }],
      ceremonies: [{ id: "c1", name: "Muhurtham", kind: "marriage", city: "B", date: "d", date_tba: false, start_time: null, venue: "v", venue_tba: false, assets: [], external_links: {} }],
    };
    const stays = [{ guest_id: "g1", open: true, first_date: "2027-02-14", last_date: "2027-02-14", window: null, need: null, request: null }];
    const original = window.fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).startsWith("/api/link/home") && server.accepted) return new Response(JSON.stringify(home));
      if (String(input) === "/api/link/rsvp" && server.accepted) return new Response(JSON.stringify({ answers: [], stays }));
      if (String(input).startsWith("/api/link/rsvp")) {
        server.accepted = false;
        return new Response(JSON.stringify({ error: "privacy_notice_required", version: 3 }), { status: 409 });
      }
      return original(input, init);
    }));
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Please arrange it for us" }));

    await userEvent.click(screen.getByRole("button", { name: "Save travel and stay" }));

    expect(await screen.findByRole("button", { name: "I agree" })).toBeInTheDocument();
  });
});

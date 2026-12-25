import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearBundles } from "./i18n";

// "Delete our details" on the Household Link (Spec 4.1, #212).

const TOKEN = "Ab".repeat(11);
const ASKED = "2027-01-12T04:30:00+00:00";

function serve(kind: "household" | "guest", asked: string | null = null) {
  const server = { asked, sent: [] as string[], refuse: null as number | null };
  const reply = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/config.json") return reply({ environment: "dev", release: "x", apiBase: "/api" });
      if (url.startsWith("/api/translations/") || url === "/api/help-number") return reply({});
      if (url.startsWith("/api/link/home"))
        return reply({ kind, language: "en", opens_on: null, household: { name: "Fakename family" }, guests: [], ceremonies: [] });
      if (url === "/api/link/rsvp") return reply({ answers: [] });
      if (url === "/api/link/consents") return reply({ consents: [] });
      if (url === "/api/link") return reply(server.asked ? { kind, deletion_requested_at: server.asked } : { kind });
      if (url === "/api/link/deletion-request") {
        const method = init?.method ?? "GET";
        server.sent.push(method);
        if (server.refuse) return reply({}, server.refuse);
        server.asked = method === "POST" ? ASKED : null;
        return method === "POST" ? reply({ deletion_requested_at: ASKED }, 201) : reply(null, 204);
      }
      return reply({}, 404);
    }),
  );
  return server;
}

const open = () => render(<App />);
const button = (name: string) => screen.findByRole("button", { name });

describe("Delete our details", () => {
  beforeEach(() => {
    clearBundles();
    window.history.pushState(null, "", `/h#${TOKEN}`);
  });

  it("says what will happen, and nothing is sent until the Household confirms", async () => {
    const server = serve("household");
    open();

    await userEvent.click(await button("Delete our details"));

    for (const line of [
      "The families are told.",
      "Your Household's details are deleted.",
      "Your links stop working.",
      "You get no more messages from the app.",
      "Travel or stay already arranged for you may be cancelled.",
    ])
      expect(screen.getByText(line)).toBeInTheDocument();
    await userEvent.click(await button("Keep our details"));
    expect(screen.queryByText("Your links stop working.")).not.toBeInTheDocument();
    expect(server.sent).toEqual([]);
  });

  it("asks, shows when it was asked, and cancels", async () => {
    const server = serve("household");
    open();

    await userEvent.click(await button("Delete our details"));
    await userEvent.click(await button("Ask to delete our details"));

    expect(await screen.findByRole("heading", { name: "Deletion requested on 12 Jan 2027" })).toBeInTheDocument();
    await userEvent.click(await button("Cancel request"));

    expect(await button("Delete our details")).toBeInTheDocument();
    expect(server.sent).toEqual(["POST", "DELETE"]);
  });

  it("shows a request that is already waiting", async () => {
    serve("household", ASKED);
    open();

    expect(await screen.findByRole("heading", { name: "Deletion requested on 12 Jan 2027" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete our details" })).not.toBeInTheDocument();
  });

  it("says so when it didn't work", async () => {
    const server = serve("household");
    server.refuse = 500;
    open();

    await userEvent.click(await button("Delete our details"));
    await userEvent.click(await button("Ask to delete our details"));

    expect(await screen.findByRole("alert")).toHaveTextContent("That didn't work");
    expect(screen.queryByRole("heading", { name: /Deletion requested/ })).not.toBeInTheDocument();
  });

  it("is not on a Guest Link", async () => {
    serve("guest");
    window.history.pushState(null, "", `/g#${TOKEN}`);
    open();

    expect(await screen.findByRole("heading", { name: "Fakename family" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete our details" })).not.toBeInTheDocument();
  });
});

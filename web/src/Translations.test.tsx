import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Route = { status?: number; body?: unknown };
type Call = { path: string; method: string; body?: string };

/** The first call of this method. A write hashes its body before fetch, so it can land just after the click. */
const written = (calls: Call[], method: string) =>
  waitFor(() => {
    const call = calls.find((c) => c.method === method);
    if (!call) throw new Error(`no ${method} yet`);
    return call;
  });

function serve(routes: Record<string, Route | ((init?: RequestInit) => Route)>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      calls.push({ path, method: (init?.method ?? "GET").toUpperCase(), body: init?.body as string | undefined });
      const found = routes[path] ?? routes[path.split("?")[0]];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };

function lang(text: string | null, state: string, extra: Record<string, unknown> = {}) {
  return { text, state, machine_text: text, corrected_by: null, corrected_at: null, hash: "h", ...extra };
}

const GREETING = {
  key: "guest.preview.greeting",
  english: "Namaste, {guest_name}!",
  note: "Greeting at the top of a Household Link",
  legal: false,
  origin: "catalogue",
  placeholders: ["guest_name"],
  languages: {
    kn: lang("[ಕ] Namaste, {guest_name}!", "machine"),
    ta: lang("வணக்கம், {guest_name}!", "corrected", { corrected_by: "Arvind Seedwell", corrected_at: "2027-01-04T09:00:00Z" }),
    hi: lang(null, "pending"),
  },
};
const LEGAL = { ...GREETING, key: "legal.privacy.summary", english: "We keep your answers safe.", note: "Privacy Notice", legal: true, placeholders: [] };
const LIST = { strings: [GREETING], total: 1, page: 1, per_page: 50, can_edit_legal: false };

describe("Translations screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/translations"));

  it("lists each string with its note, English and the three languages with their states", async () => {
    serve({ ...config, "/api/staff/translations": { body: LIST }, "/api/staff/translation-rules": { status: 403 } });
    render(<App />);

    const card = await screen.findByRole("button", { name: /Namaste, \{guest_name\}!/ });
    expect(within(card).getByText("Greeting at the top of a Household Link")).toBeInTheDocument();
    expect(within(card).getByText("[ಕ] Namaste, {guest_name}!")).toBeInTheDocument();
    expect(within(card).getByText("Corrected")).toBeInTheDocument();
    expect(within(card).getByText("Waiting to translate")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /hold Edit Translations by default/i })).not.toBeInTheDocument();
  });

  it("filters by language and state and searches", async () => {
    const calls = serve({ ...config, "/api/staff/translations": { body: LIST }, "/api/staff/translation-rules": { status: 403 } });
    render(<App />);
    await screen.findByRole("button", { name: /Namaste/ });

    await userEvent.selectOptions(screen.getByLabelText("Language"), "ta");
    await userEvent.selectOptions(screen.getByLabelText("State"), "corrected");
    await userEvent.type(screen.getByLabelText("Search"), "vanakkam");

    const last = calls.filter((c) => c.path.startsWith("/api/staff/translations?")).pop()!;
    const query = new URLSearchParams(last.path.split("?")[1]);
    expect([query.get("language"), query.get("state"), query.get("q")]).toEqual(["ta", "corrected", "vanakkam"]);
  });

  it("opens a string in four languages and saves a correction", async () => {
    const calls = serve({
      ...config,
      "/api/staff/translations": { body: LIST },
      "/api/staff/translation-rules": { status: 403 },
      "/api/staff/translations/guest.preview.greeting/history": { body: { key: GREETING.key, changes: [] } },
      "/api/staff/translations/guest.preview.greeting/kn": {
        body: { ...GREETING, languages: { ...GREETING.languages, kn: lang("ನಮಸ್ಕಾರ, {guest_name}!", "corrected", { corrected_by: "Meera Seedwell" }) } },
      },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Namaste/ }));

    expect(screen.getByText("Keep these exactly as they are:")).toBeInTheDocument();
    expect(screen.getByText("{guest_name}")).toBeInTheDocument();
    const kannada = screen.getByLabelText("Kannada (ಕನ್ನಡ)");
    await userEvent.clear(kannada);
    await userEvent.type(kannada, "ನಮಸ್ಕಾರ, {{guest_name}!");
    await userEvent.click(screen.getByRole("button", { name: "Save Kannada" }));

    const put = await written(calls, "PUT");
    expect(put.path).toBe("/api/staff/translations/guest.preview.greeting/kn");
    expect(JSON.parse(put.body!)).toEqual({ text: "ನಮಸ್ಕಾರ, {guest_name}!" });
    expect(await screen.findByText(/Saved\. Guests now see this wording/)).toBeInTheDocument();
  });

  it("explains a placeholder error and lists the placeholders", async () => {
    serve({
      ...config,
      "/api/staff/translations": { body: LIST },
      "/api/staff/translation-rules": { status: 403 },
      "/api/staff/translations/guest.preview.greeting/history": { body: { key: GREETING.key, changes: [] } },
      "/api/staff/translations/guest.preview.greeting/kn": { status: 422, body: { error: "placeholders_mismatch", expected: ["guest_name"] } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Namaste/ }));
    await userEvent.clear(screen.getByLabelText("Kannada (ಕನ್ನಡ)"));
    await userEvent.type(screen.getByLabelText("Kannada (ಕನ್ನಡ)"), "ನಮಸ್ಕಾರ!");
    await userEvent.click(screen.getByRole("button", { name: "Save Kannada" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Not saved: keep every placeholder exactly as in the English: {guest_name}.",
    );
  });

  it("puts a correction back to the machine translation, retries a waiting one, and shows the history", async () => {
    const calls = serve({
      ...config,
      "/api/staff/translations": { body: LIST },
      "/api/staff/translation-rules": { status: 403 },
      "/api/staff/translations/guest.preview.greeting/history": {
        body: { key: GREETING.key, changes: [{ language: "ta", action: "corrected", old: "[த] Namaste", new: "வணக்கம், {guest_name}!", by: "Arvind Seedwell", at: "2027-01-04T09:00:00Z" }] },
      },
      "/api/staff/translations/guest.preview.greeting/ta/revert": { body: GREETING },
      "/api/staff/translations/guest.preview.greeting/hi/retry": { body: GREETING },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /Namaste/ }));

    expect(await screen.findByText(/Arvind Seedwell corrected Tamil/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Put back the machine translation (Tamil)" }));
    await userEvent.click(screen.getByRole("button", { name: "Translate again (Hindi)" }));

    await waitFor(() => expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual([
      "/api/staff/translations/guest.preview.greeting/ta/revert",
      "/api/staff/translations/guest.preview.greeting/hi/retry",
    ]));
  });

  it("shows legal wording read-only to someone without Edit Legal Translations", async () => {
    serve({
      ...config,
      "/api/staff/translations": { body: { ...LIST, strings: [LEGAL] } },
      "/api/staff/translation-rules": { status: 403 },
      "/api/staff/translations/legal.privacy.summary/history": { body: { key: LEGAL.key, changes: [] } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: /We keep your answers safe/ }));

    expect(screen.getByText(/only people with Edit Legal Translations can change it/)).toBeInTheDocument();
    expect(screen.getByLabelText("Kannada (ಕನ್ನಡ)")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save Kannada" })).not.toBeInTheDocument();
  });

  it("lets the Super Admin choose which Roles hold Edit Translations by default", async () => {
    const calls = serve({
      ...config,
      "/api/staff/translations": { body: LIST },
      "/api/staff/translation-rules": (init) =>
        init?.method === "PUT" ? { body: JSON.parse(String(init.body)) } : { body: { default_roles: ["admin", "coordinator", "inviter"] } },
    });
    render(<App />);

    const rules = await screen.findByRole("group", { name: /hold Edit Translations by default/i });
    await userEvent.click(within(rules).getByLabelText("Coordinator"));
    await userEvent.click(within(rules).getByRole("button", { name: "Save" }));

    const put = await written(calls, "PUT");
    expect(JSON.parse(put.body!)).toEqual({ default_roles: ["admin", "inviter"] });
  });

  it("shows the no-permission message on a 403", async () => {
    serve({ ...config, "/api/staff/translations": { status: 403 }, "/api/staff/translation-rules": { status: 403 } });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this/)).toBeInTheDocument();
  });

  it("shows Ceremony names under the Show filter, tagged with their Ceremony (#170)", async () => {
    const HALDI = {
      ...GREETING, key: "ceremony.c1.name", english: "Haldi", note: "Name of a Ceremony", origin: "ceremony", owner_id: "c1", placeholders: [],
      languages: { kn: lang("[ಕ] Haldi", "machine"), ta: lang(null, "pending"), hi: lang("[ह] Haldi", "machine") },
    };
    const calls = serve({
      ...config,
      "/api/staff/translations": { body: { ...LIST, strings: [HALDI] } },
      "/api/staff/translation-rules": { status: 403 },
    });
    window.history.replaceState(null, "", "/translations?origin=ceremony");
    render(<App />);

    const card = await screen.findByRole("button", { name: /Haldi/ });
    expect(within(card).getByText("Ceremony name")).toBeInTheDocument();
    expect(screen.getByLabelText("Show")).toHaveValue("ceremony");
    expect(calls.some((c) => c.path.includes("origin=ceremony"))).toBe(true);

    await userEvent.selectOptions(screen.getByLabelText("Show"), "catalogue");
    expect(calls.at(-1)?.path).toContain("origin=catalogue");
  });
});

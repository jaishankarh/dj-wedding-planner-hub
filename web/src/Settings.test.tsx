import { render, screen, waitFor } from "@testing-library/react";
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
const SETTINGS = {
  size_cap: 8,
  bands: { child_from: 5, teen_from: 13, adult_from: 18 },
  default_quotas: { super_admin: 20, admin: 20, inviter: 20 },
  worst_case: { quotas: 120, size_cap: 8, guests: 960 },
};
const history = { changes: [{ setting: "size_cap", setting_label: "Household Size Cap", person: null, old: 6, new: 8, by: "Meera Seedwell", at: "2027-01-04T09:00:00Z" }] };
const quotas = { people: [] };

describe("the Settings screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/settings"));

  it("shows the Size Cap and the history, and saves a new Size Cap", async () => {
    const calls = serve({
      ...config,
      "/api/settings": (init) => ({ body: init?.method === "PUT" ? { ...SETTINGS, size_cap: 10 } : SETTINGS }),
      "/api/settings/history": { body: history },
      "/api/settings/quotas": { body: quotas },
    });
    render(<App />);

    const cap = await screen.findByLabelText("Household Size Cap");
    expect(cap).toHaveValue(8);
    expect(screen.getByTestId("settings-change")).toHaveTextContent("Household Size Cap: 6 → 8");

    await userEvent.clear(cap);
    await userEvent.type(cap, "10");
    await userEvent.click(screen.getByRole("button", { name: "Save Size Cap" }));

    const put = await sent(calls, (c) => c.path === "/api/settings" && c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ size_cap: 10 });
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
  });

  it("warns that lowering the Size Cap removes nobody", async () => {
    serve({ ...config, "/api/settings": { body: SETTINGS }, "/api/settings/history": { body: { changes: [] } }, "/api/settings/quotas": { body: quotas } });
    render(<App />);

    const cap = await screen.findByLabelText("Household Size Cap");
    await userEvent.clear(cap);
    await userEvent.type(cap, "6");

    expect(screen.getByText(/doesn't remove anyone/)).toBeInTheDocument();
  });

  it("shows the refusal in plain words", async () => {
    serve({
      ...config,
      "/api/settings": (init) => (init?.method === "PUT" ? { status: 422, body: { error: "size_cap_out_of_range" } } : { body: SETTINGS }),
      "/api/settings/history": { body: { changes: [] } },
      "/api/settings/quotas": { body: quotas },
    });
    render(<App />);

    const cap = await screen.findByLabelText("Household Size Cap");
    await userEvent.clear(cap);
    await userEvent.type(cap, "60");
    await userEvent.click(screen.getByRole("button", { name: "Save Size Cap" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The Size Cap must be between 1 and 50.");
  });

  it("shows the shared no-permission message to anyone else", async () => {
    const forbidden = { status: 403, body: { error: "forbidden", message: "You don't have permission to do this." } };
    serve({ ...config, "/api/settings": forbidden, "/api/settings/history": forbidden, "/api/settings/quotas": forbidden });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this\. If you think you should/)).toBeInTheDocument();
  });
});

describe("the Age Group bands on Settings", () => {
  beforeEach(() => window.history.replaceState(null, "", "/settings"));

  it("previews which ages fall where as the edges are edited, and saves all three", async () => {
    const calls = serve({
      ...config,
      "/api/settings": (init) => ({ body: init?.method === "PUT" ? { ...SETTINGS, bands: { child_from: 5, teen_from: 12, adult_from: 18 } } : SETTINGS }),
      "/api/settings/history": { body: { changes: [] } },
      "/api/settings/quotas": { body: quotas },
    });
    render(<App />);

    const teen = await screen.findByLabelText("Teen from");
    expect(screen.getByTestId("band-child")).toHaveTextContent("Child: 5 to 12");
    await userEvent.clear(teen);
    await userEvent.type(teen, "12");
    expect(screen.getByTestId("band-infant")).toHaveTextContent("Infant: under 5");
    expect(screen.getByTestId("band-child")).toHaveTextContent("Child: 5 to 11");
    expect(screen.getByTestId("band-teen")).toHaveTextContent("Teen: 12 to 17");
    expect(screen.getByTestId("band-adult")).toHaveTextContent("Adult: 18 and over");
    await userEvent.click(screen.getByRole("button", { name: "Save Age Groups" }));

    const put = await sent(calls, (c) => c.path === "/api/settings" && c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ child_from: 5, teen_from: 12, adult_from: 18 });
  });

  it("says which band rule was broken", async () => {
    serve({
      ...config,
      "/api/settings": (init) => (init?.method === "PUT" ? { status: 422, body: { error: "bands_out_of_order" } } : { body: SETTINGS }),
      "/api/settings/history": { body: { changes: [] } },
      "/api/settings/quotas": { body: quotas },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Save Age Groups" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Each band must start after the one before: Child, then Teen, then Adult.");
  });
});

const proposers = {
  people: [
    { id: "p1", name: "Nikhil Fakename", role: "inviter", quota: 40, source: "own", role_default: 20 },
    { id: "p2", name: "Arvind Seedwell", role: "admin", quota: 20, source: "role_default", role_default: 20 },
  ],
};

describe("Invitation Quotas on Settings", () => {
  beforeEach(() => window.history.replaceState(null, "", "/settings"));

  function quotaScreen() {
    return serve({
      ...config,
      "/api/settings": { body: SETTINGS },
      "/api/settings/history": { body: { changes: [] } },
      "/api/settings/quotas": { body: proposers },
      "/api/settings/quotas?role=inviter": { body: { people: [proposers.people[0]] } },
      "/api/settings/quotas?q=arv": { body: { people: [proposers.people[1]] } },
      "/api/settings/quotas/p1": { body: { quota: 20, source: "role_default" } },
      "/api/settings/quotas/p2": { body: { quota: 5, source: "own" } },
    });
  }

  it("shows the worst case and each proposer with their Quota and where it comes from", async () => {
    quotaScreen();
    render(<App />);

    expect(await screen.findByTestId("worst-case")).toHaveTextContent("960 Guests");
    expect(screen.getByTestId("worst-case")).toHaveTextContent("120 Households × Size Cap 8");
    const rows = await screen.findAllByTestId("proposer");
    expect(rows[0]).toHaveTextContent("Nikhil Fakename");
    expect(rows[0]).toHaveTextContent("40 · their own");
    expect(rows[1]).toHaveTextContent("20 · Admin default");
  });

  it("saves the Default Quotas", async () => {
    const calls = quotaScreen();
    render(<App />);

    const inviter = await screen.findByLabelText("Default Quota, Inviter");
    await userEvent.clear(inviter);
    await userEvent.type(inviter, "15");
    await userEvent.click(screen.getByRole("button", { name: "Save Default Quotas" }));

    const put = await sent(calls, (c) => c.path === "/api/settings" && c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ default_quotas: { super_admin: 20, admin: 20, inviter: 15 } });
  });

  it("filters by Role and searches by name", async () => {
    const calls = quotaScreen();
    render(<App />);

    await userEvent.selectOptions(await screen.findByLabelText("Role"), "inviter");
    await sent(calls, (c) => c.path === "/api/settings/quotas?role=inviter");
    await userEvent.selectOptions(screen.getByLabelText("Role"), "");
    await userEvent.type(screen.getByLabelText("Search by name"), "arv");
    expect(await screen.findByText("Arvind Seedwell")).toBeInTheDocument();
    await sent(calls, (c) => c.path === "/api/settings/quotas?q=arv");
  });

  it("gives a person their own Quota, warning that lowering removes nobody, and clears one", async () => {
    const calls = quotaScreen();
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Set Quota for Arvind Seedwell" }));
    const own = screen.getByLabelText("Own Quota for Arvind Seedwell");
    await userEvent.clear(own);
    await userEvent.type(own, "5");
    expect(screen.getByText(/doesn't remove any Household/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save Quota" }));
    const put = await sent(calls, (c) => c.path === "/api/settings/quotas/p2" && c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ quota: 5 });

    await userEvent.click(await screen.findByRole("button", { name: "Use the Role default for Nikhil Fakename" }));
    await sent(calls, (c) => c.path === "/api/settings/quotas/p1" && c.init?.method === "DELETE");
  });
});

describe("the Planning rules on My access", () => {
  beforeEach(() => window.history.replaceState(null, "", "/my-access"));

  it("shows the Size Cap to any staff person, read-only", async () => {
    serve({
      ...config,
      "/api/my-access": { body: { role: "coordinator", role_label: "Coordinator", permissions: [], held: [] } },
      "/api/planning-rules": { body: { size_cap: 8, bands: SETTINGS.bands } },
      "/api/my-quota": { body: { quota: null, source: null } },
    });
    render(<App />);

    expect(await screen.findByTestId("rule-size-cap")).toHaveTextContent("8 Guests");
    expect(screen.getByTestId("rule-bands")).toHaveTextContent("Infant under 5 · Child 5–12 · Teen 13–17 · Adult 18+");
    expect(screen.queryByRole("button", { name: /Save/ })).not.toBeInTheDocument();
    expect(screen.queryByTestId("my-quota")).not.toBeInTheDocument();
  });

  it("shows an Inviter their own Quota and where it comes from", async () => {
    serve({
      ...config,
      "/api/my-access": { body: { role: "inviter", role_label: "Inviter", permissions: [], held: [] } },
      "/api/planning-rules": { body: { size_cap: 8, bands: SETTINGS.bands } },
      "/api/my-quota": { body: { quota: 40, source: "own" } },
    });
    render(<App />);

    expect(await screen.findByTestId("my-quota")).toHaveTextContent("40 Households");
    expect(screen.getByTestId("my-quota")).toHaveTextContent("set for you by the Super Admin");
  });
});

describe("Privacy Notice details on Settings", () => {
  beforeEach(() => window.history.replaceState(null, "", "/settings"));

  const WARNING = "Privacy Notice not ready: name the families";
  function withNames(start: string | null) {
    let names = start;
    return serve({
      ...config,
      "/api/settings": (init) => {
        if (init?.method === "PUT") names = JSON.parse(String(init.body)).families_names || null;
        return { body: { ...SETTINGS, families_names: names } };
      },
      "/api/settings/history": { body: { changes: [] } },
      "/api/settings/quotas": { body: quotas },
    });
  }

  it("warns while the families aren't named, and stops once they are saved", async () => {
    const calls = withNames(null);
    render(<App />);

    expect(await screen.findByText(WARNING)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Families' names"), "the Testwani families");
    await userEvent.click(screen.getByRole("button", { name: "Save families' names" }));

    const put = await sent(calls, (c) => c.path === "/api/settings" && c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ families_names: "the Testwani families" });
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
    expect(screen.queryByText(WARNING)).not.toBeInTheDocument();
  });

  it("shows the saved names with no warning, and warns again once cleared", async () => {
    withNames("the Testwani families");
    render(<App />);

    const field = await screen.findByLabelText("Families' names");
    await waitFor(() => expect(field).toHaveValue("the Testwani families"));
    expect(screen.queryByText(WARNING)).not.toBeInTheDocument();

    await userEvent.clear(field);
    await userEvent.click(screen.getByRole("button", { name: "Save families' names" }));

    expect(await screen.findByText(WARNING)).toBeInTheDocument();
  });
});

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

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

    const put = calls.find((c) => c.path === "/api/settings" && c.init?.method === "PUT");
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

describe("the Planning rules on My access", () => {
  beforeEach(() => window.history.replaceState(null, "", "/my-access"));

  it("shows the Size Cap to any staff person, read-only", async () => {
    serve({
      ...config,
      "/api/my-access": { body: { role: "coordinator", role_label: "Coordinator", permissions: [], held: [] } },
      "/api/planning-rules": { body: { size_cap: 8, bands: SETTINGS.bands } },
    });
    render(<App />);

    expect(await screen.findByTestId("rule-size-cap")).toHaveTextContent("8 Guests");
    expect(screen.queryByRole("button", { name: /Save/ })).not.toBeInTheDocument();
  });
});

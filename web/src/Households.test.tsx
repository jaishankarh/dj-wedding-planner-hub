import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply | ((init?: RequestInit) => Reply)>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, init });
      const key = Object.keys(routes).find((k) => url === k || url.startsWith(`${k}?`));
      const found = key ? routes[key] : undefined;
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const row = { id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: "whatsapp", home_city: "Mysuru", guest_count: 3, sides: { bride: 2, groom: 1 }, warnings: [] };

describe("Households", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households"));

  it("lists each Household with its Guest count, Side mix, Channel and Language", async () => {
    serve({ "/api/households": { body: { households: [row], total: 1 } } });
    render(<App />);

    const item = await screen.findByTestId("household");
    expect(item).toHaveTextContent("Rao family, Mysuru");
    expect(item).toHaveTextContent("3 Guests · Bride's 2 · Groom's 1");
    expect(item).toHaveTextContent("Mysuru · WhatsApp · Kannada");
    expect(screen.getByText("1 Household")).toBeInTheDocument();
  });

  it("says why an add was refused, field by field, in plain words", async () => {
    serve({
      "/api/households": (init) =>
        init?.method === "POST"
          ? { status: 422, body: { error: "invalid_request", fields: { name: "required", "guests.1.name": "required" } } }
          : { body: { households: [], total: 0 } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Add a Household" }));
    await userEvent.type(screen.getByLabelText("Household name"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Save Household" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Household name is needed. Guest 2's name is needed.");
  });

  it("shows the no-permission message when the API refuses", async () => {
    serve({ "/api/households": { status: 403, body: { error: "forbidden" } } });
    render(<App />);
    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });

  it("offers Households on Home only to people holding Manage Households", async () => {
    window.history.replaceState(null, "", "/");
    serve({ "/api/auth/me": { body: { id: "u", name: "A", email: "a@x", role: "admin" } }, "/api/my-access": { body: { permissions: ["manage_households"] } } });
    const { unmount } = render(<App />);
    expect(await screen.findByRole("link", { name: "Households" })).toHaveAttribute("href", "/households");
    unmount();

    serve({ "/api/auth/me": { body: { id: "u", name: "C", email: "c@x", role: "coordinator" } }, "/api/my-access": { body: { permissions: ["view_day"] } } });
    render(<App />);
    expect(await screen.findByText("C")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Households" })).not.toBeInTheDocument();
  });
});

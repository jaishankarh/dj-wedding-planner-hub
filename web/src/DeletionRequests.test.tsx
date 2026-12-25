import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const r = routes[`${init?.method ?? "GET"} ${String(input)}`] ?? routes[String(input)];
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const row = (extra: object) => ({
  id: "r1", household: { id: "h1", name: "Fakename family" }, via: "household_link", requested_at: "2027-01-04T09:00:00+00:00",
  status: "requested", age_days: 3, decided_at: null, decided_by: null, note: null, ...extra,
});
const closed = row({
  id: "r2", household: { id: "h2", name: "Pretendia family" }, via: "phone", status: "closed", decided_at: "2027-01-05T09:00:00+00:00",
  decided_by: "Meera Seedwell", note: "Only one Guest", age_days: 1,
});

describe("the Deletion Requests screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/deletion-requests"));

  it("lists each request with its Household, when, how, status and age", async () => {
    serve({ ...config, "/api/deletion-requests": { body: { requests: [row({}), closed] } } });
    render(<App />);

    const [open, done] = await screen.findAllByTestId("deletion-request");
    expect(open).toHaveTextContent("Fakename family");
    expect(open).toHaveTextContent("Waiting");
    expect(open).toHaveTextContent("Household Link");
    expect(open).toHaveTextContent("4 Jan 2027");
    expect(open).toHaveTextContent("3 days");
    expect(done).toHaveTextContent("Closed without erasing by Meera Seedwell");
    expect(done).toHaveTextContent("By phone");
    expect(done).toHaveTextContent("Only one Guest");
    expect(within(done).queryByRole("button")).not.toBeInTheDocument();
  });

  it("closes one with a note", async () => {
    const calls = serve({ ...config, "/api/deletion-requests": { body: { requests: [row({})] } }, "/api/deletion-requests/r1/close": { body: {} } });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Close Fakename family without erasing" }));
    const confirm = screen.getByRole("button", { name: "Close request" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Note (staff only)"), "Withdrawn by phone");
    await userEvent.click(confirm);

    const post = await sent(calls, (c) => c.path === "/api/deletion-requests/r1/close");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ note: "Withdrawn by phone" });
    expect(await screen.findByRole("status")).toHaveTextContent("Closed the request. Nothing was erased.");
  });

  it("logs one that came by phone", async () => {
    const calls = serve({
      ...config,
      "GET /api/deletion-requests": { body: { requests: [] } },
      "/api/deletion-requests/households?q=fake": { body: { households: [{ id: "h1", name: "Fakename family", home_city: "Pune" }] } },
      "POST /api/deletion-requests": { status: 201, body: row({ via: "phone" }) },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Find the Household"), "fake");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    await userEvent.click(await screen.findByRole("radio", { name: /Fakename family/ }));
    await userEvent.selectOptions(screen.getByLabelText("How it reached you"), "phone");
    await userEvent.click(screen.getByRole("button", { name: "Log request" }));

    const post = await sent(calls, (c) => c.path === "/api/deletion-requests" && c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ household_id: "h1", via: "phone" });
  });

  it("says when the person may not see it", async () => {
    serve({ ...config, "/api/deletion-requests": { status: 403 } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have permission");
  });
});

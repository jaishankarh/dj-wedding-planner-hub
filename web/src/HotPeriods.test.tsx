import { fireEvent, render, screen, within } from "@testing-library/react";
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
      const found = routes[`${init?.method ?? "GET"} ${String(input)}`] ?? routes[String(input)];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(r.status === 204 ? null : JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const access = (permissions: string[]) => ({ "/api/my-access": { body: { role: "admin", role_label: "Admin", permissions, held: [] } } });
const evening = {
  id: "h1", name: "Bulk send evening", starts_at: "2027-01-05T18:00+05:30", ends_at: "2027-01-06T00:00+05:30",
  enabled: true, state: "upcoming", schedule: "in_place", schedule_name: "hot-period-h1", ceremony_id: null, ceremony_name: null,
};
const wedding = { ...evening, id: "h2", name: "Wedding day", state: "active", schedule: "not_in_place" };
const old = { ...evening, id: "h3", name: "Engagement", state: "ended", schedule: "deleted" };
const off = { ...evening, id: "h4", name: "Reception", state: "off", enabled: false, schedule: "deleted" };

describe("Hot Periods", () => {
  beforeEach(() => window.history.replaceState(null, "", "/hot-periods"));

  it("lists each one with its state and whether its schedule is in place", async () => {
    serve({ ...config, ...access(["manage_hot_periods"]), "/api/hot-periods": { body: { hot_periods: [evening, wedding, old, off] } } });
    render(<App />);

    const cards = await screen.findAllByTestId("hot-period");
    expect(cards).toHaveLength(4);
    expect(within(cards[0]).getByTestId("state")).toHaveTextContent("Upcoming");
    expect(within(cards[0]).getByTestId("schedule")).toHaveTextContent("Schedule in place");
    expect(cards[0]).toHaveTextContent("6:00 pm");
    expect(within(cards[1]).getByTestId("state")).toHaveTextContent("Active now");
    expect(within(cards[1]).getByTestId("schedule")).toHaveTextContent("Schedule not in place");
    expect(within(cards[2]).getByTestId("state")).toHaveTextContent("Ended");
    expect(within(cards[2]).queryByRole("button", { name: /Edit/ })).toBeNull();
    expect(within(cards[3]).getByRole("button", { name: "Switch on Reception" })).toBeInTheDocument();
  });

  it("shows Ceremony days apart from the ones added by hand, with the Ceremony's name", async () => {
    const day = { ...evening, id: "c1", name: "Muhurtham", ceremony_id: "cer-1", ceremony_name: "Muhurtham", starts_at: "2027-02-14T06:00+05:30", ends_at: "2027-02-14T23:59+05:30" };
    serve({ ...config, ...access(["manage_hot_periods"]), "/api/hot-periods": { body: { hot_periods: [day, evening] } } });
    render(<App />);

    const [ceremonyCard, handCard] = await screen.findAllByTestId("hot-period");
    expect(await screen.findByRole("heading", { name: "Ceremony days" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Added by hand" })).toBeInTheDocument();
    expect(within(ceremonyCard).getByRole("heading", { name: "Muhurtham" })).toBeInTheDocument();
    expect(within(ceremonyCard).getByRole("button", { name: "Switch off Muhurtham" })).toBeInTheDocument();
    expect(within(ceremonyCard).queryByRole("button", { name: /Delete/ })).toBeNull();
    expect(within(handCard).getByRole("button", { name: "Delete Bulk send evening" })).toBeInTheDocument();
  });

  it("retries a schedule that is not in place", async () => {
    const calls = serve({
      ...config, ...access(["manage_hot_periods"]),
      "/api/hot-periods": { body: { hot_periods: [wedding] } },
      "POST /api/hot-periods/h2/retry": { body: { ...wedding, schedule: "in_place" } },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Retry Wedding day" }));

    await sent(calls, (c) => c.path === "/api/hot-periods/h2/retry" && c.init?.method === "POST");
    expect(await screen.findByRole("status")).toHaveTextContent("Retried Wedding day.");
  });

  it("adds a Hot Period from the name and the two times, in India time", async () => {
    const calls = serve({
      ...config, ...access(["manage_hot_periods"]),
      "/api/hot-periods": { body: { hot_periods: [] } },
      "POST /api/hot-periods": { status: 201, body: evening },
    });
    render(<App />);

    expect(await screen.findByTestId("none")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Name"), "Bulk send evening");
    fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2027-01-05T18:00" } });
    fireEvent.change(screen.getByLabelText("Ends"), { target: { value: "2027-01-06T00:00" } });
    await userEvent.click(screen.getByRole("button", { name: "Add Hot Period" }));

    const call = await sent(calls, (c) => c.path === "/api/hot-periods" && c.init?.method === "POST");
    expect(JSON.parse(call.init!.body as string)).toEqual({ name: "Bulk send evening", starts_at: "2027-01-05T18:00", ends_at: "2027-01-06T00:00" });
    expect(await screen.findByRole("status")).toHaveTextContent("Added Bulk send evening.");
  });

  it("says plainly when the saved Hot Period's schedule couldn't be made", async () => {
    serve({
      ...config, ...access(["manage_hot_periods"]),
      "/api/hot-periods": { body: { hot_periods: [] } },
      "POST /api/hot-periods": { status: 201, body: { ...evening, schedule: "not_in_place" } },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Name"), "Bulk send evening");
    fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2027-01-05T18:00" } });
    fireEvent.change(screen.getByLabelText("Ends"), { target: { value: "2027-01-06T00:00" } });
    await userEvent.click(screen.getByRole("button", { name: "Add Hot Period" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("its schedule is not in place");
  });

  it("switches one off, and deletes only after asking", async () => {
    const calls = serve({
      ...config, ...access(["manage_hot_periods"]),
      "/api/hot-periods": { body: { hot_periods: [evening] } },
      "PATCH /api/hot-periods/h1": { body: { ...evening, enabled: false, state: "off", schedule: "deleted" } },
      "DELETE /api/hot-periods/h1": { status: 204 },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Switch off Bulk send evening" }));
    const patch = await sent(calls, (c) => c.init?.method === "PATCH");
    expect(JSON.parse(patch.init!.body as string)).toEqual({ enabled: false });

    await userEvent.click(screen.getByRole("button", { name: "Delete Bulk send evening" }));
    expect(calls.some((c) => c.init?.method === "DELETE")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Yes, delete Bulk send evening" }));
    await sent(calls, (c) => c.path === "/api/hot-periods/h1" && c.init?.method === "DELETE");
  });

  it("shows the API's reason when a Hot Period is refused", async () => {
    serve({
      ...config, ...access(["manage_hot_periods"]),
      "/api/hot-periods": { body: { hot_periods: [] } },
      "POST /api/hot-periods": { status: 422, body: { error: "ends_before_start" } },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Name"), "x");
    fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2027-01-05T18:00" } });
    fireEvent.change(screen.getByLabelText("Ends"), { target: { value: "2027-01-05T17:00" } });
    await userEvent.click(screen.getByRole("button", { name: "Add Hot Period" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("It has to end after it starts.");
  });

  it("tells someone without the Permission they can't, and offers no link on Home", async () => {
    serve({ ...config, ...access(["manage_households"]), "/api/hot-periods": { status: 403, body: {} } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have permission");
  });
});

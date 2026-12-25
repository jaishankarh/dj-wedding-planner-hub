import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HeadcountItems, HeadcountProposal } from "./Headcounts";
import { type Call, sent } from "./test-calls";

const lunch = { id: "i1", ceremony_id: "c1", name: "Muhurtham lunch", kind: "meals", include_infants: false };
const cell = (expected: number) => ({ confirmed: 0, expected, maximum: 9 });
const proposed = {
  item: lunch,
  ...cell(7),
  by_diet: { veg: cell(3), non_veg: cell(2), jain: cell(2) },
  by_food_need: { no_sugar: cell(2), low_salt: cell(1), satvik: cell(0), vegan: cell(0) },
  by_side: { bride: cell(5), groom: cell(3) },
  plates: { adult: cell(6), child: cell(1), infant: cell(1) },
  explanation: { added: 0, unanswered: 0, groups: [] },
  ai: null,
};
const split = {
  by_diet: { veg: 3, non_veg: 2, jain: 2 },
  by_food_need: { no_sugar: 2, low_salt: 1, satvik: 0, vegan: 0 },
  plates: { adult: 6, child: 1, infant: 1 },
};
const none = { state: "proposed", number: null, split: null, finalized_at: null, finalized_by: null, moved_since_finalized: false, override: null };
const final = { ...none, state: "finalized", number: 7, split, finalized_at: "2026-12-20T10:00:00+00:00", finalized_by: "Asha Admin" };
const changes = [
  { at: "2026-12-21T10:00:00+00:00", by: "Meera Boss", from: { number: 7, split }, to: { number: 9, split }, note: "Two more from Mysuru" },
  { at: "2026-12-20T10:00:00+00:00", by: "Asha Admin", from: null, to: { number: 7, split }, note: null },
];

type Answer = { status?: number; body: unknown };

/** `headcount` is what GET answers, in order (the last one repeats). */
function serve({ headcount = [none] as unknown[], events = [] as unknown[], put = {} as Answer, role = "admin" } = {}) {
  const calls: Call[] = [];
  let reads = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = `${method} ${url}`;
    calls.push({ path, init });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (url.includes("/my-access")) return json({ role, permissions: ["manage_headcounts"] });
    if (path.includes("/proposal")) return json(proposed);
    if (path === "GET /api/headcount-items/i1/headcount") return json(headcount[Math.min(reads++, headcount.length - 1)]);
    if (path === "GET /api/headcount-items/i1/history") return json({ events });
    if (method !== "GET") return json(put.body ?? final, put.status ?? (method === "POST" && url.endsWith("/overrides") ? 201 : 200));
    return json({ error: "not_found" }, 404);
  }));
  return calls;
}

const show = () => render(<HeadcountProposal ceremonyId="c1" itemId="i1" />);
const card = () => screen.findByTestId("headcount");
const body = (call: Call) => JSON.parse(String(call.init?.body));

describe("Finalizing a Headcount", () => {
  it("starts from Expected and finalizes what the Admin revises", async () => {
    const calls = serve({ headcount: [none, final] });
    show();

    expect(await card()).toHaveTextContent("Not finalized yet");
    fireEvent.click(await screen.findByRole("button", { name: "Set the number" }));
    expect(screen.getByLabelText("Headcount")).toHaveValue(7);
    expect(screen.getByLabelText("Veg")).toHaveValue(3);
    expect(screen.getByLabelText("No sugar")).toHaveValue(2);
    expect(screen.getByLabelText("Adult plates")).toHaveValue(6);
    fireEvent.change(screen.getByLabelText("Headcount"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("Veg"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Finalize" }));

    const call = await sent(calls, (c) => c.path === "PUT /api/headcount-items/i1/headcount");
    expect(body(call)).toEqual({ number: 8, split: { ...split, by_diet: { ...split.by_diet, veg: 4 } }, finalize: true });
    await vi.waitFor(() => expect(screen.getByTestId("headcount")).toHaveTextContent("Finalized by Asha Admin"));
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  });

  it("saves a draft without finalizing", async () => {
    const calls = serve({ headcount: [none, { ...none, number: 7, split }] });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Set the number" }));
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(body(await sent(calls, (c) => c.path.startsWith("PUT"))).finalize).toBe(false);
    await vi.waitFor(() => expect(screen.getByTestId("headcount")).toHaveTextContent("Saved, not finalized: 7"));
  });

  it("asks why when changing a finalized number, and shows the history", async () => {
    const calls = serve({ headcount: [{ ...final, moved_since_finalized: true }], events: changes });
    show();

    expect(await card()).toHaveTextContent("Moved since finalized");
    const rows = await screen.findAllByTestId("headcount-change");
    expect(rows[0]).toHaveTextContent("7 → 9");
    expect(rows[0]).toHaveTextContent("Two more from Mysuru");
    expect(rows[0]).toHaveTextContent("Meera Boss");
    expect(rows[1]).toHaveTextContent("Finalized at 7");

    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    const why = screen.getByLabelText("Why it changed");
    expect(why).toBeRequired();
    fireEvent.change(screen.getByLabelText("Headcount"), { target: { value: "9" } });
    fireEvent.change(why, { target: { value: "Cousins" } });
    fireEvent.click(screen.getByRole("button", { name: "Save change" }));
    expect(body(await sent(calls, (c) => c.path.startsWith("PUT")))).toEqual({ number: 9, split, note: "Cousins" });
  });

  it("is read-only to an Admin while the Super Admin's override stands", async () => {
    serve({ headcount: [{ ...final, override: { since: "2026-12-22T10:00:00+00:00" } }] });
    show();
    expect(within(await card()).getByTestId("override-marker")).toHaveTextContent("Set by the Super Admin");
    for (const name of ["Change", "Override", "Change override", "Lift override"])
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
  });

  it("says so when the Super Admin overrode it meanwhile", async () => {
    serve({ headcount: [final], put: { status: 409, body: { error: "overridden" } } });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Change" }));
    fireEvent.change(screen.getByLabelText("Why it changed"), { target: { value: "x" } });
    fireEvent.change(screen.getByLabelText("Headcount"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "Save change" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The Super Admin set this");
  });

  it("lets the Super Admin override, change and lift", async () => {
    const overridden = { ...final, override: { since: "2026-12-22T10:00:00+00:00" } };
    const calls = serve({ headcount: [final, overridden, overridden, final], role: "super_admin" });
    show();

    fireEvent.click(await screen.findByRole("button", { name: "Override" }));
    fireEvent.change(screen.getByLabelText("Headcount"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("Reason (optional, only you see it)"), { target: { value: "Ajji insists" } });
    fireEvent.click(screen.getByRole("button", { name: "Save override" }));
    expect(body(await sent(calls, (c) => c.path === "POST /api/overrides"))).toEqual(
      { kind: "headcount", target: "i1", value: { number: 12, split }, reason: "Ajji insists" });

    fireEvent.click(await screen.findByRole("button", { name: "Change override" }));
    fireEvent.click(screen.getByRole("button", { name: "Save override" }));
    expect(body(await sent(calls, (c) => c.path === "PUT /api/overrides/headcount/i1"))).toEqual({ value: { number: 7, split } });

    fireEvent.click(await screen.findByRole("button", { name: "Lift override" }));
    await sent(calls, (c) => c.path === "POST /api/overrides/headcount/i1/lift");
  });

  it("marks finalized, moved and overridden Items in the list", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => new Response(JSON.stringify(url.includes("/my-access")
      ? { role: "admin", permissions: ["manage_headcounts"] }
      : { items: [lunch], status: { i1: { finalized: true, number: 7, moved_since_finalized: true, override: { since: "2026-12-22T10:00:00+00:00" } } } }))));
    render(<HeadcountItems ceremonyId="c1" />);
    const row = await screen.findByTestId("headcount-item");
    expect(row).toHaveTextContent("Finalized: 7");
    expect(row).toHaveTextContent("Moved since finalized");
    expect(row).toHaveTextContent("Set by the Super Admin");
  });
});

describe("The Item of a finalized or overridden Headcount", () => {
  const vendors = [{ id: "v1", name: "Seed Kitchen", kind: "caterer", active: true }];
  const unlinked = { ...proposed, item: { ...lunch, vendor_id: null } };

  function item({ headcount = final as unknown, vendor = null as string | null, role = "admin" } = {}) {
    const calls: Call[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ path: `${method} ${url}`, init });
      const json = (value: unknown) => new Response(JSON.stringify(value), { status: 200 });
      if (url.includes("/my-access")) return json({ role, permissions: ["manage_headcounts"] });
      if (url.includes("/proposal")) return json({ ...unlinked, item: { ...unlinked.item, vendor_id: vendor } });
      if (url.endsWith("/headcount-items")) return json({ items: [], vendors });
      if (url.endsWith("/headcount")) return json(headcount);
      if (url.endsWith("/history")) return json({ events: [] });
      return json({ ...lunch, vendor_id: "v1" });
    }));
    return calls;
  }

  it("takes only its first Vendor once finalized", async () => {
    const calls = item();
    show();
    await vi.waitFor(() => expect(screen.getByTestId("headcount")).toHaveTextContent("Finalized by"));
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.queryByLabelText("Name")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Vendor"), { target: { value: "v1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    const call = await sent(calls, (c) => c.path === "PATCH /api/headcount-items/i1");
    expect(body(call)).toEqual({ vendor_id: "v1" });
    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument());
  });

  it("offers nothing to edit once finalized with a Vendor", async () => {
    item({ vendor: "v1" });
    show();
    await vi.waitFor(() => expect(screen.getByTestId("headcount")).toHaveTextContent("Finalized by"));
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  });

  it("offers an Admin nothing to edit while the Super Admin's override lasts", async () => {
    item({ headcount: { ...final, override: { since: "2026-12-21T10:00:00+00:00" } } });
    show();
    await vi.waitFor(() => expect(screen.getByTestId("headcount")).toHaveTextContent("Finalized by"));
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  });
});

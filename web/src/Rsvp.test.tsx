import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { RsvpPanel } from "./RsvpPanel";
import { sent } from "./test-calls";

const RECEPTION = { id: "c2", name: "Reception", date: "2027-02-16", date_tba: false };
const HALDI = { id: "c1", name: "Haldi", date: null, date_tba: true };
const staffAnswer = {
  guest_id: "g1", ceremony_id: "c2", answer: "attending", by: { kind: "staff", name: "Nikhil Fakename" }, how: "phone",
  at: "2027-01-04T09:00:00+00:00", on_behalf: true, overridden: false, override: null,
};
const PANEL = {
  household: { id: "h1", name: "Testwani family" },
  guests: [
    { id: "g1", name: "Priya Testwani", age_group: "adult", ceremonies: ["c1", "c2"] },
    { id: "g2", name: "Ravi Testwani", age_group: "adult", ceremonies: ["c2"] },
  ],
  ceremonies: [HALDI, RECEPTION],
  answers: [staffAnswer],
};

type Reply = { status?: number; body?: unknown };
function serve(routes: Record<string, Reply | ((init?: RequestInit) => Reply)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ path: url, init });
    const found = routes[url];
    const r = typeof found === "function" ? found(init) : found;
    if (!r) return new Response("not found", { status: 404 });
    return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
  }));
  return calls;
}

const access = (role: string, ...permissions: string[]) => ({ "/api/my-access": { body: { role, permissions } } });
const inviter = access("inviter", "record_attendance");

describe("The RSVP panel on a Household", () => {
  it("shows travel legs with their answers, and flags a stale one", async () => {
    const given = { by: { kind: "household_link" }, how: "app", at: "2027-01-04T09:00:00+00:00", on_behalf: false };
    const travel = [{
      guest_id: "g1", open: true, home_known: true,
      legs: [{ direction: "outbound", from: "Chennai", to: "Bengaluru", need: { value: "host_arranged", ...given }, request: "requested", split_from: null },
        { direction: "return", from: "Bengaluru", to: "Chennai", need: null, request: null, split_from: null }],
      stale: [{ direction: "between", from: "Bengaluru", to: "Puducherry", need: { value: "self_arranged", ...given }, request: "withdrawn" }],
    }];
    serve({ ...access("admin", "request_assistance"), "/api/households/h1/rsvp": { body: { ...PANEL, stays: [], travel } } });
    render(<RsvpPanel householdId="h1" />);

    const section = await screen.findByTestId("rsvp-travel");
    expect(section).toHaveTextContent("Chennai to Bengaluru: Host-arranged");
    expect(section).toHaveTextContent("Requested");
    expect(section).toHaveTextContent("Bengaluru to Chennai: not answered yet");
    expect(section).toHaveTextContent("Bengaluru to Puducherry: Self-arranged");
    expect(section).toHaveTextContent("No longer part of their journey");
    expect(section).toHaveTextContent("Household Link");
  });

  it("shows local rides with the typed place and time, and flags a stale one", async () => {
    const given = { by: { kind: "household_link" }, how: "app", at: "2027-01-04T09:00:00+00:00", on_behalf: false };
    const need = { value: "needed", place: "Fakepur Junction", city: "Bengaluru", time: "06:45", ...given };
    const transfers = [{
      guest_id: "g1", open: true,
      rides: [{ ceremony_id: "c2", ceremony: "Reception", kind: "arrival", need, request: "requested" },
        { ceremony_id: "c2", ceremony: "Reception", kind: "departure", need: null, request: null }],
      stale: [{ ceremony_id: "c1", ceremony: "Haldi", kind: "to_ceremony", need, request: "withdrawn" }],
    }];
    serve({ ...access("admin", "request_assistance"), "/api/households/h1/rsvp": { body: { ...PANEL, stays: [], travel: [], transfers } } });
    render(<RsvpPanel householdId="h1" />);

    const section = await screen.findByTestId("rsvp-transfers");
    expect(section).toHaveTextContent("Reception, arrival: Needed · Fakepur Junction, Bengaluru · 06:45");
    expect(section).toHaveTextContent("Requested");
    expect(section).toHaveTextContent("Reception, departure: not answered yet");
    expect(section).toHaveTextContent("Haldi, to the Ceremony");
    expect(section).toHaveTextContent("No longer attending");
  });

  it("shows stay answers and request states where the API sends them", async () => {
    const given = { by: { kind: "guest_link", name: "Priya Testwani" }, how: "app", at: "2027-01-04T09:00:00+00:00", on_behalf: false };
    const stays = [{
      guest_id: "g1", open: true, first_date: "2027-02-16", last_date: "2027-02-16",
      window: { arrival: "2027-02-15", departure: "2027-02-17", ...given }, need: { value: "host_arranged", ...given }, request: "requested",
    }];
    serve({ ...access("admin", "request_assistance"), "/api/households/h1/rsvp": { body: { ...PANEL, stays } } });
    render(<RsvpPanel householdId="h1" />);

    const section = await screen.findByTestId("rsvp-stays");
    expect(section).toHaveTextContent("Priya Testwani");
    expect(section).toHaveTextContent("15 Feb 2027 to 17 Feb 2027");
    expect(section).toHaveTextContent("Host-arranged");
    expect(section).toHaveTextContent("Requested");
    expect(section).toHaveTextContent("Priya Testwani's Guest Link");
    expect(screen.queryByRole("button", { name: "Record attendance" })).toBeNull();
  });

  it("flags a Stay Window that no longer covers, and shows no attendance when none is sent", async () => {
    const given = { by: { kind: "household_link" }, how: "app", at: "2027-01-04T09:00:00+00:00", on_behalf: false };
    const stays = [{ guest_id: "g1", window: { arrival: "2027-02-12", departure: "2027-02-13", ...given }, need: null, request: null, misses_ceremony: true }];
    const panel = { ...PANEL, answers: undefined };
    serve({ ...access("coordinator", "request_assistance"), "/api/households/h1/rsvp": { body: { ...panel, stays } } });
    render(<RsvpPanel householdId="h1" />);

    expect(await screen.findByTestId("rsvp-stays")).toHaveTextContent("Doesn't cover every day they are attending");
    expect(screen.queryByTestId("rsvp-c2")).toBeNull();
    expect(screen.queryByText(/Not answered yet|answered$/)).toBeNull();
  });

  it("shows who is coming to what, who hasn't answered, and who recorded each answer", async () => {
    serve({ ...inviter, "/api/households/h1/rsvp": { body: PANEL } });
    render(<RsvpPanel householdId="h1" />);

    const haldi = await screen.findByTestId("rsvp-c1");
    expect(haldi).toHaveTextContent("Haldi");
    expect(haldi).toHaveTextContent("Date to be announced");
    expect(haldi).toHaveTextContent("Not answered yet");
    expect(haldi).not.toHaveTextContent("Ravi");
    const reception = screen.getByTestId("rsvp-c2");
    expect(reception).toHaveTextContent("Attending");
    expect(reception).toHaveTextContent("Nikhil Fakename · By phone · 4 Jan 2027");
    expect(screen.getByRole("region", { name: "RSVP" })).toHaveTextContent("1 of 3 answered");
  });

  it("is not there for someone who may neither record attendance nor enter RSVPs", async () => {
    const calls = serve(access("coordinator", "view_day"));
    render(<RsvpPanel householdId="h1" />);

    await sent(calls, (c) => c.path === "/api/my-access");
    expect(screen.queryByRole("region", { name: "RSVP" })).toBeNull();
    expect(calls.map((c) => c.path)).toEqual(["/api/my-access"]);
  });

  it("records attendance with how it was heard, sending only what changed", async () => {
    const saved = { ...PANEL, answers: [staffAnswer, { ...staffAnswer, guest_id: "g2", how: "message" }] };
    const calls = serve({ ...inviter, "/api/households/h1/rsvp": { body: PANEL }, "/api/households/h1/rsvp/attendance": { body: saved } });
    render(<RsvpPanel householdId="h1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Record attendance" }));

    fireEvent.click(within(screen.getByRole("group", { name: "Ravi Testwani, Reception" })).getByRole("button", { name: "Attending" }));
    fireEvent.click(screen.getByRole("button", { name: "Save attendance" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose how you heard it.");

    fireEvent.change(screen.getByLabelText("How did you hear?"), { target: { value: "message" } });
    fireEvent.click(screen.getByRole("button", { name: "Save attendance" }));

    const call = await sent(calls, (c) => c.init?.method === "PUT");
    expect(JSON.parse(String(call.init?.body))).toEqual({ how: "message", answers: [{ guest_id: "g2", ceremony_id: "c2", answer: "attending" }] });
    // The form's own "By message" option matches until the form goes.
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save attendance" })).toBeNull());
    expect(screen.getByText(/By message/)).toBeInTheDocument();
  });

  it("fills in everyone coming to everything, to adjust before saving", async () => {
    serve({ ...inviter, "/api/households/h1/rsvp": { body: PANEL } });
    render(<RsvpPanel householdId="h1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Record attendance" }));

    fireEvent.click(screen.getByRole("button", { name: "Everyone is coming to everything" }));

    for (const name of ["Priya Testwani, Haldi", "Priya Testwani, Reception", "Ravi Testwani, Reception"]) {
      expect(within(screen.getByRole("group", { name })).getByRole("button", { name: "Attending" })).toHaveAttribute("aria-pressed", "true");
    }
  });

  it("keeps an answer the Super Admin set read only for everyone else", async () => {
    const locked = { ...PANEL, answers: [{ ...staffAnswer, overridden: true, override: { since: "2027-01-04T09:00:00+00:00" } }] };
    serve({ ...inviter, "/api/households/h1/rsvp": { body: locked } });
    render(<RsvpPanel householdId="h1" />);
    expect(await screen.findByTestId("override-marker")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Record attendance" }));

    const group = screen.getByRole("group", { name: "Priya Testwani, Reception" });
    expect(within(group).getByRole("button", { name: "Not attending" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /^Override/ })).toBeNull();
  });

  const locked = { ...staffAnswer, answer: "not_attending", overridden: true, override: { since: "2027-01-05T09:00:00+00:00" } };
  const refusal = { status: 409, body: { error: "overridden" } };

  /** A panel whose Reception answer for Priya is overridden after the recording starts. */
  async function overriddenMidRecording(saves: Reply[], after: unknown = { ...PANEL, answers: [locked] }) {
    let reads = 0;
    const calls = serve({
      ...inviter,
      "/api/households/h1/rsvp": () => ({ body: reads++ ? after : PANEL }),
      "/api/households/h1/rsvp/attendance": () => saves.shift() ?? { status: 500 },
    });
    render(<RsvpPanel householdId="h1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Record attendance" }));
    fireEvent.change(screen.getByLabelText("How did you hear?"), { target: { value: "phone" } });
    return calls;
  }
  const choose = (who: string, answer: string) =>
    fireEvent.click(within(screen.getByRole("group", { name: who })).getByRole("button", { name: answer }));
  const puts = (calls: { init?: RequestInit }[]) =>
    calls.filter((c) => c.init?.method === "PUT").map((c) => JSON.parse(String(c.init?.body)).answers);

  it("drops a choice the Super Admin overrode meanwhile, saves the rest and says which", async () => {
    const calls = await overriddenMidRecording([refusal, { body: { ...PANEL, answers: [locked, { ...staffAnswer, guest_id: "g2" }] } }]);
    choose("Priya Testwani, Reception", "Attending");
    choose("Priya Testwani, Haldi", "Attending");
    choose("Priya Testwani, Reception", "Not attending");
    choose("Priya Testwani, Reception", "Attending");
    choose("Ravi Testwani, Reception", "Attending");
    // Priya's Reception answer is what was already saved, so only the other two are sent with it changed.
    choose("Priya Testwani, Reception", "Not attending");
    fireEvent.click(screen.getByRole("button", { name: "Save attendance" }));

    expect(await screen.findByRole("button", { name: "Record attendance" })).toBeInTheDocument();
    const [first, second] = puts(calls);
    expect(first).toHaveLength(3);
    expect(second).toEqual([
      { guest_id: "g1", ceremony_id: "c1", answer: "attending" },
      { guest_id: "g2", ceremony_id: "c2", answer: "attending" },
    ]);
    // Her choice matched what the Super Admin set, so nothing of it was lost.
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("names the choices not saved because of the override", async () => {
    const calls = await overriddenMidRecording(
      [refusal, { body: PANEL }],
      { ...PANEL, answers: [{ ...locked, answer: "attending" }] },
    );
    choose("Priya Testwani, Reception", "Not attending");
    choose("Ravi Testwani, Reception", "Attending");
    fireEvent.click(screen.getByRole("button", { name: "Save attendance" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Not saved, because the Super Admin set it: Priya Testwani, Reception. Your other choices were saved.",
    );
    expect(puts(calls)[1]).toEqual([{ guest_id: "g2", ceremony_id: "c2", answer: "attending" }]);
  });

  it("sends nothing more when every choice was overridden", async () => {
    const calls = await overriddenMidRecording([refusal], { ...PANEL, answers: [{ ...locked, answer: "attending" }] });
    choose("Priya Testwani, Reception", "Not attending");
    fireEvent.click(screen.getByRole("button", { name: "Save attendance" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Not saved, because the Super Admin set it: Priya Testwani, Reception.");
    expect(screen.getByRole("alert")).not.toHaveTextContent("other choices");
    expect(screen.queryByRole("button", { name: "Save attendance" })).toBeNull();
    expect(puts(calls)).toHaveLength(1);
  });

  it.each([
    ["another refusal", { status: 409, body: { error: "something_else" } }, undefined],
    ["a refusal with nothing now overridden", refusal, PANEL],
  ])("doesn't try again after %s, and keeps the choices", async (_, answer, after) => {
    const calls = await overriddenMidRecording([answer as Reply], after ?? PANEL);
    choose("Ravi Testwani, Reception", "Attending");
    fireEvent.click(screen.getByRole("button", { name: "Save attendance" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That didn't work. Try again.");
    expect(screen.getByRole("button", { name: "Save attendance" })).toBeEnabled();
    expect(puts(calls)).toHaveLength(1);
  });

  it("lets the Super Admin override an answer and lift it", async () => {
    const calls = serve({
      ...access("super_admin", "record_attendance"), "/api/households/h1/rsvp": { body: PANEL }, "/api/overrides": { status: 201, body: {} },
    });
    render(<RsvpPanel householdId="h1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Override Priya Testwani, Reception" }));
    fireEvent.click(screen.getByRole("button", { name: "Set as Not attending" }));

    const call = await sent(calls, (c) => c.path === "/api/overrides");
    expect(JSON.parse(String(call.init?.body))).toEqual({ kind: "attendance", target: "g1:c2", value: { answer: "not_attending" } });
  });

  it("says so when nobody is invited yet", async () => {
    serve({ ...inviter, "/api/households/h1/rsvp": { body: { ...PANEL, ceremonies: [], answers: [], guests: [] } } });
    render(<RsvpPanel householdId="h1" />);

    expect(await screen.findByText("Nobody here is invited to a Ceremony yet.")).toBeInTheDocument();
  });
});

describe("The RSVP summary", () => {
  beforeEach(() => window.history.replaceState(null, "", "/rsvp"));

  const SUMMARY = {
    ceremonies: [{ ...RECEPTION, attending: 5, not_attending: 2, unanswered: 10 }],
    households: [
      { id: "h1", name: "Testwani family", invited: 3, answered: 1, status: "partly" },
      { id: "h2", name: "Aiyar family", invited: 2, answered: 0, status: "not_answered" },
    ],
  };

  it("counts each Ceremony and shows each Household's status, linking to the Circle view", async () => {
    serve({ "/api/rsvp/summary": { body: SUMMARY }, ...access("inviter", "record_attendance", "fix_contacts") });
    render(<App />);

    const reception = await screen.findByTestId("summary-c2");
    expect(reception).toHaveTextContent("Attending5");
    expect(reception).toHaveTextContent("Not attending2");
    expect(reception).toHaveTextContent("Not answered yet10");
    const [first, second] = screen.getAllByTestId("summary-household");
    expect(first).toHaveTextContent("Partly answered");
    expect(first).toHaveTextContent("1 of 3");
    expect(second).toHaveTextContent("Not answered");
    expect(within(first).getByRole("link")).toHaveAttribute("href", "/circle/h1");
  });

  it("links an Admin to the Household", async () => {
    serve({ "/api/rsvp/summary": { body: SUMMARY }, ...access("admin", "record_attendance", "manage_households", "fix_contacts") });
    render(<App />);

    const [first] = await screen.findAllByTestId("summary-household");
    expect(await within(first).findByRole("link")).toHaveAttribute("href", "/households/h1");
  });

  it("tells a Coordinator they don't have permission", async () => {
    serve({ "/api/rsvp/summary": { status: 403 }, ...access("coordinator", "view_day") });
    render(<App />);

    expect(await screen.findByText(/don't have permission/i)).toBeInTheDocument();
  });
});

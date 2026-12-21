import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HouseholdInvitations } from "./HouseholdInvitations";

type Ravi = Partial<{ excluded: boolean; added_after_invitation: boolean; individually_invited: boolean; also_covered: boolean }>;
const flags = { excluded: false, added_after_invitation: false, individually_invited: false, also_covered: false };
const guests = (invited: boolean, ravi: Ravi = {}) => [
  { id: "g1", name: "Priya Testwani", invited, source: invited ? "household" : null, ...flags },
  {
    id: "g2", name: "Ravi Testwani", invited: (invited && !ravi.excluded) || !!ravi.individually_invited,
    source: ravi.individually_invited ? "individual" : invited && !ravi.excluded ? "household" : null, ...flags, ...ravi,
  },
];

function view(haldiInvited: boolean, ravi: Ravi = {}) {
  return {
    household_id: "h1",
    ceremonies: [
      { ceremony: { id: "c1", name: "Haldi", kind: "marriage", city: "Bengaluru", date: null, start_time: null }, invited: haldiInvited, invitation: haldiInvited ? { how: "app", at: "2027-01-04T09:00:00Z", by: { id: "u1", name: "Lakshmi" } } : null, guests: guests(haldiInvited, ravi) },
      { ceremony: { id: "c2", name: "Reception", kind: "reception_party", city: "Puducherry", date: "2027-02-16", start_time: "19:00" }, invited: true, invitation: { how: "app", at: "2027-01-04T09:00:00Z", by: null }, guests: guests(true) },
    ],
  };
}

function serve(...responses: unknown[]) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const queue = [...responses];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url.includes("/my-access")) return new Response(JSON.stringify({ role: "admin", permissions: [] }), { status: 200 });
    calls.push({ url, init });
    return new Response(JSON.stringify(queue.length > 1 ? queue.shift() : queue[0]), { status: 200 });
  }));
  return calls;
}

describe("A Household's Invitations", () => {
  it("lists every Ceremony, Date to be announced ones too, with whether the Household is invited", async () => {
    serve(view(false));
    render(<HouseholdInvitations householdId="h1" />);

    const haldi = await screen.findByTestId("invitation-c1");
    expect(haldi).toHaveTextContent("Haldi");
    expect(haldi).toHaveTextContent("Date to be announced");
    expect(haldi).toHaveTextContent("Not invited");
    const reception = screen.getByTestId("invitation-c2");
    expect(reception).toHaveTextContent("Invited");
    expect(reception).toHaveTextContent("All 2 Guests");
  });

  it("invites the Household in one tap", async () => {
    const calls = serve(view(false), view(true));
    render(<HouseholdInvitations householdId="h1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Invite to Haldi" }));

    expect(await within(screen.getByTestId("invitation-c1")).findByText("Invited")).toBeInTheDocument();
    const post = calls.find((c) => c.init?.method === "POST");
    expect(post?.url).toContain("/households/h1/invitations");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ ceremony_id: "c1", how: "app" });
  });

  it("asks before ending an Invitation, saying it may already have been sent", async () => {
    const calls = serve(view(true), view(false));
    render(<HouseholdInvitations householdId="h1" />);

    fireEvent.click(await screen.findByRole("button", { name: "End the Invitation to Haldi" }));
    expect(screen.getByText(/may already have been sent/)).toBeInTheDocument();
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Yes, end it" }));

    expect(await within(screen.getByTestId("invitation-c1")).findByText("Not invited")).toBeInTheDocument();
    expect(calls.find((c) => c.init?.method === "POST")?.url).toContain("/households/h1/invitations/c1/end");
  });

  it("leaves a Guest out with a tick and shows who is left out", async () => {
    const calls = serve(view(true), view(true, { excluded: true }));
    render(<HouseholdInvitations householdId="h1" />);

    fireEvent.click(await screen.findByRole("checkbox", { name: "Leave Ravi Testwani out of Haldi" }));

    expect(await screen.findByRole("checkbox", { name: "Leave Ravi Testwani out of Haldi" })).toBeChecked();
    expect(screen.getByTestId("invitation-c1")).toHaveTextContent("1 of 2 Guests");
    const post = calls.find((c) => c.init?.method === "POST");
    expect(post?.url).toContain("/households/h1/invitations/c1/exclusions");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ guest_id: "g2", how: "app" });
  });

  it("flags a Guest added after the Invitation until an Admin has looked", async () => {
    const calls = serve(view(true, { added_after_invitation: true }), view(true));
    render(<HouseholdInvitations householdId="h1" />);

    expect(await screen.findByTestId("added-after")).toHaveTextContent("Added after the Invitation");
    fireEvent.click(screen.getByRole("button", { name: "Mark Ravi Testwani as looked at for Haldi" }));

    await waitFor(() => expect(screen.queryByTestId("added-after")).not.toBeInTheDocument());
    const post = calls.find((c) => c.init?.method === "POST");
    expect(post?.url).toContain("/households/h1/guests/g2/invitation-review");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ ceremony_id: "c1", how: "app" });
  });

  it("invites one Guest alone to a Ceremony the Household isn't invited to", async () => {
    const calls = serve(view(false), view(false, { individually_invited: true }));
    render(<HouseholdInvitations householdId="h1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Invite Ravi Testwani alone to Haldi" }));

    expect(await screen.findByRole("button", { name: "End Ravi Testwani's own Invitation to Haldi" })).toBeInTheDocument();
    expect(screen.getByTestId("invitation-c1")).toHaveTextContent("1 Guest invited alone");
    const post = calls.find((c) => c.init?.method === "POST");
    expect(post?.url).toContain("/households/h1/guests/g2/individual-invitations");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ ceremony_id: "c1", how: "app" });
  });

  it("shows an Individual Invitation also covered by the Household Invitation, which can't be excluded", async () => {
    serve(view(true, { individually_invited: true, also_covered: true }));
    render(<HouseholdInvitations householdId="h1" />);

    expect(await screen.findByText("Invited alone · also covered by the Household Invitation")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Leave Ravi Testwani out of Haldi" })).toBeDisabled();
  });

  it("shows an Inviter who is invited, left out or invited alone, with nothing to change", async () => {
    serve(view(true, { excluded: true }));
    render(<HouseholdInvitations householdId="h1" readOnly />);

    expect(await screen.findByTestId("left-out")).toHaveTextContent("Left out: Ravi Testwani");
    expect(screen.getByTestId("invitation-c1")).toHaveTextContent("Invited");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.getByText(/Only an Admin can change who is invited/)).toBeInTheDocument();
  });

  it("shows an overridden Household Invitation as Set by the Super Admin, read-only for an Admin", async () => {
    const overridden = view(true);
    (overridden.ceremonies[0] as Record<string, unknown>).override = { since: "2027-01-05T09:00:00Z" };
    serveWithRole("admin", overridden);
    render(<HouseholdInvitations householdId="h1" />);

    expect(await screen.findByTestId("override-marker")).toHaveTextContent("Set by the Super Admin");
    expect(screen.getByText("Only the Super Admin can change this.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "End the Invitation to Haldi" })).not.toBeInTheDocument();
  });

  it("lets the Super Admin override a Household Invitation with a reason", async () => {
    const calls = serveWithRole("super_admin", view(false));
    render(<HouseholdInvitations householdId="h1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Override the Invitation to Haldi" }));
    fireEvent.change(screen.getByLabelText("Reason (only you see it)"), { target: { value: "the families agreed" } });
    fireEvent.click(screen.getByRole("button", { name: "Set as Invited" }));

    await waitFor(() => expect(calls.some((c) => c.url.includes("/overrides"))).toBe(true));
    const post = calls.find((c) => c.url.includes("/overrides"));
    expect(JSON.parse(String(post?.init?.body))).toEqual({ kind: "household_invitation", target: "h1:c1", value: { invited: true }, reason: "the families agreed" });
  });
});

function serveWithRole(role: string, body: unknown) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    if (url.includes("/my-access")) return new Response(JSON.stringify({ role, permissions: [] }), { status: 200 });
    if (url.includes("/overrides")) return new Response(JSON.stringify({}), { status: 201 });
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  return calls;
}

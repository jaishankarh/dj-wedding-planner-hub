import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HouseholdInvitations } from "./HouseholdInvitations";

const guests = (invited: boolean, ravi: Partial<{ excluded: boolean; added_after_invitation: boolean }> = {}) => [
  { id: "g1", name: "Priya Testwani", invited, source: invited ? "household" : null, excluded: false, added_after_invitation: false },
  { id: "g2", name: "Ravi Testwani", invited: invited && !ravi.excluded, source: invited && !ravi.excluded ? "household" : null, excluded: false, added_after_invitation: false, ...ravi },
];

function view(haldiInvited: boolean, ravi: Partial<{ excluded: boolean; added_after_invitation: boolean }> = {}) {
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
});

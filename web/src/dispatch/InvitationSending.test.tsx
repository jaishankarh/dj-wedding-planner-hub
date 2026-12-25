import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { InvitationSending } from "./InvitationSending";
import { flush } from "./outbox";

// Sending an Invitation personally from a Household (Spec 4.4, #214).

const address = "https://app.example.org/h#AAAAAAAAAAAAAAAAAAAAAA";
const message = {
  language: "en", preferred_language: "en", subject: "Our wedding invitation", text: "Dear Raos,\n{household_link}\nAnil",
  message_version: "0123456789ab", ceremonies: [{ id: "r", name: "Reception" }], household_link: null, link_replaced: false, link_live: false,
  contacts: [{ id: "c1", kind: "email", value: "rao@example.org", mailto_address: "rao@example.org" }], test_mode: false, last_dispatch: null,
};
const composed = { ...message, household_link: address, text: `Dear Raos,\n${address}\nAnil` };
const none = { invitation_status: { status: "not_sent", mode: null }, dispatches: [] };
const sentOne = {
  invitation_status: { status: "sent", mode: "personal" },
  dispatches: [{
    id: "d1", channel: "email", mode: "personal", sender: { id: "me", name: "Anil Seedwell" }, contact_kind: "email", language: "en", status: "opened",
    at: "2027-01-04T09:00:00+00:00", ceremonies: [{ id: "r", name: "Reception" }], assets: [], can_mark_not_sent: true,
    events: [{ status: "opened", at: "2027-01-04T09:00:00+00:00", source: "tap", detail_code: null }],
  }],
};

let history: unknown = none;
let preview: unknown = message;
let calls: { method: string; url: string; body: string }[] = [];

beforeEach(() => {
  localStorage.clear();
  history = none;
  preview = message;
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      calls.push({ method, url, body: String(init?.body ?? "") });
      if (url === "/api/auth/me") return new Response(JSON.stringify({ id: "me" }));
      if (url.startsWith("/api/households/h1/invitation/compose")) return new Response(JSON.stringify(method === "POST" ? { ...(preview as typeof message), household_link: address, text: composed.text } : preview), { status: (preview as { error?: string }).error ? 409 : 200 });
      if (url === "/api/households/h1/dispatches") {
        if (method === "GET") return new Response(JSON.stringify(history));
        history = sentOne;
        return new Response(JSON.stringify({ id: "d1" }), { status: 201 });
      }
      if (url === "/api/dispatches/d1/not-sent") return new Response("{}");
      return new Response("{}", { status: 404 });
    }),
  );
});

const open = async () => userEvent.click(await screen.findByRole("button", { name: "Send Invitation" }));
const posts = () => calls.filter((c) => c.method === "POST").map((c) => c.url);

describe("Sending an Invitation", () => {
  it("shows the status and, for a first send, writes the message and a filled-in mail link", async () => {
    render(<InvitationSending householdId="h1" />);
    expect(await screen.findByTestId("invitation-status")).toHaveTextContent("Not sent");

    await open();

    const link = await screen.findByRole("link", { name: "Open in my email app" });
    expect(link.getAttribute("href")).toBe(
      `mailto:rao@example.org?subject=Our%20wedding%20invitation&body=${encodeURIComponent(composed.text.replace(/\n/g, "\r\n"))}`,
    );
    expect(screen.getByTestId("message")).toHaveTextContent(address);
    expect(posts()).toEqual(["/api/households/h1/invitation/compose"]);
  });

  it("records the send on tap, then lets the sender say they didn't send it", async () => {
    render(<InvitationSending householdId="h1" />);
    await open();

    await userEvent.click(await screen.findByRole("link", { name: "Open in my email app" }));

    expect(await screen.findByText("Recorded as sent (Personal, not confirmable).")).toBeInTheDocument();
    const sent = JSON.parse(calls.find((c) => c.method === "POST" && c.url.endsWith("/dispatches"))!.body);
    expect(sent).toMatchObject({ channel: "email", contact_id: "c1", language: "en", message_version: "0123456789ab", ceremony_ids: ["r"] });

    await userEvent.click(screen.getByRole("button", { name: "I didn't send it" }));
    await waitFor(() => expect(posts()).toContain("/api/dispatches/d1/not-sent"));
  });

  it("still marks it Not sent after a flush has recorded and dropped the tap", async () => {
    let online = false;
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
      !online && init?.method === "POST" && String(input).endsWith("/dispatches") ? Promise.reject(new TypeError("offline")) : real(input, init)));
    render(<InvitationSending householdId="h1" />);
    await open();
    await userEvent.click(await screen.findByRole("link", { name: "Open in my email app" }));
    expect(await screen.findByText(/Not recorded yet/)).toBeInTheDocument();

    online = true;
    await act(() => flush());

    expect(await screen.findByText("Recorded as sent (Personal, not confirmable).")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "I didn't send it" }));
    expect(await screen.findByText("Marked as not sent.")).toBeInTheDocument();
    expect(posts()).toContain("/api/dispatches/d1/not-sent");
  });

  it("says a refused send wasn't recorded, and offers nothing to undo", async () => {
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
      init?.method === "POST" && String(input).endsWith("/dispatches") ? Promise.resolve(new Response("{}", { status: 409 })) : real(input, init)));
    render(<InvitationSending householdId="h1" />);
    await open();
    await userEvent.click(await screen.findByRole("link", { name: "Open in my email app" }));

    expect(await screen.findByText("This send couldn't be recorded, so it doesn't count as sent.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "I didn't send it" })).not.toBeInTheDocument();
  });

  it("says in the history which member an Invitation was for", async () => {
    history = { ...sentOne, dispatches: [{ ...sentOne.dispatches[0], mode: "bulk", member: { id: "g1", name: "Priya Testwani" } }] };
    render(<InvitationSending householdId="h1" />);

    expect(await screen.findByTestId("dispatch")).toHaveTextContent("to Priya Testwani's email address (their Guest Link)");
  });

  it("warns before replacing a link already sent, and writes only when asked", async () => {
    preview = { ...message, link_live: true, last_dispatch: { at: "2027-01-04T09:00:00+00:00", channel: "email", mode: "personal", sender: { id: "u", name: "Anil Seedwell" } } };
    render(<InvitationSending householdId="h1" />);
    await open();

    expect(await screen.findByText(/Already sent by Anil Seedwell on 4 Jan 2027.* by Email/)).toBeInTheDocument();
    expect(screen.getByText(/the link in messages already sent stops working/)).toBeInTheDocument();
    expect(posts()).toEqual([]);

    await userEvent.click(screen.getByRole("button", { name: "Write the message" }));
    expect(await screen.findByRole("link", { name: "Open in my email app" })).toBeInTheDocument();
  });

  it("switches the language without making another link", async () => {
    render(<InvitationSending householdId="h1" />);
    await open();
    await screen.findByRole("link", { name: "Open in my email app" });
    preview = { ...message, language: "kn", text: "ನಮಸ್ಕಾರ {household_link}" };

    await userEvent.selectOptions(screen.getByLabelText("Language of this message"), "kn");

    await waitFor(() => expect(screen.getByTestId("message")).toHaveTextContent(`ನಮಸ್ಕಾರ ${address}`));
    expect(posts()).toEqual(["/api/households/h1/invitation/compose"]);
  });

  it("says outside production when the address is left out", async () => {
    preview = { ...message, test_mode: true, contacts: [{ ...message.contacts[0], mailto_address: null }] };
    render(<InvitationSending householdId="h1" />);
    await open();

    expect(await screen.findByText(/TEST: the address is left out/)).toBeInTheDocument();
  });

  it.each([
    ["no_invitations", "This Household isn't invited to any Ceremony yet."],
    ["not_reachable", /There's no email address for this Household/],
  ])("explains a refusal (%s)", async (error, words) => {
    preview = { error };
    render(<InvitationSending householdId="h1" />);
    await open();

    expect(await screen.findByRole("alert")).toHaveTextContent(words);
  });

  it("lists the Dispatch history with who, when, how and which Ceremonies", async () => {
    history = sentOne;
    render(<InvitationSending householdId="h1" />);

    const row = await screen.findByTestId("dispatch");
    expect(row).toHaveTextContent("Email · Personal · by Anil Seedwell");
    expect(row).toHaveTextContent("to their email address");
    expect(row).toHaveTextContent("Reception");
    expect(within(row).getByRole("button", { name: "I didn't send it" })).toBeInTheDocument();
  });

  it("says why a Bulk email was cancelled", async () => {
    history = {
      invitation_status: { status: "not_sent", mode: null },
      dispatches: [{
        ...sentOne.dispatches[0], mode: "bulk", status: "cancelled", can_mark_not_sent: false,
        events: [{ status: "cancelled", at: "2027-01-04T09:00:00+00:00", source: "provider", detail_code: "link_revoked" }],
      }],
    };
    render(<InvitationSending householdId="h1" />);

    expect(await screen.findByTestId("dispatch")).toHaveTextContent("Cancelled: the Household Link had been revoked");
  });

  it("says a Bulk email from Gmail has no delivery status", async () => {
    history = {
      invitation_status: { status: "sent", mode: "bulk" },
      dispatches: [{ ...sentOne.dispatches[0], mode: "bulk", status: "handed_over", sending_account: "gmail", can_mark_not_sent: false }],
    };
    render(<InvitationSending householdId="h1" />);

    expect(await screen.findByTestId("dispatch")).toHaveTextContent("Handed over to Gmail (no delivery status)");
  });
});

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
  contacts: [{ id: "c1", kind: "email", value: "rao@example.org", apps: [], mailto_address: "rao@example.org", link_number: null }],
  preferred: { channel: "email", contact_id: "c1" }, test_mode: false, last_dispatch: null,
  assets: [], missing_cards: [], send_each_ceremony_asset: false, text_without_cards: "Dear Raos,\n{household_link}\nAnil",
};
const phone = (id: string, value: string, apps: string[]) => ({ id, kind: "phone", value, apps, mailto_address: null, link_number: value });
const onPhones = {
  ...message,
  contacts: [message.contacts[0], phone("p1", "+919845012345", ["whatsapp", "signal"]), phone("p2", "+919845099999", ["whatsapp", "telegram"])],
  preferred: { channel: "whatsapp", contact_id: "p1" },
};
const composed = { ...message, household_link: address, text: `Dear Raos,\n${address}\nAnil`, text_without_cards: `Dear Raos,\n${address}\nAnil` };
const none = { invitation_status: { status: "not_sent", mode: null }, dispatches: [], send_each_ceremony_asset: false };
const sentOne = {
  invitation_status: { status: "sent", mode: "personal" },
  send_each_ceremony_asset: false,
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
      if (url === "/api/households/h1/invitation/cards") return new Response("{}");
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

  it("says in the history which Guest an Invitation was for", async () => {
    history = { ...sentOne, dispatches: [{ ...sentOne.dispatches[0], mode: "bulk", guest: { id: "g1", name: "Priya Testwani" } }] };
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
    ["not_reachable", /This Household can't be messaged.*Hand Delivery or Post\/Courier/],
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

// WhatsApp, Signal and Telegram (#215).
const dispatched = () => calls.filter((c) => c.method === "POST" && c.url.endsWith("/dispatches")).map((c) => JSON.parse(c.body));
const choose = async (label: string, value: string) => userEvent.selectOptions(await screen.findByLabelText(label), value);

describe("Choosing the Channel and Contact", () => {
  let order: string[] = [];
  const copy = vi.fn(async (text: string) => void order.push(`copy ${text}`));
  const share = vi.fn(async (data: { text: string }) => void order.push(`share ${data.text}`));
  const openWindow = vi.fn((url: string) => void order.push(`open ${url}`));

  async function openSheet(found: unknown = onPhones) {
    preview = found;
    render(<InvitationSending householdId="h1" />);
    await open();
    await screen.findByTestId("message");
  }
  const device = (userAgent: string) => {
    Object.defineProperty(navigator, "userAgent", { configurable: true, value: userAgent });
    Object.defineProperty(navigator, "share", { configurable: true, value: share });
  };

  beforeEach(() => {
    order = [];
    vi.clearAllMocks();
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: copy } });
    vi.stubGlobal("open", openWindow);
    device("Mozilla/5.0 (X11; Linux x86_64)");
  });

  it("offers only the Channels a Contact allows, with the Preferred one and its Contact chosen", async () => {
    await openSheet();

    const channel = screen.getByLabelText("Channel") as HTMLSelectElement;
    expect([...channel.options].map((o) => o.text)).toEqual(["Email", "WhatsApp", "Signal", "Telegram"]);
    expect(channel.value).toBe("whatsapp");
    const numbers = screen.getByLabelText("Phone number") as HTMLSelectElement;
    expect([...numbers.options].map((o) => o.text)).toEqual(["+91 98450 12345", "+91 98450 99999"]);
    expect(numbers.value).toBe("p1");
  });

  it("offers only Email where there is no app number", async () => {
    await openSheet(message);

    expect([...(screen.getByLabelText("Channel") as HTMLSelectElement).options].map((o) => o.text)).toEqual(["Email"]);
  });

  it("opens WhatsApp on the chosen number and records the send", async () => {
    await openSheet();
    await choose("Phone number", "p2");

    await userEvent.click(screen.getByRole("button", { name: "Open in WhatsApp" }));

    expect(openWindow).toHaveBeenCalledWith(`https://wa.me/919845099999?text=${encodeURIComponent(composed.text)}`, "_blank", "noopener,noreferrer");
    await screen.findByText("Recorded as sent (Personal, not confirmable).");
    expect(dispatched()).toMatchObject([{ channel: "whatsapp", contact_id: "p2", language: "en", ceremony_ids: ["r"] }]);
  });

  it("opens Telegram's share screen and records no Contact", async () => {
    await openSheet();
    await choose("Channel", "telegram");

    await userEvent.click(screen.getByRole("button", { name: "Open in Telegram" }));

    expect(openWindow.mock.calls[0][0]).toBe(`https://t.me/share/url?url=${encodeURIComponent(address)}&text=${encodeURIComponent(composed.text)}`);
    await screen.findByText("Recorded as sent (Personal, not confirmable).");
    expect(dispatched()).toMatchObject([{ channel: "telegram", contact_id: null }]);
  });

  it("on a computer copies the message, then opens Signal on the number", async () => {
    await openSheet();
    await choose("Channel", "signal");

    await userEvent.click(screen.getByRole("button", { name: "Copy the message and open Signal" }));

    expect(order).toEqual([`copy ${composed.text}`, "open https://signal.me/#p/+919845012345"]);
    expect(await screen.findByText(/Message copied/)).toBeInTheDocument();
    expect(share).not.toHaveBeenCalled();
    await screen.findByText("Recorded as sent (Personal, not confirmable).");
    expect(dispatched()).toMatchObject([{ channel: "signal", contact_id: "p1" }]);
  });

  it("on a phone copies the message, then opens the share sheet", async () => {
    device("Mozilla/5.0 (Linux; Android 14) Mobile");
    await openSheet();
    await choose("Channel", "signal");

    await userEvent.click(screen.getByRole("button", { name: "Share to Signal" }));

    expect(order).toEqual([`copy ${composed.text}`, `share ${composed.text}`]);
    expect(openWindow).not.toHaveBeenCalled();
    await screen.findByText("Recorded as sent (Personal, not confirmable).");
    expect(dispatched()).toMatchObject([{ channel: "signal", contact_id: null }]);
  });

  it("puts no number in a link outside production, and says so", async () => {
    await openSheet({ ...onPhones, test_mode: true, contacts: onPhones.contacts.map((c) => ({ ...c, link_number: null })) });

    expect(screen.getByText(/TEST: the number is left out/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Open in WhatsApp" }));
    expect(openWindow.mock.calls[0][0]).toMatch(/^https:\/\/wa\.me\/\?text=/);
    await choose("Channel", "signal");
    await userEvent.click(screen.getByRole("button", { name: "Copy the message for Signal" }));
    expect(openWindow).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(dispatched().map((d) => d.channel)).toEqual(["whatsapp", "signal"]));
  });

  it("says when the message couldn't be copied", async () => {
    copy.mockRejectedValueOnce(new Error("no"));
    await openSheet();
    await choose("Channel", "signal");

    await userEvent.click(screen.getByRole("button", { name: "Copy the message and open Signal" }));

    expect(await screen.findByText(/Couldn't copy the message/)).toBeInTheDocument();
    await screen.findByText("Recorded as sent (Personal, not confirmable).");
  });

  it("counts another Channel as another send", async () => {
    await openSheet();
    await userEvent.click(screen.getByRole("button", { name: "Open in WhatsApp" }));
    await screen.findByText("Recorded as sent (Personal, not confirmable).");

    await choose("Channel", "telegram");
    await userEvent.click(screen.getByRole("button", { name: "Open in Telegram" }));

    await waitFor(() => expect(dispatched().map((d) => d.channel)).toEqual(["whatsapp", "telegram"]));
  });
});

describe("A send already made from this sheet", () => {
  const reopen = async () => userEvent.click(await screen.findByRole("link", { name: "Open in my email app" }));
  const card = { id: "a1", ceremony: null, content_type: "image/png", address: "/ceremony-assets/x/card.png", file_name: "c.png" };

  beforeEach(() => {
    preview = message;
  });

  it("keeps \"I didn't send it\" and records nothing twice after the language or the card switch changes", async () => {
    render(<InvitationSending householdId="h1" />);
    await open();
    await reopen();
    await screen.findByText("Recorded as sent (Personal, not confirmable).");

    preview = { ...message, language: "kn" };
    await userEvent.selectOptions(screen.getByLabelText("Language of this message"), "kn");
    await waitFor(() => expect(screen.getByTestId("message")).toHaveAttribute("lang", "kn"));
    expect(screen.getByRole("button", { name: "I didn't send it" })).toBeInTheDocument();

    preview = message;
    await userEvent.selectOptions(screen.getByLabelText("Language of this message"), "en");
    await waitFor(() => expect(screen.getByTestId("message")).toHaveAttribute("lang", "en"));
    preview = { ...message, send_each_ceremony_asset: true };
    await userEvent.click(screen.getByLabelText("Send each Ceremony's card separately"));
    await waitFor(() => expect(screen.getByLabelText("Send each Ceremony's card separately")).toBeChecked());
    expect(screen.getByRole("button", { name: "I didn't send it" })).toBeInTheDocument();
    await reopen(); // the same content as was sent

    expect(dispatched()).toHaveLength(1);
  });

  it("records another send when the content has changed", async () => {
    render(<InvitationSending householdId="h1" />);
    await open();
    await reopen();
    await screen.findByText("Recorded as sent (Personal, not confirmable).");

    preview = { ...message, assets: [card], send_each_ceremony_asset: true };
    await userEvent.click(screen.getByLabelText("Send each Ceremony's card separately"));
    await screen.findByTestId("cards");
    await reopen();

    await waitFor(() => expect(dispatched()).toHaveLength(2));
  });

  it("is marked Not sent when the share sheet refuses the card", async () => {
    preview = { ...onPhones, assets: [card] };
    Object.defineProperty(navigator, "userAgent", { configurable: true, value: "Mozilla/5.0 (Linux; Android 14) Mobile" });
    Object.defineProperty(navigator, "share", { configurable: true, value: vi.fn().mockRejectedValue(new DOMException("no", "DataError")) });
    Object.defineProperty(navigator, "canShare", { configurable: true, value: () => true });
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
      String(input) === card.address ? Promise.resolve(new Response("png")) : real(input, init)));
    render(<InvitationSending householdId="h1" />);
    await open();

    await userEvent.click(await screen.findByRole("button", { name: "Share the card and message" }));

    await waitFor(() => expect(posts()).toContain("/api/dispatches/d1/not-sent"));
    expect(await screen.findByText("Marked as not sent.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open in WhatsApp" })).toBeInTheDocument();
  });
});

describe("Sending one Guest their Guest Link", () => {
  const link = "https://app.example.org/g#BBBBBBBBBBBBBBBBBBBBBB";
  const theirs = {
    ...message, text: "Dear Priya,\n{household_link}\nAnil",
    contacts: [
      { id: "e1", kind: "email", value: "priya@example.org", apps: [], mailto_address: "priya@example.org", link_number: null },
      { id: "p1", kind: "phone", value: "+919845012345", apps: ["whatsapp", "signal", "telegram"], link_number: "+919845012345" },
    ],
  };
  const written = `Dear Priya,\n${link}\nAnil`;

  beforeEach(() => {
    history = { ...none, guests: [{ id: "g1", name: "Priya Testwani" }] };
    preview = theirs;
    // A computer: the earlier phone tests leave their user agent on `navigator`.
    Object.defineProperty(navigator, "userAgent", { configurable: true, value: "Mozilla/5.0 (X11; Linux x86_64)" });
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const response = await real(input, init);
      if (!String(input).includes("/invitation/compose") || init?.method !== "POST") return response;
      return new Response(JSON.stringify({ ...(preview as typeof theirs), household_link: link, text: written }));
    }));
  });

  async function start() {
    render(<InvitationSending householdId="h1" />);
    await userEvent.click(await screen.findByRole("button", { name: "Send to Priya Testwani" }));
  }
  const recorded = () => JSON.parse(calls.find((c) => c.method === "POST" && c.url.endsWith("/dispatches"))!.body);

  it("asks for that Guest's message and records the email send for them", async () => {
    await start();

    const open = await screen.findByRole("link", { name: "Open in my email app" });
    expect(open.getAttribute("href")).toMatch(/^mailto:priya@example\.org\?/);
    expect(calls.map((c) => c.url)).toContain("/api/households/h1/invitation/compose?guest_id=g1");
    expect(JSON.parse(calls.find((c) => c.method === "POST")!.body)).toEqual({ guest_id: "g1", language: "en" });

    await userEvent.click(open);
    await screen.findByText("Recorded as sent (Personal, not confirmable).");
    expect(recorded()).toMatchObject({ guest_id: "g1", channel: "email", contact_id: "e1" });
  });

  it.each([
    ["WhatsApp", "whatsapp", `https://wa.me/919845012345?text=${encodeURIComponent(written)}`],
    ["Telegram", "telegram", `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(written)}`],
  ])("opens %s with the message and records it", async (label, channel, href) => {
    await start();
    await userEvent.selectOptions(await screen.findByLabelText("Channel"), channel);
    const opened = vi.spyOn(window, "open").mockReturnValue(null);

    await userEvent.click(screen.getByRole("button", { name: `Open in ${label}` }));

    expect(opened).toHaveBeenCalledWith(href, "_blank", "noopener,noreferrer");

    await screen.findByText("Recorded as sent (Personal, not confirmable).");
    expect(recorded()).toMatchObject({ guest_id: "g1", channel, contact_id: "p1" });
  });

  it("copies the message for Signal and opens the number's chat where there is no share sheet", async () => {
    const user = userEvent.setup();
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    await start();
    await user.selectOptions(await screen.findByLabelText("Channel"), "signal");

    await user.click(screen.getByRole("button", { name: "Copy the message and open Signal" }));

    await screen.findByText("Recorded as sent (Personal, not confirmable).");
    expect(await navigator.clipboard.readText()).toBe(written);
    expect(opened).toHaveBeenCalledWith("https://signal.me/#p/+919845012345", "_blank", "noopener,noreferrer");
    expect(recorded()).toMatchObject({ channel: "signal", contact_id: "p1" });
  });

  it("warns that their earlier Guest Link will stop, and leaves out a number outside production", async () => {
    preview = { ...theirs, link_live: true, test_mode: true, contacts: [{ ...theirs.contacts[1], link_number: null }] };
    await start();

    expect(await screen.findByText(/A new message carries a new Guest Link for Priya Testwani/)).toBeInTheDocument();
    expect(posts()).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Write the message" }));
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    await userEvent.click(await screen.findByRole("button", { name: "Open in WhatsApp" }));
    expect(opened).toHaveBeenCalledWith(`https://wa.me/?text=${encodeURIComponent(written)}`, "_blank", "noopener,noreferrer");
    expect(screen.getByText(/TEST: the number is left out/)).toBeInTheDocument();
    await screen.findByText("Recorded as sent (Personal, not confirmable)."); // or it lands in the next test
  });
});

describe("A Household only some of which have been sent", () => {
  const bala = { id: "g2", name: "Bala Rao" };
  const forBala = { ...message, guest: bala, remaining: [{ guest: bala }, { guest: null }] };

  beforeEach(() => {
    history = { ...sentOne, invitation_status: { status: "some_sent", mode: "personal" } };
    preview = forBala;
  });

  const asked = () => calls.filter((c) => c.url.includes("/invitation/compose"));

  it("says who is still to send and records the send for them", async () => {
    render(<InvitationSending householdId="h1" />);
    expect(await screen.findByTestId("invitation-status")).toHaveTextContent("Some sent");

    await open();

    expect(await screen.findByRole("heading", { name: "For Bala Rao only" })).toBeInTheDocument();
    await screen.findByRole("link", { name: "Open in my email app" }); // written: the heading shows from the preview
    expect(JSON.parse(asked().at(-1)!.body)).toEqual({ language: "en", target: "g2" });
    await userEvent.click(screen.getByRole("link", { name: "Open in my email app" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.endsWith("/dispatches"))).toBe(true));
    const sent = calls.find((c) => c.method === "POST" && c.url.endsWith("/dispatches"))!;
    expect(JSON.parse(sent.body).guest_id).toBe("g2");
  });

  it("lets the sender pick another of those left, or choose to send the whole Household again", async () => {
    render(<InvitationSending householdId="h1" />);
    await open();
    await screen.findByRole("link", { name: "Open in my email app" });

    preview = { ...message, guest: null, remaining: forBala.remaining };
    await userEvent.click(screen.getByRole("button", { name: "The family's own address or number" }));
    await waitFor(() => expect(JSON.parse(asked().at(-1)!.body)).toEqual({ language: "en", target: "household" }));
    await screen.findByRole("link", { name: "Open in my email app" }); // written: the buttons are off until then

    preview = message;
    await userEvent.click(screen.getByRole("button", { name: "Send again to the whole Household instead" }));
    await waitFor(() => expect(JSON.parse(asked().at(-1)!.body)).toEqual({ language: "en", again: "true" }));
    expect(screen.queryByText(/Only those still to send/)).not.toBeInTheDocument();
  });

  it("names every tap of the sheet when it reads the message again, so a second one isn't taken for someone else's", async () => {
    preview = { ...forBala, contacts: onPhones.contacts, preferred: { channel: "email", contact_id: "c1" } };
    vi.spyOn(window, "open").mockReturnValue(null);
    render(<InvitationSending householdId="h1" />);
    await open();
    const taps = () => calls.filter((c) => c.method === "POST" && c.url.endsWith("/dispatches")).map((c) => JSON.parse(c.body).client_id);

    await userEvent.click(await screen.findByRole("link", { name: "Open in my email app" }));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Channel" }), "whatsapp");
    await userEvent.click(screen.getByRole("button", { name: "Open in WhatsApp" }));
    await waitFor(() => expect(taps()).toHaveLength(2));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Language of this message" }), "kn");

    await waitFor(() => expect(asked().at(-1)!.url).toContain("language=kn"));
    expect(new URL(asked().at(-1)!.url, "http://x").searchParams.get("after")).toBe(taps().join(","));
  });
});

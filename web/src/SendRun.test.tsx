import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SendRun } from "./SendRun";

// The Invitation Send Run screen (Spec 4.4, #217).

const address = "https://app.example.org/h#AAAAAAAAAAAAAAAAAAAAAA";
const message = {
  language: "en", preferred_language: "en", subject: "Our wedding invitation", text: "Dear Raos,\n{household_link}\nAnil",
  message_version: "0123456789ab", ceremonies: [{ id: "r", name: "Reception" }], household_link: null, link_replaced: false, link_live: false,
  contacts: [
    { id: "c1", kind: "email", value: "rao@example.org", apps: [], mailto_address: "rao@example.org", link_number: null },
    { id: "p1", kind: "phone", value: "+919845012345", apps: ["whatsapp"], mailto_address: null, link_number: null },
  ],
  preferred: { channel: "email", contact_id: "c1" }, test_mode: false, last_dispatch: null,
  assets: [], missing_cards: [], send_each_ceremony_asset: false, text_without_cards: "Dear Raos,\n{household_link}\nAnil",
};
const run = { id: "run1", paused: false, finished: false, total: 3, sent: 0, skipped: 0, number: 1, filter: { channel: null as string | null } };
const state = (item: { id: string; name: string } | null, more: object = {}, over: object = {}) => ({
  run: { ...run, ...over }, item, skipped: [], unreachable: [], just_sent: [], ...more,
});
const raos = { id: "h1", name: "Raos" };
const iyers = { id: "h2", name: "Iyers" };

let server: ReturnType<typeof state> | { run: null };
let linkLive = false;
let calls: { method: string; url: string; body: string }[] = [];

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, "", "/send-run");
  server = { run: null };
  linkLive = false;
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      calls.push({ method, url, body: String(init?.body ?? "") });
      const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });
      if (url === "/api/auth/me") return json({ id: "me" });
      if (url === "/api/send-runs/current") return json(server);
      if (url === "/api/send-runs") return json((server = state(raos)), 201);
      if (url.startsWith("/api/send-runs/run1/")) {
        const action = url.split("/").pop();
        server = action === "skip" ? state(iyers, { skipped: [raos] }, { skipped: 1, number: 2 })
          : action === "pause" ? state(raos, {}, { paused: true })
          : action === "resume" ? state(raos)
          : state(null, { unreachable: [{ id: "h9", name: "Menons", reason: "not_reachable" }] }, { finished: true, sent: 1 });
        return json(server);
      }
      if (url.endsWith("/invitation/compose")) {
        return json(method === "POST" ? { ...message, household_link: address, text: `Dear,\n${address}`, text_without_cards: `Dear,\n${address}`, link_live: linkLive } : { ...message, link_live: linkLive });
      }
      if (url.endsWith("/dispatches") && method === "POST") {
        server = state(iyers, {}, { sent: 1, number: 2 });
        return json({ id: "d1" }, 201);
      }
      if (url === "/api/dispatches/d1/not-sent") {
        server = state(raos);
        return json({});
      }
      return json({}, 404);
    }),
  );
});

const click = async (name: string | RegExp) => userEvent.click(await screen.findByRole("button", { name }));
const posted = (url: string) => calls.filter((c) => c.method === "POST" && c.url === url).map((c) => c.body);
const comeBack = async () => {
  await act(async () => {
    window.dispatchEvent(new Event("blur"));
    window.dispatchEvent(new Event("focus"));
  });
};

describe("Send Run", () => {
  it("starts with the chosen Channel and resends, warning about the Household Link", async () => {
    render(<SendRun />);
    await userEvent.selectOptions(await screen.findByLabelText("Channel"), "whatsapp");
    await userEvent.click(screen.getByLabelText("Also resend to those already sent"));
    expect(screen.getByText(/stops working/)).toBeInTheDocument();

    await click("Start the Send Run");

    // A write is hashed before it is sent, so it lands a moment after the tap.
    await waitFor(() => expect(posted("/api/send-runs").map((b) => JSON.parse(b))).toEqual([{ channel: "whatsapp", include_sent: true }]));
    expect(await screen.findByTestId("run-progress")).toHaveTextContent("1 of 3");
  });

  it("takes the status and Inviter it was asked for", async () => {
    window.history.replaceState(null, "", "/send-run?status=sent&proposer_id=u1");
    render(<SendRun />);

    await click("Start the Send Run");

    await waitFor(() => expect(posted("/api/send-runs").map((b) => JSON.parse(b))).toEqual([{ status: "sent", proposer_id: "u1" }]));
  });

  it("records a tap against the run and shows the next Household on coming back", async () => {
    server = state(raos);
    render(<SendRun />);
    const open = await screen.findByRole("link", { name: "Open in my email app" });
    await userEvent.click(open);
    expect(screen.getByRole("heading", { name: "Raos" })).toBeInTheDocument(); // not until they are back

    await comeBack();

    expect(await screen.findByRole("heading", { name: "Iyers" })).toBeInTheDocument();
    expect(screen.getByTestId("run-progress")).toHaveTextContent("2 of 3");
    expect(JSON.parse(posted("/api/households/h1/dispatches")[0]).send_run_id).toBe("run1");
    expect(screen.getByText("Recorded as sent to Raos.")).toBeInTheDocument();

    await click("I didn't send it");
    expect(posted("/api/dispatches/d1/not-sent")).toHaveLength(1);
    expect(await screen.findByRole("heading", { name: "Raos" })).toBeInTheDocument();
    await screen.findByRole("link", { name: "Open in my email app" }); // its sheet has finished loading
  });

  it("never writes a new link for a Household with a live one until asked, so Skip leaves it working", async () => {
    server = state(raos);
    linkLive = true;
    render(<SendRun />);
    expect(await screen.findByRole("button", { name: "Write the message" })).toBeInTheDocument();

    await click("Skip");

    expect(posted("/api/households/h1/invitation/compose")).toHaveLength(0);
    expect(posted("/api/send-runs/run1/skip").map((b) => JSON.parse(b))).toEqual([{ household_id: "h1" }]);
    expect(await screen.findByRole("heading", { name: "Iyers" })).toBeInTheDocument();
  });

  it("suggests the run's Channel", async () => {
    server = state(raos, {}, { filter: { channel: "whatsapp" } });
    render(<SendRun />);

    expect(await screen.findByRole("button", { name: "Open in WhatsApp" })).toBeInTheDocument();
  });

  it("pauses, resumes, finishes and lists who can't be messaged", async () => {
    server = state(raos);
    render(<SendRun />);

    await click("Pause");
    expect(await screen.findByText(/This run is paused/)).toBeInTheDocument();
    await click("Resume");
    await click("Finish");

    const list = await screen.findByRole("region", { name: "Can't be messaged" });
    expect(within(list).getByText("Menons")).toBeInTheDocument();
    expect(list).toHaveTextContent("Hand Delivery or Post/Courier");
    expect(screen.getByText("Send Run finished. 1 of 3 sent.")).toBeInTheDocument();
  });

  it("says who else sent to a Household that left the run", async () => {
    server = state(iyers, { just_sent: [{ ...raos, by: "Anil Seedwell" }] });
    render(<SendRun />);

    expect(await screen.findByText(/Just sent by Anil Seedwell: Raos/)).toBeInTheDocument();
  });

  it("keeps the sheet being written when the person's Permissions arrive late", async () => {
    server = state(raos);
    let arrive: () => void = () => undefined;
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input) !== "/api/my-access") return real(input, init);
      await new Promise<void>((release) => (arrive = release));
      return new Response(JSON.stringify({ permissions: ["manage_households"] }));
    }));
    render(<SendRun />);
    await screen.findByRole("link", { name: "Open in my email app" });
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Channel" }), "whatsapp");
    const composed = () => calls.filter((c) => c.url.includes("/invitation/compose")).length;
    const before = composed();

    await act(async () => arrive());

    expect(screen.getByRole("combobox", { name: "Channel" })).toHaveValue("whatsapp");
    expect(screen.getByRole("button", { name: "Open in WhatsApp" })).toBeInTheDocument();
    expect(composed()).toBe(before);
  });

  it("says the run is finished when it was finished elsewhere", async () => {
    server = state(raos);
    render(<SendRun />);
    await userEvent.click(await screen.findByRole("link", { name: "Open in my email app" }));
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
      String(input) === "/api/send-runs/current" ? Promise.resolve(new Response(JSON.stringify({ run: null }))) : real(input, init)));

    await comeBack();

    expect(await screen.findByText(/This Send Run is finished/)).toBeInTheDocument();
    expect(screen.queryByText(/Couldn't reach the run/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start another run" })).toBeInTheDocument();
  });

  it("says the run is finished when an action finds it finished", async () => {
    server = state(raos);
    render(<SendRun />);
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
      String(input).endsWith("/skip") ? Promise.resolve(new Response(JSON.stringify({ error: "run_finished" }), { status: 409 })) : real(input, init)));

    await click("Skip");

    expect(await screen.findByText(/This Send Run is finished/)).toBeInTheDocument();
    expect(screen.queryByText(/Couldn't reach the run/)).not.toBeInTheDocument();
  });

  it("stays on the Household whose card the share sheet refused, even if the sender has been away", async () => {
    const card = { id: "a1", ceremony: null, content_type: "image/png", address: "/ceremony-assets/x/card.png", file_name: "c.png" };
    server = state(raos, {}, { filter: { channel: "whatsapp" } });
    let fail: (reason: unknown) => void = () => undefined;
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (Linux; Android 14) Mobile");
    Object.defineProperty(navigator, "share", { configurable: true, value: () => new Promise((_, reject) => (fail = reject)) });
    Object.defineProperty(navigator, "canShare", { configurable: true, value: () => true });
    const real = fetch;
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input) === card.address) return new Response("png");
      const response = await real(input, init);
      return String(input).endsWith("/invitation/compose") ? new Response(JSON.stringify({ ...(await response.json()), assets: [card] })) : response;
    }));
    render(<SendRun />);
    await click("Share the card and message");
    await comeBack(); // the run has moved on: the tap is recorded
    expect(await screen.findByRole("heading", { name: "Iyers" })).toBeInTheDocument();

    await act(async () => fail(new DOMException("no", "DataError")));

    expect(await screen.findByRole("heading", { name: "Raos" })).toBeInTheDocument();
    expect(posted("/api/dispatches/d1/not-sent")).toHaveLength(1);
    expect(screen.queryByText("Recorded as sent to Raos.")).not.toBeInTheDocument();
  });
});

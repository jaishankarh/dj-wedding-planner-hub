import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SendVia, type Sending } from "./SendVia";

// Ceremony Assets in a Personal send (Spec 4.4, #216): attached through the phone's share sheet, or linked.

const card = { id: "a1", ceremony: null, content_type: "image/png", address: "/ceremony-assets/x/card.png", file_name: "invitation-card-1.png" };
const sending: Sending = {
  contacts: [{ id: "p1", kind: "phone", value: "+919845012345", apps: ["whatsapp"], mailto_address: null, link_number: "+919845012345" }],
  preferred: { channel: "whatsapp", contact_id: "p1" }, subject: "Invitation", language: "en", testMode: false, link: "https://x/h#t",
  text: "Hello\n/ceremony-assets/x/card.png", bareText: "Hello", cards: [card], missingCards: [],
};

const share = vi.fn<(data: ShareData) => Promise<void>>();
const canShare = vi.fn<(data: ShareData) => boolean>();
const written: string[] = [];
const onSend = vi.fn();
const onPhone = (yes: boolean) => vi.spyOn(navigator, "userAgent", "get").mockReturnValue(yes ? "Mozilla/5.0 (Linux; Android 14)" : "Mozilla/5.0 (X11; Linux)");
const served = (ok: boolean) => vi.stubGlobal("fetch", vi.fn(async () => new Response("png", { status: ok ? 200 : 404 })));
const show = (over: Partial<Sending> = {}) => render(<SendVia {...sending} {...over} onChoose={() => {}} onSend={onSend} />);

beforeEach(() => {
  share.mockReset().mockResolvedValue();
  canShare.mockReset().mockReturnValue(true);
  onSend.mockReset();
  written.length = 0;
  Object.defineProperty(navigator, "share", { configurable: true, value: share });
  Object.defineProperty(navigator, "canShare", { configurable: true, value: canShare });
  vi.spyOn(window, "open").mockReturnValue(null);
  served(true);
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function user() {
  const actions = userEvent.setup();
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => void written.push(text) } });
  return actions;
}

describe("a card with the message", () => {
  it("is attached through the share sheet with the text, which is also copied, and recorded as attached", async () => {
    onPhone(true);
    const actions = await user();
    show();

    await actions.click(await screen.findByRole("button", { name: "Share the card and message" }));

    const [data] = share.mock.calls[0];
    expect(data.text).toBe("Hello");
    expect(data.files!.map((f) => [f.name, f.type])).toEqual([["invitation-card-1.png", "image/png"]]);
    expect(written).toEqual(["Hello"]);
    await waitFor(() => expect(onSend).toHaveBeenCalledWith("whatsapp", "p1", [{ id: "a1", how: "attached" }]));
  });

  it.each([
    ["on a computer", () => onPhone(false)],
    ["when the phone can't share files", () => { onPhone(true); canShare.mockReturnValue(false); }],
    ["when the file can't be fetched", () => { onPhone(true); served(false); }],
  ])("is a link %s", async (_name, arrange) => {
    arrange();
    const actions = await user();
    show();

    await actions.click(await screen.findByRole("button", { name: "Open in WhatsApp" }));

    expect(share).not.toHaveBeenCalled();
    expect(screen.getByTestId("message")).toHaveTextContent("/ceremony-assets/x/card.png");
    expect(onSend).toHaveBeenCalledWith("whatsapp", "p1", [{ id: "a1", how: "linked" }]);
  });

  it("falls back to the link when sharing fails, recording nothing until the link is sent", async () => {
    onPhone(true);
    share.mockRejectedValue(new DOMException("no", "NotAllowedError"));
    const actions = await user();
    show();

    await actions.click(await screen.findByRole("button", { name: "Share the card and message" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't attach the card");
    expect(onSend).not.toHaveBeenCalled();
    await actions.click(screen.getByRole("button", { name: "Open in WhatsApp" }));
    expect(onSend).toHaveBeenCalledWith("whatsapp", "p1", [{ id: "a1", how: "linked" }]);
  });

  it("is recorded as for any app opened when the share sheet is closed", async () => {
    onPhone(true);
    share.mockRejectedValue(new DOMException("closed", "AbortError"));
    const actions = await user();
    show();

    await actions.click(await screen.findByRole("button", { name: "Share the card and message" }));

    await waitFor(() => expect(onSend).toHaveBeenCalledWith("whatsapp", "p1", [{ id: "a1", how: "attached" }]));
  });

  it("says when a Ceremony has no card", () => {
    onPhone(false);
    show({ cards: [], missingCards: ["Haldi"], text: "Hello" });

    expect(screen.getByText("No card is set for Haldi, so only the message and link go.")).toBeInTheDocument();
  });
});

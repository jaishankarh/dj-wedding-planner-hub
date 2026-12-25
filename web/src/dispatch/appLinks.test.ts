import { describe, expect, it } from "vitest";
import { signalLink, telegramLink, whatsappLink } from "./chatLinks";

// Opening the sender's own messaging app with the message (ADR-011).

const words = "ನಮಸ್ಕಾರ & வணக்கம்\nनमस्ते";
const encoded = encodeURIComponent(words);

describe("messaging app links", () => {
  it("opens WhatsApp on the number's digits, or on the chat picker without a number", () => {
    expect(whatsappLink("+919845012345", words)).toBe(`https://wa.me/919845012345?text=${encoded}`);
    expect(whatsappLink(null, words)).toBe(`https://wa.me/?text=${encoded}`);
  });

  it("opens Telegram's share screen with the link and the message", () => {
    expect(telegramLink("https://a.example/g#T", words)).toBe(`https://t.me/share/url?url=https%3A%2F%2Fa.example%2Fg%23T&text=${encoded}`);
  });

  it("opens Signal on the number, which takes no text", () => {
    expect(signalLink("+919845012345")).toBe("https://signal.me/#p/+919845012345");
    expect(signalLink(null)).toBeNull();
  });
});

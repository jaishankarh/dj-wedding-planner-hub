import { describe, expect, it } from "vitest";
import { signalLink, telegramLink, whatsappLink } from "./chatLinks";

const link = "https://app.example.org/h#AbC_-123";

describe("whatsappLink", () => {
  it("opens the chat of an E.164 number as bare digits, with the message", () => {
    expect(whatsappLink("+919845012345", "Dear Raos,\r\n\nJoin us & more?")).toBe(
      "https://wa.me/919845012345?text=Dear%20Raos%2C%0A%0AJoin%20us%20%26%20more%3F",
    );
  });

  it("leaves the number out, so the sender picks the chat", () => {
    expect(whatsappLink(null, "Hi")).toBe("https://wa.me/?text=Hi");
  });

  it("encodes Kannada, Tamil and Hindi as UTF-8", () => {
    expect(whatsappLink(null, "ನಮ")).toBe("https://wa.me/?text=%E0%B2%A8%E0%B2%AE");
    expect(whatsappLink(null, "வா")).toBe("https://wa.me/?text=%E0%AE%B5%E0%AE%BE");
    expect(whatsappLink(null, "नम")).toBe("https://wa.me/?text=%E0%A4%A8%E0%A4%AE");
  });
});

describe("telegramLink", () => {
  it("shares the Household Link and the message; the sender picks the chat", () => {
    expect(telegramLink(link, "Dear Raos,\nनम")).toBe(
      "https://t.me/share/url?url=https%3A%2F%2Fapp.example.org%2Fh%23AbC_-123&text=Dear%20Raos%2C%0A%E0%A4%A8%E0%A4%AE",
    );
  });

  it("encodes Kannada and Tamil as UTF-8", () => {
    expect(telegramLink("u", "ನಮ வா")).toBe("https://t.me/share/url?url=u&text=%E0%B2%A8%E0%B2%AE%20%E0%AE%B5%E0%AE%BE");
  });
});

describe("signalLink", () => {
  it("opens Signal on the E.164 number, keeping the +", () => {
    expect(signalLink("+919845012345")).toBe("https://signal.me/#p/+919845012345");
    expect(signalLink("+91 98450-12345")).toBe("https://signal.me/#p/+919845012345");
  });

  it("is nothing without a number: Signal has no link that only picks a chat", () => {
    expect(signalLink(null)).toBeNull();
  });
});

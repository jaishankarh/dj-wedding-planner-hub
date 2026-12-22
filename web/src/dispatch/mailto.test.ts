import { describe, expect, it } from "vitest";
import { mailtoLink } from "./mailto";

describe("mailtoLink", () => {
  it("fills in the address, subject and message, with line breaks as CRLF", () => {
    expect(mailtoLink("rao+1@example.org", "Our invitation", "Dear Raos,\n\nJoin us & more?")).toBe(
      "mailto:rao%2B1@example.org?subject=Our%20invitation&body=Dear%20Raos%2C%0D%0A%0D%0AJoin%20us%20%26%20more%3F",
    );
  });

  it("encodes Kannada, Tamil and Hindi as UTF-8", () => {
    expect(mailtoLink(null, "ಮದುವೆ", "")).toBe("mailto:?subject=%E0%B2%AE%E0%B2%A6%E0%B3%81%E0%B2%B5%E0%B3%86&body=");
    expect(mailtoLink(null, "திருமணம்", "")).toBe(
      "mailto:?subject=%E0%AE%A4%E0%AE%BF%E0%AE%B0%E0%AF%81%E0%AE%AE%E0%AE%A3%E0%AE%AE%E0%AF%8D&body=",
    );
    expect(mailtoLink(null, "", "शादी")).toBe("mailto:?subject=&body=%E0%A4%B6%E0%A4%BE%E0%A4%A6%E0%A5%80");
  });

  it("leaves the address empty when none may be used", () => {
    expect(mailtoLink(null, "S", "B")).toBe("mailto:?subject=S&body=B");
  });
});

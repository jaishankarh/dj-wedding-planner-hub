import { describe, expect, it } from "vitest";
import { MAX_UPLOAD_BYTES, TOO_LARGE_TEXT, tooLarge } from "./uploads";

describe("the shared upload cap (ADR-033)", () => {
  it("is 4 MiB, and a file is too large only above it", () => {
    expect(MAX_UPLOAD_BYTES).toBe(4 * 1024 * 1024);
    expect(tooLarge({ size: MAX_UPLOAD_BYTES })).toBe(false);
    expect(tooLarge({ size: MAX_UPLOAD_BYTES + 1 })).toBe(true);
  });

  it("explains what to do instead, without naming a file", () => {
    expect(TOO_LARGE_TEXT).toContain("4 MB");
    expect(TOO_LARGE_TEXT).toContain("External Link");
  });
});

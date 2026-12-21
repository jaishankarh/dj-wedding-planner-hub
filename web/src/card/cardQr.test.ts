import jsQR from "jsqr";
import { describe, expect, it } from "vitest";
import { cardAddress, printedAddress, qrModules, qrSvg, QUIET_ZONE } from "./cardQr";

// Spec 5.1 (#280): the Card QR artwork. The test decodes the generated SVG, as a phone would read
// the printed card, and must get exactly the configured `/card` address.

/** Rasterises our SVG (one path of 1x1 squares, in modules) and decodes it with jsQR. */
function decodeSvg(svg: string): string | null {
  const size = Number(/viewBox="0 0 (\d+) \1"/.exec(svg)![1]);
  const dark = new Set<string>();
  const d = /<path d="([^"]*)"/.exec(svg)![1];
  for (const [, x, y] of d.matchAll(/M(\d+) (\d+)h1v1h-1z/g)) dark.add(`${x},${y}`);
  const scale = 6;
  const width = size * scale;
  const pixels = new Uint8ClampedArray(width * width * 4);
  for (let py = 0; py < width; py++)
    for (let px = 0; px < width; px++) {
      const on = dark.has(`${Math.floor(px / scale)},${Math.floor(py / scale)}`);
      const i = (py * width + px) * 4;
      pixels.set(on ? [0, 0, 0, 255] : [255, 255, 255, 255], i);
    }
  return jsQR(pixels, width, width)?.data ?? null;
}

describe("the Card QR address", () => {
  it("is the app's own origin plus /card", () => {
    expect(cardAddress("https://thedjwedding.com")).toBe("https://thedjwedding.com/card");
    expect(cardAddress("https://staging.thedjwedding.com/")).toBe("https://staging.thedjwedding.com/card");
  });

  it("prints without the scheme, so it is short and typeable", () => {
    expect(printedAddress("https://thedjwedding.com")).toBe("thedjwedding.com/card");
    expect(printedAddress("http://127.0.0.1:5173")).toBe("127.0.0.1:5173/card");
  });
});

describe("the Card QR SVG", () => {
  it("decodes to exactly the configured /card address", () => {
    const address = cardAddress("https://thedjwedding.com");
    expect(decodeSvg(qrSvg(address))).toBe(address);
  });

  it("decodes for a staging origin too", () => {
    const address = cardAddress("https://staging.thedjwedding.com");
    expect(decodeSvg(qrSvg(address))).toBe(address);
  });

  it("includes the quiet zone: a white border four modules wide", () => {
    const modules = qrModules("https://thedjwedding.com/card");
    const svg = qrSvg("https://thedjwedding.com/card");
    expect(QUIET_ZONE).toBe(4);
    expect(svg).toContain(`viewBox="0 0 ${modules.length + 8} ${modules.length + 8}"`);
    const coordinates = [...svg.matchAll(/M(\d+) (\d+)h1/g)].flatMap(([, x, y]) => [Number(x), Number(y)]);
    expect(Math.min(...coordinates)).toBe(4);
    expect(Math.max(...coordinates)).toBe(modules.length + 3);
    expect(svg).toContain('fill="#fff"');
  });

  it("uses error correction level M", () => {
    // Version 2-M holds at most 26 bytes; version 2-L holds 32. A 27-byte address therefore needs
    // version 3 (29 modules) at level M, but would fit version 2 (25 modules) at level L.
    expect(qrModules("https://example.org/card/xy")).toHaveLength(29);
  });
});

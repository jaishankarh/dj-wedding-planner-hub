import qrcode from "qrcode-generator";

// The Card QR artwork (Spec 5.1, #280): the one QR code printed on every wedding card. It is drawn
// here in the browser with a pinned library (qrcode-generator, exact version in package.json);
// no third-party QR service ever sees the address. Error correction level M; a four-module quiet
// zone (the white border scanners need) is part of the artwork, so the designer can't crop it off.

export const QUIET_ZONE = 4;
export const PNG_SIZE = 1200;

/** What the code encodes: the app's own origin plus `/card`. */
export function cardAddress(origin: string): string {
  return `${origin.replace(/\/+$/, "")}/card`;
}

/** What is printed under the code: the same address without the scheme, short enough to type. */
export function printedAddress(origin: string): string {
  return cardAddress(origin).replace(/^https?:\/\//, "");
}

/** The code's modules, row by row (true = dark), at error correction level M. */
export function qrModules(text: string): boolean[][] {
  const code = qrcode(0, "M");
  code.addData(text, "Byte");
  code.make();
  const count = code.getModuleCount();
  return Array.from({ length: count }, (_, row) => Array.from({ length: count }, (_, col) => code.isDark(row, col)));
}

/** The artwork as an SVG document, measured in modules: a white square, then one path of dark modules. */
export function qrSvg(text: string): string {
  const modules = qrModules(text);
  const size = modules.length + 2 * QUIET_ZONE;
  let d = "";
  modules.forEach((row, y) =>
    row.forEach((dark, x) => {
      if (dark) d += `M${x + QUIET_ZONE} ${y + QUIET_ZONE}h1v1h-1z`;
    }),
  );
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" width="${size * 10}" height="${size * 10}" shape-rendering="crispEdges">` +
    `<rect width="${size}" height="${size}" fill="#fff"/><path d="${d}" fill="#000"/></svg>`
  );
}

/** Draws the artwork onto a canvas `PNG_SIZE` pixels square (the quiet zone included). */
export function drawPng(canvas: HTMLCanvasElement, text: string, pixels = PNG_SIZE): void {
  const modules = qrModules(text);
  const size = modules.length + 2 * QUIET_ZONE;
  canvas.width = pixels;
  canvas.height = pixels;
  const context = canvas.getContext("2d");
  if (!context) return;
  context.fillStyle = "#fff";
  context.fillRect(0, 0, pixels, pixels);
  context.fillStyle = "#000";
  const cell = pixels / size;
  modules.forEach((row, y) =>
    row.forEach((dark, x) => {
      // Whole-pixel edges so neighbouring modules meet without hairline gaps.
      if (!dark) return;
      const left = Math.round((x + QUIET_ZONE) * cell);
      const top = Math.round((y + QUIET_ZONE) * cell);
      context.fillRect(left, top, Math.round((x + QUIET_ZONE + 1) * cell) - left, Math.round((y + QUIET_ZONE + 1) * cell) - top);
    }),
  );
}

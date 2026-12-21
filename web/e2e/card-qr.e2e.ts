import { readFileSync } from "node:fs";
import { expect, test } from "./fixtures";
import { signIn, signInAsSeed } from "./helpers";

// Spec 5.1 (#280): Setup -> Card QR, the artwork for the card designer.

test("the Card QR section shows the address and downloads the SVG and a 1200 px PNG", async ({ page, baseURL }) => {
  await signIn(page, "/card-qr");
  const printed = `${new URL(baseURL!).host}/card`;

  await expect(page.getByTestId("card-qr-address")).toHaveText(printed);
  await expect(page.getByRole("img", { name: `QR code for ${printed}` })).toBeVisible();
  await expect(page.getByTestId("card-qr-test-mark")).toContainText("TEST"); // dev is not production

  const [png] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download PNG" }).click()]);
  expect(png.suggestedFilename()).toBe("card-qr.png");
  const bytes = readFileSync((await png.path())!);
  expect(bytes.subarray(1, 4).toString("ascii")).toBe("PNG");
  expect([bytes.readUInt32BE(16), bytes.readUInt32BE(20)]).toEqual([1200, 1200]); // IHDR width and height

  const [svg] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download SVG" }).click()]);
  expect(svg.suggestedFilename()).toBe("card-qr.svg");
  expect(readFileSync((await svg.path())!, "utf8")).toMatch(/^<svg xmlns="http:\/\/www.w3.org\/2000\/svg"/);
});

test("an Inviter without Manage Setup is told they don't have permission", async ({ page }) => {
  await signInAsSeed(page, "inviter-1", "/card-qr");

  await expect(page.getByText(/You don't have permission to do this/)).toBeVisible();
  await expect(page.getByTestId("card-qr-address")).toHaveCount(0);
});

import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// Sending progress (Spec 4.4, #218): a count opens exactly that many Households.

test("a Sending progress count opens the Households it counts", async ({ page }) => {
  await signIn(page, "/sending-progress");
  const count = page.getByRole("region", { name: "All Households" }).getByRole("link", { name: /^Not sent: \d+$/ });
  const total = Number((await count.getAttribute("aria-label"))!.split(": ")[1]);

  await count.click();

  await expect(page.getByRole("heading", { level: 1, name: "Not sent" })).toBeVisible();
  await expect(page.getByText(total === 1 ? "1 Household" : `${total} Households`, { exact: true })).toBeVisible();
  await expect(page.getByRole("list", { name: "Households" }).getByRole("listitem")).toHaveCount(Math.min(total, 50));
});

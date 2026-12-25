import { expect, test } from "@playwright/test";
import { signInAsSeed } from "./helpers";

// Spec 4.3 (#199): an Inviter records what a family said on the phone, then sees it in the summary.
// The 10th seed Household's Circle belongs to `inviter-2` (seed_rsvps.py leaves it partly answered).
const PARTLY = "8e75bea7-19a0-5de3-bdec-226a21e66b72";

test("an Inviter records attendance for a Household in their Circle and sees it in the RSVP summary", async ({ page }) => {
  await signInAsSeed(page, "inviter-2", `/circle/${PARTLY}`);
  const panel = page.getByRole("region", { name: "RSVP" });
  await panel.getByRole("button", { name: "Record attendance" }).click();
  await panel.getByLabel("How did you hear?").selectOption("message");

  // Whatever is saved now, this flips it, so the test runs again against the same database.
  const row = panel.getByRole("group").first();
  const attending = row.getByRole("button", { name: "Attending", exact: true });
  const answer = (await attending.getAttribute("aria-pressed")) === "true" ? "Not attending" : "Attending";
  await row.getByRole("button", { name: answer, exact: true }).click();
  await panel.getByRole("button", { name: "Save attendance" }).click();

  await expect(row).toContainText(answer);
  await expect(row).toContainText("By message");

  await page.goto("/rsvp");
  await expect(page.getByTestId("summary-household").filter({ hasText: "Chandran family, Coimbatore" }).first()).toBeVisible();
});

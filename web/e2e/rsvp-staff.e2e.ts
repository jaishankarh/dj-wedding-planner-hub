import { expect, test } from "@playwright/test";
import { signIn, signInAsSeed } from "./helpers";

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

test("an override made while someone is recording is left alone, and their other choices are saved", async ({ page, browser }) => {
  const boss = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signIn(boss, `/households/${PARTLY}`);
  const theirs = boss.getByRole("region", { name: "RSVP" }).getByRole("group").last();
  const lift = async () => {
    await theirs.getByRole("button", { name: /^Override / }).click();
    await theirs.getByRole("button", { name: "Lift override" }).click();
  };
  await theirs.getByRole("button", { name: /^Override / }).click();
  if (await theirs.getByRole("button", { name: "Lift override" }).isVisible()) {
    await theirs.getByRole("button", { name: "Lift override" }).click(); // left over from an earlier run
    await theirs.getByRole("button", { name: /^Override / }).click();
  }
  await theirs.getByRole("button", { name: "Cancel" }).click();

  await signInAsSeed(page, "inviter-2", `/circle/${PARTLY}`);
  const panel = page.getByRole("region", { name: "RSVP" });
  await panel.getByRole("button", { name: "Record attendance" }).click();
  await panel.getByLabel("How did you hear?").selectOption("phone");
  const other = panel.getByRole("group").first();
  const overridden = panel.getByRole("group").last();
  // Choose whatever isn't saved now for both, so each is a change.
  const flip = async (row: typeof other) => {
    const attending = row.getByRole("button", { name: "Attending", exact: true });
    const answer = (await attending.getAttribute("aria-pressed")) === "true" ? "Not attending" : "Attending";
    await row.getByRole("button", { name: answer, exact: true }).click();
    return answer;
  };
  const otherAnswer = await flip(other);
  const mine = await flip(overridden);

  // Meanwhile the Super Admin sets the opposite of what the Inviter chose.
  await theirs.getByRole("button", { name: /^Override / }).click();
  await theirs.getByRole("button", { name: `Set as ${mine === "Attending" ? "Not attending" : "Attending"}` }).click();
  await expect(theirs.getByTestId("override-marker")).toBeVisible();

  await panel.getByRole("button", { name: "Save attendance" }).click();

  await expect(panel.getByRole("alert")).toContainText("Not saved, because the Super Admin set it");
  await expect(other).toContainText(otherAnswer);
  await expect(overridden.getByTestId("override-marker")).toBeVisible();
  await lift();
});

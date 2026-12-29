import { expect, test } from "./fixtures";
import type { Page } from "@playwright/test";
import { signIn } from "./helpers";

const INVITER_EMAIL = "inviter-3@seed.invalid"; // a seeded Inviter (api/src/wedding_api/seed_data.py)

/** Signs `page` in as the seeded Inviter through the real flow (the code comes from the dev outbox). */
async function signInAsInviter(page: Page) {
  const mine = async () => {
    const body = (await (await page.request.get("/api/dev/outbox.json")).json()) as { messages: { to: string[]; text: string }[] };
    return body.messages.filter((m) => m.to.includes(INVITER_EMAIL));
  };
  await page.goto("/sign-in");
  const before = (await mine()).length;
  await page.getByLabel("Your email").fill(INVITER_EMAIL);
  await page.getByRole("button", { name: "Send code" }).click();
  await expect.poll(async () => (await mine()).length).toBeGreaterThan(before);
  const messages = await mine();
  await page.getByLabel("6-digit code").fill(messages[messages.length - 1].text.match(/\b(\d{6})\b/)![1]);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/sign-in/);
}

// Inviters hold Enter RSVPs from the start (ADR-022), so the Super Admin first takes the Role out of the
// default, and puts it back afterwards for the other tests (one database, one worker).
async function inviterDefault(page: Page, holds: boolean) {
  await page.goto("/rsvp-access");
  const box = page.getByRole("group", { name: "Holds it by default" }).getByRole("checkbox", { name: "Inviter" });
  await expect(box).toBeChecked({ checked: !holds });
  await box.click();
  await expect(box).toBeChecked({ checked: holds });
}

test.beforeEach(async ({ page }) => {
  await signIn(page, "/rsvp-access");
  await inviterDefault(page, false);
});

test.afterEach(async ({ page }) => {
  await inviterDefault(page, true);
});

test("an Inviter asks for Enter RSVPs, the Super Admin approves, then takes it away again", async ({ page, browser }) => {
  const inviter = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsInviter(inviter);
  await inviter.goto("/my-access");
  await inviter.getByLabel("Why do you need it?").fill("I phone the Bride's Side elders");
  await inviter.getByRole("button", { name: /^Ask (again|for Enter RSVPs)$/ }).click();
  await expect(inviter.getByTestId("rsvp-status")).toHaveText("Requested");

  await page.goto("/rsvp-access");
  const waiting = page.getByTestId("waiting").filter({ hasText: "Rohan Makebelieve" });
  await expect(waiting).toContainText("I phone the Bride's Side elders");
  await page.getByRole("button", { name: "Approve Rohan Makebelieve" }).click();
  await expect(page.getByRole("status")).toContainText("Approved Rohan Makebelieve");

  await inviter.reload();
  await expect(inviter.getByTestId("rsvp-status")).toHaveText("Approved");
  await expect(inviter.getByTestId("held").filter({ hasText: "Record attendance, ages and Health Notes" })).toContainText("From a request");

  await page.getByRole("button", { name: "Revoke from Rohan Makebelieve" }).click();
  await page.getByRole("button", { name: "Confirm revoke" }).click();
  await expect(page.getByRole("status")).toContainText("Took Enter RSVPs from Rohan Makebelieve");
  await inviter.reload();
  await expect(inviter.getByLabel("Why do you need it?")).toBeVisible(); // may ask again
});

test("the Super Admin declines with a note and the requester sees it", async ({ page, browser }) => {
  const inviter = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsInviter(inviter);
  await inviter.goto("/my-access");
  await inviter.getByLabel("Why do you need it?").fill("Second try");
  await inviter.getByRole("button", { name: /^Ask (again|for Enter RSVPs)$/ }).click();
  await expect(inviter.getByTestId("rsvp-status")).toHaveText("Requested"); // saved, so the next page reads it

  await page.goto("/rsvp-access");
  await page.getByLabel("Note for Rohan Makebelieve (optional)").fill("Not before the invitations go out");
  await page.getByRole("button", { name: "Decline Rohan Makebelieve" }).click();
  await expect(page.getByRole("status")).toContainText("Declined Rohan Makebelieve");

  await inviter.reload();
  await expect(inviter.getByTestId("rsvp-status")).toHaveText("Declined");
  await expect(inviter.getByTestId("rsvp-request")).toContainText("Not before the invitations go out");
  await expect(inviter.getByRole("button", { name: "Ask again" })).toBeVisible();
});

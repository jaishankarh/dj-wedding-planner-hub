import { expect, type Page } from "@playwright/test";

/** The fixed, invented dev Super Admin from the seed (api/src/wedding_api/seed_data.py). */
export const SEED_STAFF = { name: "Meera Seedwell", email: "meera.seedwell@seed.invalid" };

type Outbox = { messages: { to: string[]; text: string }[] };

async function outbox(page: Page): Promise<Outbox["messages"]> {
  const body = (await (await page.request.get("/api/dev/outbox.json")).json()) as Outbox;
  return body.messages.filter((m) => m.to.includes(SEED_STAFF.email));
}

/** Types the email, waits for the new code in the dev outbox and returns its 6 digits. */
export async function askForCode(page: Page): Promise<string> {
  const before = (await outbox(page)).length;
  await page.getByLabel("Your email").fill(SEED_STAFF.email);
  await page.getByRole("button", { name: "Send code" }).click();
  await expect(page.getByLabel("6-digit code")).toBeVisible();
  await expect.poll(async () => (await outbox(page)).length).toBeGreaterThan(before);
  const messages = await outbox(page);
  return messages[messages.length - 1].text.match(/\b(\d{6})\b/)![1];
}

/** Signs in through the real flow (no backdoor): the code comes from the fake outbox. */
export async function signIn(page: Page, next?: string) {
  await page.goto(next ? `/sign-in?next=${encodeURIComponent(next)}` : "/sign-in");
  const code = await askForCode(page);
  await page.getByLabel("6-digit code").fill(code);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/sign-in/);
}

/** Signs `page` in as another seeded staff person by roster key (`admin-1`, `inviter-1`, ...), through the real flow. */
export async function signInAsSeed(page: Page, key: string, next?: string) {
  const email = `${key}@seed.invalid`;
  const mine = async () => {
    const body = (await (await page.request.get("/api/dev/outbox.json")).json()) as Outbox;
    return body.messages.filter((m) => m.to.includes(email));
  };
  await page.goto(next ? `/sign-in?next=${encodeURIComponent(next)}` : "/sign-in");
  const before = (await mine()).length;
  await page.getByLabel("Your email").fill(email);
  await page.getByRole("button", { name: "Send code" }).click();
  await expect.poll(async () => (await mine()).length).toBeGreaterThan(before);
  const messages = await mine();
  await page.getByLabel("6-digit code").fill(messages[messages.length - 1].text.match(/\b(\d{6})\b/)![1]);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/sign-in/);
}

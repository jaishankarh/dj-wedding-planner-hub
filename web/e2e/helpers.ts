import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, type Browser, type Page } from "@playwright/test";
import type { Route } from "./routes";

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

/**
 * A fresh Magic Link token for a seed Household (or one of its Guests), from
 * `wedding-ops issue-link` against the dev database (dev only; it reissues, so the
 * previous link of that Household or Guest stops working). Returns the token only.
 */
export function issueLink(household: string, guest?: string): string {
  const args = ["--household", household, ...(guest ? ["--guest", guest] : [])].map((a) => `'${a}'`).join(" ");
  const out = execFileSync("bash", ["-c", `source ../scripts/dev/common.sh && "$UV" run --frozen --project "$REPO/api" wedding-ops issue-link ${args}`], {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "ignore"],
  });
  const report = JSON.parse(out.trim().split("\n").pop()!) as { link: string };
  return report.link.split("#")[1];
}

const ANDROID_PHONE =
  "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36";

/**
 * Opens a named route of routes.ts as the screenshots and the policy test both need it: signed in,
 * with other devices, a faked environment, an issued Magic Link, buttons pressed or a thrown
 * error, as the route says.
 */
export async function openRoute(page: Page, browser: Browser, route: Route) {
  const { path, signedIn, as, otherDevices = 0, environment, click = [], select = [], fillFirst = [], fill = [], thenClick = [], link, fail = false, upload, pickFile, gmail } =
    typeof route === "string" ? { path: route } as Exclude<Route, string> : route;
  for (let n = 0; n < otherDevices; n++) {
    const phone = await browser.newContext({ userAgent: ANDROID_PHONE });
    await signIn(await phone.newPage());
    await phone.close();
  }
  if (signedIn) await (as ? signInAsSeed(page, as) : signIn(page));
  if (gmail) await putGmailIn(page, gmail);
  if (environment)
    await page.route("**/config.json", (r) => r.fulfill({ json: { environment, release: "0123456789abcdef0123456789abcdef01234567", apiBase: "/api" } }));
  await page.goto(link ? `${path}#${issueLink(link.household, link.guest)}` : path);
  if (upload) await page.locator('input[type="file"]').setInputFiles({ name: upload.name, mimeType: upload.mimeType, buffer: Buffer.from(upload.text) });
  for (const [field, text] of fillFirst) await page.getByLabel(field).first().fill(text);
  for (const text of click) {
    // A checkbox of that exact label (Health Note consent and conditions) is ticked; anything else named is pressed.
    const target = page.getByRole("button", { name: text }).or(page.getByRole("tab", { name: text })).or(page.getByRole("checkbox", { name: text, exact: true })).or(page.locator("summary", { hasText: text })).first();
    await target.waitFor();
    if ((await target.getAttribute("type")) === "checkbox") await target.check();
    else await target.click();
  }
  for (const [field, value] of select) await page.getByLabel(field).first().selectOption(value);
  for (const [label, value] of fill) await page.getByLabel(label, { exact: true }).fill(value);
  for (const text of thenClick) await page.getByRole("button", { name: text, exact: true }).first().click();
  if (pickFile) {
    const buffer = pickFile.file ? readFileSync(join(process.cwd(), "e2e", "fixtures", pickFile.file)) : Buffer.from(pickFile.text ?? "");
    await page.getByLabel(pickFile.label).setInputFiles({ name: pickFile.name, mimeType: pickFile.file ? "application/octet-stream" : "text/csv", buffer });
    await expect(page.getByTestId(pickFile.expect ?? "summary")).toBeVisible();
    for (const text of pickFile.then ?? []) await page.getByRole("button", { name: text }).first().click();
  }
  await page.waitForLoadState("networkidle", { timeout: 5000 }).catch(() => undefined); // the dev server keeps a socket open
  if (fail) {
    await page.evaluate(() => setTimeout(() => { throw new Error("screenshot"); }));
    await expect(page.getByTestId("reference")).toBeVisible();
  }
}

/**
 * Puts the Gmail account in a state through the real Connect flow against the fake Google (dev only), for
 * the signed-in Super Admin: Disconnect first so every state starts the same, then Connect (Google approves
 * at once and the browser is sent back with the code), and for a refused grant choose Gmail, have Google
 * revoke the grant and let the next sign-in code find out.
 */
export async function putGmailIn(page: Page, state: "not_connected" | "connected" | "chosen" | "grant_refused") {
  const api = page.request;
  expect((await api.delete("/api/settings/sending-account/gmail")).ok()).toBeTruthy();
  if (state === "not_connected") return;
  const started = await api.post("/api/settings/sending-account/gmail/connect", { data: { address: "wedding.dev@gmail.invalid" } });
  expect(started.ok()).toBeTruthy();
  await api.get(((await started.json()) as { authorization_url: string }).authorization_url); // consent, then the return
  if (state === "connected") return;
  expect((await api.put("/api/settings/sending-account", { data: { account: "gmail" } })).ok()).toBeTruthy();
  if (state === "chosen") return;
  await api.post("/api/dev/google/revoke");
  await api.post("/api/auth/code", { data: { email: "admin-2@seed.invalid" } }); // Gmail refuses: the grant is marked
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

// A raw email with a photo and a .docx, for the Triage Inbox's attachments (Spec 5.3, #293).
const JPEG_BASE64 = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10]).toString("base64");
export const REPLY_WITH_ATTACHMENTS = [
  "From: son.in.law@work.seed.invalid", "To: rsvp@dev.invalid", "Subject: Our train tickets", "MIME-Version: 1.0",
  'Content-Type: multipart/mixed; boundary="b"', "", "--b", "Content-Type: text/plain", "", "Tickets attached, coach C4.", "--b",
  'Content-Type: image/jpeg; name="ticket.jpg"', 'Content-Disposition: attachment; filename="ticket.jpg"', "Content-Transfer-Encoding: base64", "",
  JPEG_BASE64, "--b", 'Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document; name="letter.docx"',
  'Content-Disposition: attachment; filename="letter.docx"', "Content-Transfer-Encoding: base64", "", Buffer.from("PKdocx").toString("base64"),
  "--b--", "",
].join("\r\n");

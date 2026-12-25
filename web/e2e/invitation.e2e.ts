import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// Sending an Invitation personally (Spec 4.4, #214): one tap records once even with the network cut,
// and "I didn't send it" turns the Household back to Not sent, keeping both events.

test("a send tapped offline is recorded once when the network is back, and can be taken back", async ({ page, context }) => {
  await signIn(page, "/households");
  const made = await page.request.post("/api/households", {
    data: {
      name: `Send family ${Date.now()}`, default_side: "groom",
      contacts: [{ kind: "email", value: `send-${Date.now()}@example.test` }], guests: [{ name: "Sendha Family" }],
    },
  });
  expect(made.ok(), await made.text()).toBeTruthy();
  const household = (await made.json()) as { id: string };
  const programme = (await (await page.request.get("/api/ceremonies")).json()) as { ceremonies: { id: string; name: string }[] };
  const reception = programme.ceremonies.find((c) => c.name === "Reception")!;
  const invited = await page.request.post(`/api/households/${household.id}/invitations`, { data: { ceremony_id: reception.id } });
  expect(invited.ok(), await invited.text()).toBeTruthy();

  await page.goto(`/households/${household.id}`);
  await expect(page.getByTestId("invitation-status")).toHaveText("Not sent");
  await page.getByRole("button", { name: "Send Invitation" }).click();
  const open = page.getByRole("link", { name: "Open in my email app" });
  await expect(open).toHaveAttribute("href", /^mailto:\?subject=Our%20wedding%20invitation&body=/); // no allow-list in dev: no address
  await expect(page.getByTestId("message")).toContainText("Reception");

  await context.setOffline(true);
  await open.click();
  await expect(page.getByRole("status")).toContainText("Not recorded yet");

  await context.setOffline(false);
  const history = async () => (await (await page.request.get(`/api/households/${household.id}/dispatches`)).json()) as {
    dispatches: { status: string; events: { status: string }[] }[];
  };
  await expect.poll(async () => (await history()).dispatches.length).toBe(1);
  await page.reload();
  await expect(page.getByTestId("invitation-status")).toHaveText("Sent (Personal, not confirmable)");
  expect((await history()).dispatches).toHaveLength(1);

  await page.getByTestId("dispatch").getByRole("button", { name: "I didn't send it" }).click();
  await expect(page.getByTestId("invitation-status")).toHaveText("Not sent");
  expect((await history()).dispatches[0].events.map((e) => e.status)).toEqual(["opened", "not_sent"]);
});

// WhatsApp, Signal and Telegram (#215). The apps and the clipboard are stubbed: what reaches them is
// recorded in `window.opened`, in order.
async function stubApps(page: Page) {
  await page.addInitScript(() => {
    const opened: string[] = [];
    Object.assign(window, { opened });
    window.open = (url) => (opened.push(`open ${url}`), null);
    Object.defineProperty(navigator, "share", { configurable: true, value: async (data: ShareData) => void opened.push(`share ${data.text}`) });
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => void opened.push(`copy ${text}`) } });
  });
}

const openedBy = (page: Page) => page.evaluate(() => (window as unknown as { opened: string[] }).opened);

async function chatHousehold(page: Page) {
  await signIn(page, "/households");
  const made = await page.request.post("/api/households", {
    data: {
      name: `Chat family ${Date.now()}`, default_side: "groom", preferred_channel: "whatsapp",
      contacts: [{ kind: "phone", value: "98450 33333", apps: ["whatsapp", "signal", "telegram"] }], guests: [{ name: "Chata Family" }],
    },
  });
  expect(made.ok(), await made.text()).toBeTruthy();
  const household = (await made.json()) as { id: string };
  const programme = (await (await page.request.get("/api/ceremonies")).json()) as { ceremonies: { id: string; name: string }[] };
  const reception = programme.ceremonies.find((c) => c.name === "Reception")!;
  expect((await page.request.post(`/api/households/${household.id}/invitations`, { data: { ceremony_id: reception.id } })).ok()).toBeTruthy();
  await page.goto(`/households/${household.id}`);
  await page.getByRole("button", { name: "Send Invitation" }).click();
  await expect(page.getByRole("combobox", { name: "Channel" })).toHaveValue("whatsapp");
  return async () =>
    ((await (await page.request.get(`/api/households/${household.id}/dispatches`)).json()) as {
      dispatches: { channel: string; contact_kind: string | null }[];
    }).dispatches.map((d) => `${d.channel}:${d.contact_kind}`);
}

test("WhatsApp, Telegram and Signal open with no number outside production, and each tap is recorded", async ({ page }) => {
  await stubApps(page);
  const recorded = await chatHousehold(page);
  await expect(page.getByText(/TEST: the number is left out/)).toBeVisible();

  await page.getByRole("button", { name: "Open in WhatsApp" }).click();
  await expect.poll(recorded).toEqual(["whatsapp:phone"]);

  await page.getByRole("combobox", { name: "Channel" }).selectOption("telegram");
  await page.getByRole("button", { name: "Open in Telegram" }).click();
  await expect.poll(recorded).toEqual(["telegram:null", "whatsapp:phone"]);

  await page.getByRole("combobox", { name: "Channel" }).selectOption("signal");
  await page.getByRole("button", { name: "Copy the message for Signal" }).click();
  await expect(page.getByText("Message copied. Paste it into the chat.")).toBeVisible();
  await expect.poll(recorded).toEqual(["signal:phone", "telegram:null", "whatsapp:phone"]);

  const [whatsapp, telegram, signal, ...rest] = await openedBy(page);
  expect(whatsapp).toMatch(/^open https:\/\/wa\.me\/\?text=/);
  expect(telegram).toMatch(/^open https:\/\/t\.me\/share\/url\?url=.+&text=/);
  expect(signal).toContain("copy ");
  expect(rest).toEqual([]); // no number, so Signal has nothing to open
});

test.describe("on a phone", () => {
  test.use({ userAgent: "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36" });

  test("Signal copies the message first, then opens the share sheet", async ({ page }) => {
    await stubApps(page);
    const recorded = await chatHousehold(page);

    await page.getByRole("combobox", { name: "Channel" }).selectOption("signal");
    await page.getByRole("button", { name: "Share to Signal" }).click();

    await expect.poll(recorded).toEqual(["signal:null"]);
    const opened = await openedBy(page);
    expect(opened.map((o) => o.split(" ")[0])).toEqual(["copy", "share"]);
    expect(opened[1].slice("share ".length)).toBe(opened[0].slice("copy ".length));
  });
});

// Ceremony Assets (#216): the seed's Reception card is Shared by default, so it goes with these.
test.describe("the card on a phone", () => {
  test.use({ userAgent: "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36" });

  const stubShare = async (page: Page, takesFiles: boolean) => {
    await stubApps(page);
    await page.addInitScript((takes) => {
      const shared = window as unknown as { opened: string[] };
      Object.defineProperty(navigator, "canShare", { configurable: true, value: () => takes });
      Object.defineProperty(navigator, "share", {
        configurable: true,
        value: async (data: ShareData) => void shared.opened.push(`share ${(data.files ?? []).map((f) => `${f.name}:${f.size > 0}`).join()} ${data.text}`),
      });
    }, takesFiles);
  };
  const recordedAssets = async (page: Page) => {
    const household = page.url().split("/").pop();
    const body = (await (await page.request.get(`/api/households/${household}/dispatches`)).json()) as {
      dispatches: { assets: { how: string }[] }[];
    };
    return body.dispatches.map((d) => d.assets.map((a) => a.how).join());
  };

  test("is attached through the share sheet, with the message copied, and recorded as attached", async ({ page }) => {
    await stubShare(page, true);
    await chatHousehold(page);

    await page.getByRole("button", { name: "Share the card and message" }).click();

    await expect.poll(() => recordedAssets(page)).toEqual(["attached"]);
    const [copied, shared] = await openedBy(page);
    expect(shared).toMatch(/^share invitation-card-1\.png:true /);
    expect(shared).not.toContain("ceremony-assets");
    expect(shared).toContain(copied.slice("copy ".length));
  });

  test("goes as a link when the phone can't share files", async ({ page }) => {
    await stubShare(page, false);
    await chatHousehold(page);

    await expect(page.getByTestId("message")).toContainText("ceremony-assets");
    await page.getByRole("button", { name: "Open in WhatsApp" }).click();

    await expect.poll(() => recordedAssets(page)).toEqual(["linked"]);
    expect((await openedBy(page))[0]).toContain("ceremony-assets");
  });
});

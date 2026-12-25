import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// Sending one member their own Guest Link by hand (spec #383, #386): their own Contacts, the warning
// before their link is replaced, and a Personal Dispatch naming them.

test("a member is sent their Guest Link on WhatsApp and Signal, and warned before it is replaced", async ({ page }) => {
  await signIn(page, "/households");
  const made = await page.request.post("/api/households", {
    data: { name: `Member send ${Date.now()}`, default_side: "groom", guests: [{ name: "Memba Sendha" }] },
  });
  expect(made.ok(), await made.text()).toBeTruthy();
  const household = (await made.json()) as { id: string; guests: { id: string }[] };
  const phone = `98450${String(Date.now()).slice(-5)}`;
  const contact = await page.request.post(`/api/households/${household.id}/contacts`, {
    data: { kind: "phone", value: phone, apps: ["whatsapp", "signal"], owner_guest_id: household.guests[0].id },
  });
  expect(contact.ok(), await contact.text()).toBeTruthy();
  const programme = (await (await page.request.get("/api/ceremonies")).json()) as { ceremonies: { id: string; name: string }[] };
  const reception = programme.ceremonies.find((c) => c.name === "Reception")!;
  expect((await page.request.post(`/api/households/${household.id}/invitations`, { data: { ceremony_id: reception.id } })).ok()).toBeTruthy();

  // No app is really opened, and there is no share sheet, as on a computer.
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "share", { value: undefined, configurable: true });
    Object.defineProperty(navigator, "clipboard", { value: { writeText: async (t: string) => void ((window as unknown as { copied: string }).copied = t) }, configurable: true });
    window.open = () => null;
    document.addEventListener("click", (e) => (e.target as Element).closest("a[target=_blank]") && e.preventDefault(), true);
  });
  await page.goto(`/households/${household.id}`);
  await page.getByRole("button", { name: "Send to Memba Sendha" }).click();

  const whatsapp = page.getByRole("link", { name: "Open in WhatsApp" });
  await expect(whatsapp).toHaveAttribute("href", /^https:\/\/wa\.me\/\?text=/); // no number outside production
  await expect(page.getByText("TEST: the number is left out")).toBeVisible();
  await expect(page.getByTestId("message")).toContainText("Memba Sendha");
  await whatsapp.click();
  await expect(page.getByRole("status")).toContainText("Recorded as sent");

  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.getByTestId("dispatch")).toContainText("to Memba Sendha's phone (their Guest Link)");

  await page.getByRole("button", { name: "Send to Memba Sendha" }).click();
  await expect(page.getByText("A new message carries a new Guest Link for Memba Sendha")).toBeVisible();
  await page.getByRole("button", { name: "Write the message" }).click();
  await page.getByLabel("How to send").selectOption({ label: await page.getByRole("option", { name: /^Signal/ }).innerText() });
  await page.getByRole("button", { name: "Copy and open Signal" }).click();
  await expect(page.getByText("Message copied.", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { copied: string }).copied)).toContain("/g#");

  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.getByTestId("dispatch")).toHaveCount(2);
});

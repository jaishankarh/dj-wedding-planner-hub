import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { signIn } from "./helpers";

// A Send Run (Spec 4.4, #217): one Household at a time, on to the next when the sender comes back,
// taken back, skipped, paused, picked up again after a reload, and finished.

async function family(page: Page, name: string) {
  const made = await page.request.post("/api/households", {
    data: {
      name, default_side: "groom",
      contacts: [{ kind: "email", value: `run-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.test` }],
      guests: [{ name: "Runa Family" }],
    },
  });
  expect(made.ok(), await made.text()).toBeTruthy();
  const household = (await made.json()) as { id: string };
  const programme = (await (await page.request.get("/api/ceremonies")).json()) as { ceremonies: { id: string; name: string }[] };
  const reception = programme.ceremonies.find((c) => c.name === "Reception")!;
  await page.request.post(`/api/households/${household.id}/invitations`, { data: { ceremony_id: reception.id } }); // a Default Invitation may have done it
}

const comeBack = (page: Page) =>
  page.evaluate(() => {
    window.dispatchEvent(new Event("blur"));
    window.dispatchEvent(new Event("focus"));
  });

test("a Send Run walks the Households not sent yet, one tap each, and can be paused and finished", async ({ page }) => {
  await signIn(page, "/households");
  const stamp = Date.now();
  // Names that sort before every seed Household.
  const [first, second] = [`00 Run ${stamp} A`, `00 Run ${stamp} B`];
  await family(page, first);
  await family(page, second);
  const open = (await (await page.request.get("/api/send-runs/current")).json()) as { run: { id: string } | null };
  if (open.run) await page.request.post(`/api/send-runs/${open.run.id}/finish`);

  await page.goto("/send-run");
  await page.getByRole("button", { name: "Start the Send Run" }).click();
  // Earlier tests may have left unsent Households of the same prefix, so walk up to ours.
  const heading = page.getByRole("region", { name: "Now sending" }).getByRole("heading");
  while ((await heading.textContent()) !== first) {
    const was = await heading.textContent();
    await page.getByRole("button", { name: "Skip" }).click();
    await expect(heading).not.toHaveText(was!);
  }

  await page.getByRole("link", { name: "Open in my email app" }).click();
  await comeBack(page);
  await expect(heading).toHaveText(second);
  await expect(page.getByText(`Recorded as sent to ${first}.`)).toBeVisible();

  await page.getByRole("button", { name: "I didn't send it" }).click();
  await expect(heading).toHaveText(first);

  await page.getByRole("button", { name: "Skip" }).click();
  await expect(heading).toHaveText(second);
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible(); // saved, so the reload reads it
  await page.reload();
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(heading).toHaveText(second);

  await page.getByRole("button", { name: "Finish", exact: true }).click();
  await expect(page.getByText("Send Run finished.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Skipped" })).toContainText(first);
});

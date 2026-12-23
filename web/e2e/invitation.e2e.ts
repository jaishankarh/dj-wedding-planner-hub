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

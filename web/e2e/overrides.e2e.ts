import { expect, test } from "@playwright/test";
import { signIn, signInAsSeed } from "./helpers";

const NAME = "Shruti Pretendia"; // seeded Inviter (api/src/wedding_api/seed_data.py)

test("the Super Admin overrides a person's View ID Proofs, an Admin can't change it, and lifting hands it back", async ({ page, browser }) => {
  await signIn(page, "/id-proofs");
  const person = page.getByTestId("directory-person").filter({ hasText: NAME });
  await expect(person).toBeVisible();
  if (await person.getByRole("button", { name: `Lift override for ${NAME}` }).isVisible()) {
    await person.getByRole("button", { name: `Lift override for ${NAME}` }).click(); // left over from an earlier run
    await page.getByRole("button", { name: "Confirm lift" }).click();
  }

  await person.getByRole("button", { name: `Override ${NAME}` }).click();
  await person.getByLabel("Held, all hotels").check();
  await person.getByLabel("Reason (optional, only you see it)").fill("Runs the hotel desk on the day");
  await person.getByRole("button", { name: "Save override" }).click();
  await expect(page.getByRole("status")).toContainText(`Set View ID Proofs for ${NAME}`);
  await expect(person.getByTestId("override-marker")).toContainText("Set by the Super Admin");

  const admin = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await signInAsSeed(admin, "admin-1", "/id-proofs");
  const held = admin.getByTestId("id-proof-holder").filter({ hasText: NAME });
  await expect(held.getByTestId("override-marker")).toBeVisible();
  await expect(held.getByRole("button", { name: /Revoke/ })).toHaveCount(0);
  await expect(admin.getByText("Runs the hotel desk on the day")).toHaveCount(0);

  await person.getByRole("button", { name: `Lift override for ${NAME}` }).click();
  await page.getByRole("button", { name: "Confirm lift" }).click();
  await expect(page.getByRole("status")).toContainText(`Lifted your override for ${NAME}`);

  await admin.reload();
  await admin.getByRole("button", { name: `Revoke ${NAME}` }).click(); // kept as held after the lift; the Admin may act again
  await admin.getByRole("button", { name: "Confirm revoke" }).click();
  await expect(admin.getByRole("status")).toContainText(`Took View ID Proofs away from ${NAME}`);
});

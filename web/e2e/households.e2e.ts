import { expect, test } from "@playwright/test";
import { signIn, signInAsSeed } from "./helpers";

test("the Super Admin finds a seeded Household by a Guest's name and filters the list", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Households" }).click();
  await expect(page).toHaveURL("/households");

  await page.getByLabel("Search Households").fill("priya testwani");
  const row = page.getByTestId("household").filter({ hasText: "Testwani family, Bengaluru" });
  await expect(row).toBeVisible();
  await expect(page.getByTestId("household")).toHaveCount(1);

  await page.getByLabel("Side").selectOption("bride");
  await expect(page.getByTestId("household")).toHaveCount(0);
  await expect(page.getByText("No Households match.")).toBeVisible();
});

test("an Admin adds a Household with Guests, edits it and adds a Guest on another Side", async ({ page }) => {
  const name = `Rao family ${Date.now()}`;
  await signIn(page, "/households");

  await page.getByRole("button", { name: "Add a Household" }).click();
  await page.getByLabel("Household name").fill(name);
  await page.getByLabel("Default Side").selectOption("bride");
  await page.getByLabel("Preferred Language").selectOption("kn");
  await page.getByLabel("Preferred Channel").selectOption("whatsapp");
  await page.getByLabel("Home city").fill("Mysuru");
  await page.getByLabel("Guests (one name per line)").fill("Suresh Rao\nPadma Rao");
  await page.getByRole("button", { name: "Save Household" }).click();

  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
  await expect(page.getByTestId("guest")).toHaveCount(2);
  await expect(page.getByTestId("guest").filter({ hasText: "Padma Rao" })).toContainText("Bride's Side");

  await page.getByRole("button", { name: "Edit Household" }).click();
  await page.getByLabel("Home city").fill("Bengaluru");
  await page.getByLabel("How were these details given?").selectOption("phone");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByTestId("household-city")).toHaveText("Bengaluru");

  await page.getByLabel("Guest name").fill("Anil Rao");
  await page.getByLabel("Guest's Side").selectOption("groom");
  await page.getByRole("button", { name: "Add Guest" }).click();
  await expect(page.getByTestId("guest").filter({ hasText: "Anil Rao" })).toContainText("Groom's Side");

  await page.getByRole("link", { name: "← Households" }).click();
  await page.getByLabel("Search Households").fill(name);
  await expect(page.getByTestId("household").filter({ hasText: name })).toContainText("3 Guests");
});

test("an Admin adds Contacts, sees the shared one and the warning clear, finds the Household by phone and reads its history", async ({ page }) => {
  const name = `Contact family ${Date.now()}`;
  const digits = String(Date.now()).slice(-5);
  await signIn(page, "/households");

  await page.getByRole("button", { name: "Add a Household" }).click();
  await page.getByLabel("Household name").fill(name);
  await page.getByLabel("Preferred Channel").selectOption("email");
  await page.getByLabel("Guests (one name per line)").fill("Ravi Contact");
  await page.getByRole("button", { name: "Save Household" }).click();
  await expect(page.getByRole("status")).toContainText("Can't be reached by Email");

  const form = page.getByRole("form", { name: "Add a Contact" });
  await form.getByLabel("Phone number").fill(`098450 ${digits}`);
  await form.getByRole("button", { name: "Add Contact" }).click();
  await expect(page.getByTestId("contact").first()).toContainText(`+91 98450 ${digits}`);

  await form.getByLabel("Kind").selectOption("email");
  await form.getByLabel("Email address").fill(`Ravi.${digits}@Example.com`);
  await form.getByRole("button", { name: "Add Contact" }).click();
  await expect(page.getByTestId("contact").filter({ hasText: `ravi.${digits}@example.com` })).toBeVisible();
  await expect(page.getByText("Can't be reached by Email")).toHaveCount(0);

  // The Known Seed Guest's phone is already the Testwani family's Contact.
  await form.getByLabel("Kind").selectOption("phone");
  await form.getByLabel("Phone number").fill("90000 00001");
  await form.getByRole("button", { name: "Add Contact" }).click();
  // Earlier runs against the same dev database may have linked it too, so check only that it names the Testwanis.
  await expect(page.getByRole("status")).toContainText(/Also a Contact of \d+ other Households?: .*Testwani family, Bengaluru/);

  await page.getByRole("link", { name: "Household history" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("History");
  await expect(page.getByTestId("history-entry").first()).toContainText("Contact added");

  await page.goto("/households");
  await page.getByLabel("Search Households").fill(`+91-98450-${digits}`);
  await expect(page.getByTestId("household")).toHaveCount(1);
  await expect(page.getByTestId("household")).toContainText(name);
});

test("an Admin removes a Household added by mistake", async ({ page }) => {
  const name = `Mistake family ${Date.now()}`;
  await signIn(page, "/households");
  await page.getByRole("button", { name: "Add a Household" }).click();
  await page.getByLabel("Household name").fill(name);
  await page.getByRole("button", { name: "Save Household" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);

  await page.getByRole("button", { name: "Remove Household" }).click();
  await page.getByRole("button", { name: `Yes, remove ${name}` }).click();

  await expect(page).toHaveURL("/households");
  await page.getByLabel("Search Households").fill(name);
  await expect(page.getByText("No Households match.")).toBeVisible();
});

test("an Admin sets a Guest's Diet, needs and Staff Note, sees who entered them, then removes a Guest added by mistake", async ({ page }) => {
  const name = `Detail family ${Date.now()}`;
  await signIn(page, "/households");
  await page.getByRole("button", { name: "Add a Household" }).click();
  await page.getByLabel("Household name").fill(name);
  await page.getByLabel("Guests (one name per line)").fill("Lata Detail\nMistaken Detail");
  await page.getByRole("button", { name: "Save Household" }).click();
  await expect(page.getByTestId("guest")).toHaveCount(2);

  await page.getByRole("button", { name: "Edit Lata Detail" }).click();
  const form = page.getByRole("form", { name: "Edit Lata Detail" });
  await expect(form).toContainText("Not for diagnoses");
  await form.getByLabel("Diet").selectOption("jain");
  await form.getByLabel("No sugar").check();
  await form.getByLabel("Wheelchair").check();
  await form.getByLabel("Staff Note").fill("Travels with a helper");
  await form.getByLabel("How was this given?").selectOption("phone");
  await form.getByRole("button", { name: "Save" }).click();

  const lata = page.getByTestId("guest").filter({ hasText: "Lata Detail" });
  await expect(lata).toContainText("Jain · No sugar · Wheelchair");
  await expect(lata).toContainText("Staff Note: Travels with a helper");
  await expect(lata).toContainText("By phone");

  await page.getByRole("button", { name: "Edit Mistaken Detail" }).click();
  await page.getByRole("button", { name: "Remove Guest" }).click();
  await page.getByRole("button", { name: "Yes, remove Mistaken Detail" }).click();
  await expect(page.getByTestId("guest")).toHaveCount(1);

  await page.getByRole("link", { name: "Household history" }).click();
  await expect(page.getByTestId("history-entry").first()).toContainText("Guest removed");
});

test("an Admin pins a Household's Home location from a Maps link and adds a postal address abroad", async ({ page }) => {
  const name = `Abroad family ${Date.now()}`;
  await signIn(page, "/households");

  await page.getByRole("button", { name: "Add a Household" }).click();
  await page.getByLabel("Household name").fill(name);
  await page.getByLabel("Home location").fill("https://maps.app.goo.gl/AbCdEf123");
  await page.getByRole("button", { name: "Save Household" }).click();
  await expect(page.getByRole("alert")).toContainText("paste the long link from the address bar, or the coordinates");

  await page.getByLabel("Home location").fill("https://www.google.com/maps/@51.5072,-0.1276,15z");
  await page.getByRole("button", { name: "Save Household" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
  const maps = page.getByRole("link", { name: /Open in Maps/ });
  await expect(maps).toHaveAttribute("href", "https://www.google.com/maps/search/?api=1&query=51.5072,-0.1276");

  const form = page.getByRole("form", { name: "Add a Contact" });
  await form.getByLabel("Kind").selectOption("postal");
  await expect(form.getByLabel("Country")).toHaveValue("IN");
  await form.getByLabel("Address", { exact: true }).fill("9 Invented Mews");
  await form.getByLabel("City", { exact: true }).fill("London");
  await form.getByLabel("Country").selectOption("GB");
  await form.getByLabel("Postal code").fill("sw1a 1aa");
  await form.getByRole("button", { name: "Add Contact" }).click();
  await expect(page.getByTestId("contact")).toContainText("9 Invented Mews, London SW1A 1AA, United Kingdom");

  await page.getByRole("button", { name: "Edit Household" }).click();
  await page.getByLabel("Home location").fill("");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByTestId("household-location")).toHaveText("Not given");

  await page.getByRole("link", { name: "Household history" }).click();
  await expect(page.getByTestId("history-entry").first()).toContainText("Home location: 51.5072, -0.1276 → —");
  await expect(page.getByTestId("history-entry").nth(1)).toContainText("Country: United Kingdom");
});

test("an Admin invites a Household to a Date to be announced Ceremony and ends it after confirming", async ({ page }) => {
  await signIn(page, "/households");
  const made = await page.request.post("/api/households", {
    data: { name: `Invite family ${Date.now()}`, default_side: "bride", guests: [{ name: "Asha Invite" }, { name: "Ravi Invite" }] },
  });
  expect(made.status()).toBe(201);
  await page.goto(`/households/${(await made.json()).id}`);

  const haldi = page.getByTestId(/^invitation-/).filter({ hasText: "Haldi" });
  await expect(haldi).toContainText("Date to be announced");
  await expect(haldi).toContainText("Not invited");
  await page.getByRole("button", { name: "Invite to Haldi" }).click();
  await expect(haldi).toContainText("All 2 Guests");

  await page.getByRole("checkbox", { name: "Leave Ravi Invite out of Haldi" }).click();
  await expect(page.getByRole("checkbox", { name: "Leave Ravi Invite out of Haldi" })).toBeChecked();
  await expect(haldi).toContainText("1 of 2 Guests");
  await page.getByRole("checkbox", { name: "Leave Asha Invite out of Haldi" }).click();
  await expect(page.getByRole("alert")).toContainText("End the Household's Invitation instead");

  await page.getByRole("button", { name: "End the Invitation to Haldi" }).click();
  await expect(page.getByText(/may already have been sent/)).toBeVisible();
  await page.getByRole("button", { name: "Yes, end it" }).click();
  await expect(haldi).toContainText("Not invited");

  // #172: one Guest invited alone to a Ceremony the Household isn't invited to.
  const party = page.getByTestId(/^invitation-/).filter({ hasText: "Beach Party" });
  await party.getByText("Invite someone alone").click();
  await page.getByRole("button", { name: "Invite Asha Invite alone to Beach Party" }).click();
  await expect(party).toContainText("1 Guest invited alone");
});

test("an Inviter sees their Circle Household's Invitations with nothing to change", async ({ page }) => {
  await signInAsSeed(page, "inviter-1", "/circle/6a25e01d-5aec-539a-ab8f-5f5eb1379dea"); // the Known Seed Guest's Household

  const reception = page.getByTestId(/^invitation-/).filter({ hasText: "Reception" });
  await expect(reception).toContainText("Invited");
  await expect(page.getByText(/Only an Admin can change who is invited/)).toBeVisible();
  await expect(page.getByRole("button", { name: /^Invite/ })).toHaveCount(0);
});

test("the Super Admin overrides a Household Invitation, sees the marker, and lifts it", async ({ page }) => {
  await signIn(page, "/households"); // the Super Admin
  const made = await page.request.post("/api/households", {
    data: { name: `Override family ${Date.now()}`, default_side: "groom", guests: [{ name: "Final Word" }] },
  });
  expect(made.status()).toBe(201);
  await page.goto(`/households/${(await made.json()).id}`);

  const haldi = page.getByTestId(/^invitation-/).filter({ hasText: "Haldi" });
  await page.getByRole("button", { name: "Override the Invitation to Haldi" }).click();
  await page.getByLabel("Reason (only you see it)").fill("The families agreed");
  await page.getByRole("button", { name: "Set as Invited" }).click();
  await expect(haldi.getByTestId("override-marker")).toContainText("Set by the Super Admin");
  await expect(haldi).toContainText("Invited");

  await page.getByRole("button", { name: "Lift the override on Haldi" }).click();
  await expect(haldi.getByTestId("override-marker")).toHaveCount(0);
});

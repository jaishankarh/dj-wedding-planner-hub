import { expect, test } from "./fixtures";
import { askForCode, SEED_STAFF, signIn } from "./helpers";

test("signs in with a code from the outbox, sees who they are, and signs out", async ({ page }) => {
  await signIn(page);

  await expect(page).toHaveURL("/");
  await expect(page.getByTestId("me-name")).toHaveText(SEED_STAFF.name);
  await expect(page.getByTestId("me-email")).toHaveText(SEED_STAFF.email);
  await expect(page.getByTestId("me-role")).toHaveText("Super Admin");

  await page.getByRole("button", { name: "Sign out", exact: true }).click();

  await expect(page).toHaveURL(/\/sign-in$/);
  expect((await page.request.get("/api/auth/me")).status()).toBe(401);
});

test("the code box opens a numeric keypad and offers the emailed code", async ({ page }) => {
  await page.goto("/sign-in");
  await askForCode(page);

  const field = page.getByLabel("6-digit code");
  await expect(field).toHaveAttribute("inputmode", "numeric");
  await expect(field).toHaveAttribute("autocomplete", "one-time-code");
});

test("a wrong code is refused and the person stays on the code screen", async ({ page }) => {
  await page.goto("/sign-in");
  const code = await askForCode(page);

  await page.getByLabel("6-digit code").fill(code === "000000" ? "111111" : "000000");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("alert")).toContainText("isn't right");
  await expect(page.getByLabel("6-digit code")).toBeVisible();
  expect((await page.request.get("/api/auth/me")).status()).toBe(401);
});

test("an expired code is explained, and a new code can be asked for from the same screen", async ({ page }) => {
  // The 10-minute expiry itself is proven against the API with a fake clock; here the
  // screen is shown the API's "expired" answer.
  await page.route("**/api/auth/verify", (route) =>
    route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({ error: "expired" }) }),
  );
  await page.goto("/sign-in");
  const code = await askForCode(page);
  await page.getByLabel("6-digit code").fill(code);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("has expired");

  await page.unroute("**/api/auth/verify");
  await page.getByRole("button", { name: "Send a new code" }).click();
  await expect(page.getByRole("status")).toContainText("new code");
});

test("resending gives a new code and the old one stops working", async ({ page }) => {
  await page.goto("/sign-in");
  const first = await askForCode(page);
  const before = (await (await page.request.get("/api/dev/outbox.json")).json()).messages.length;

  await page.getByRole("button", { name: "Send a new code" }).click();
  await expect.poll(async () => (await (await page.request.get("/api/dev/outbox.json")).json()).messages.length).toBeGreaterThan(before);
  const messages = (await (await page.request.get("/api/dev/outbox.json")).json()).messages;
  const second = messages[messages.length - 1].text.match(/\b(\d{6})\b/)![1];

  if (first !== second) {
    await page.getByLabel("6-digit code").fill(first);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toContainText("newer code");
  }
  await page.getByLabel("6-digit code").fill(second);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/");
});

test("a signed-out visit to a staff screen is bounced to sign in, and signing in returns to the wanted page", async ({ page }) => {
  await page.goto("/my-access");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fmy-access$/);

  await signIn(page, "/status");

  await expect(page).toHaveURL("/status");
  await expect(page.getByTestId("api-health")).toContainText("OK");
});

test("a session ended elsewhere bounces the next screen back to sign in", async ({ page, context }) => {
  await signIn(page);
  await expect(page.getByTestId("me-name")).toBeVisible();

  await context.clearCookies();
  await page.goto("/my-access");

  await expect(page).toHaveURL(/\/sign-in\?next=%2Fmy-access$/);
});

test("home lists my devices, and signing out others takes effect on the other device's next request", async ({ page, browser }) => {
  const phone = await browser.newContext({
    userAgent: "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36",
  });
  const phonePage = await phone.newPage();
  await signIn(page);
  // The dev database is shared by every test and keeps earlier sessions; start from this device alone.
  expect((await page.request.post("/api/auth/sign-out-others")).status()).toBe(200);
  await signIn(phonePage);
  await page.goto("/");

  await expect(page.getByTestId("device")).toHaveCount(2);
  await expect(page.getByTestId("device").filter({ hasText: "Chrome on Android" })).toBeVisible();
  await expect(page.getByTestId("device").filter({ hasText: "This device" })).toHaveCount(1);

  await page.getByRole("button", { name: "Sign out other devices" }).click();

  await expect(page.getByRole("status")).toContainText("Signed out of 1 other device");
  await expect(page.getByTestId("device")).toHaveCount(1);
  expect((await phonePage.request.get("/api/auth/me")).status()).toBe(401);
  expect((await page.request.get("/api/auth/me")).status()).toBe(200);
  await phone.close();
});

import { appHeaders } from "../headers";
import { expect, test } from "./fixtures";
import { openRoute } from "./helpers";
import { routes } from "./routes";

// The strict Content Security Policy (#152) on the production build at 390 px: the headers are
// the policy file's, every screen of routes.ts loads with zero violations (fixtures.ts fails any
// test that sees one), and an inline script is blocked and reported to /api/client-errors.

test("the app answers with the policy file's headers", async ({ request }) => {
  const response = await request.get("/");
  const expected = appHeaders("preview");
  for (const [name, value] of Object.entries(expected)) expect(response.headers()[name.toLowerCase()]).toBe(value);
  expect(expected["Content-Security-Policy"]).toContain("script-src 'self';");
  expect(expected["Content-Security-Policy"]).not.toContain("unsafe-inline");
});

for (const name of Object.keys(routes)) {
  test(`screen "${name}" loads under the policy with no violation`, async ({ page, browser }) => {
    await openRoute(page, browser, routes[name]);
    await expect(page.locator("body")).not.toBeEmpty();
    expect(await page.evaluate<number>("document.documentElement.scrollWidth")).toBeLessThanOrEqual(390);
    // The tests share one database: a screen that leaves Gmail chosen puts the Wedding domain back.
    const route = routes[name];
    if (typeof route !== "string" && route.gmail === "chosen") expect((await page.request.delete("/api/settings/sending-account/gmail")).ok()).toBeTruthy();
  });
}

test.describe("a deliberate violation", () => {
  test.use({ expectViolations: true });

  test("an inline script is blocked and reported to /client-errors", async ({ page, violations }) => {
    await page.goto("/status");
    const [request] = await Promise.all([
      page.waitForRequest((r) => r.url().endsWith("/api/client-errors") && r.method() === "POST"),
      page.evaluate(() => {
        const script = document.createElement("script");
        script.textContent = "window.__inlineRan = true";
        document.body.appendChild(script);
      }),
    ]);
    expect(await page.evaluate(() => (window as unknown as { __inlineRan?: boolean }).__inlineRan)).toBeUndefined(); // it never ran
    const body = request.postDataJSON() as Record<string, unknown>;
    expect(body).toMatchObject({ kind: "csp_violation", app: "web", screen: "status", error_type: "script-src-elem", message: "blocked inline" });
    expect((await request.response())?.status()).toBe(204);
    expect(violations.length).toBeGreaterThan(0);
    await expect(page.getByRole("heading", { name: "Something went wrong" })).toHaveCount(0); // a violation is reported, not shown
  });
});

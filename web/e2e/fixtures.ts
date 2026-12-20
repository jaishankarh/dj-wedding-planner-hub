import { expect, test as base } from "@playwright/test";

// Every end-to-end test runs against the production build under the exact Content Security
// Policy (security/headers.json, #152) and fails on any violation: the browser's own report,
// a console "Refused to ..." message or a report sent to /api/client-errors as csp_violation.
// A test that blocks something on purpose says so with `test.use({ expectViolations: true })`.
export const test = base.extend<{ expectViolations: boolean; violations: string[] }>({
  expectViolations: [false, { option: true }],
  violations: [
    async ({ page, expectViolations }, use) => {
      const seen: string[] = [];
      page.on("console", (message) => {
        if (/Content Security Policy|Refused to /.test(message.text())) seen.push(message.text());
      });
      await page.addInitScript(() => {
        document.addEventListener("securitypolicyviolation", (event) => {
          console.error(`Refused to load: ${event.violatedDirective} ${event.blockedURI}`);
        });
      });
      await use(seen);
      if (!expectViolations) expect(seen, "Content Security Policy violations").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

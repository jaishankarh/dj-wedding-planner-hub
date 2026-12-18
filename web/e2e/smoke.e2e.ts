import { spawnSync } from "node:child_process";
import { expect, test } from "@playwright/test";

// The smoke check (`wedding-smoke-check`, #63) against the real dev stack that
// playwright.config.ts starts, with RELEASE set to E2E_RELEASE.
function smokeCheck(baseURL: string, environment: string, release: string) {
  const result = spawnSync(
    "uv",
    ["run", "--frozen", "--project", "../api", "wedding-smoke-check", "--base-url", baseURL, "--environment", environment, "--release", release],
    { encoding: "utf8" },
  );
  return { code: result.status, out: result.stdout };
}

test("the smoke check passes against the dev stack when environment and Release match", ({ baseURL }) => {
  const { code, out } = smokeCheck(baseURL!, "dev", process.env.E2E_RELEASE!);
  expect(out).toContain("smoke check passed");
  expect(code).toBe(0);
});

test("the smoke check fails on a different Release", ({ baseURL }) => {
  const { code, out } = smokeCheck(baseURL!, "dev", "some-other-release");
  expect(code).toBe(1);
  expect(out).toContain("FAIL config.json: release is");
});

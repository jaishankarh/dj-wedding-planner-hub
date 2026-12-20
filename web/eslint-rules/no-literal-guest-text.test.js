import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { RuleTester } from "eslint";
import tseslint from "typescript-eslint";
import { afterAll, describe, it } from "vitest";
import catalogue from "../../api/src/wedding_api/catalogue/en.json" with { type: "json" };
import rule from "./no-literal-guest-text.js";

RuleTester.afterAll = afterAll;
RuleTester.describe = describe;
RuleTester.it = it;
RuleTester.itOnly = it.only;

const tester = new RuleTester({
  languageOptions: { parser: tseslint.parser, parserOptions: { ecmaFeatures: { jsx: true } } },
});

tester.run("no-literal-guest-text", rule, {
  valid: [
    { code: 'const a = <p>{t("rsvp.attending")}</p>;' },
    { code: "const a = <p> {name} · </p>;" },
    { code: 'const a = <a href="?lang=kn" className="x" lang="kn" aria-current="true">{LANGUAGE_NAMES.kn}</a>;' },
    { code: 'const a = <nav aria-label={t("guest.language.label")} />;' },
  ],
  invalid: [
    { code: "const a = <p>Attending</p>;", errors: [{ messageId: "text" }] },
    { code: 'const a = <p>{"Attending"}</p>;', errors: [{ messageId: "text" }] },
    { code: "const a = <p>{`Save ${n}`}</p>;", errors: [{ messageId: "text" }] },
    { code: 'const a = <input placeholder="Your name" />;', errors: [{ messageId: "attribute" }] },
    { code: 'const a = <nav aria-label="Language" />;', errors: [{ messageId: "attribute" }] },
    { code: 'const a = <img alt="Card" title={"Card"} />;', errors: [{ messageId: "attribute" }, { messageId: "attribute" }] },
  ],
});

// Every `t("key")` on a Guest page names a catalogue key (TypeScript checks this too; this test
// also catches keys built some other way that still appear as literals).
function guestSources(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return guestSources(path);
    return /\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

describe("keys used by Guest pages", () => {
  it("are all in the catalogue", () => {
    const missing = guestSources(join(import.meta.dirname, "../src/guest"))
      .flatMap((file) => Array.from(readFileSync(file, "utf8").matchAll(/\bt\(\s*["'`]([^"'`]+)["'`]/g), (m) => `${file}: ${m[1]}`))
      .filter((found) => !Object.hasOwn(catalogue, found.split(": ")[1]));
    if (missing.length) throw new Error(`keys not in the catalogue:\n${missing.join("\n")}`);
  });
});

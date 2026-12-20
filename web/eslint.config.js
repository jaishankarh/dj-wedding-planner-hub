import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";
import noLiteralGuestText from "./eslint-rules/no-literal-guest-text.js";

export default tseslint.config(
  { ignores: ["dist", "test-results", "playwright-report"] },
  {
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    files: ["**/*.{ts,tsx}"],
    languageOptions: { ecmaVersion: 2022, globals: { ...globals.browser, ...globals.node } },
    plugins: { "react-hooks": reactHooks, "react-refresh": reactRefresh },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
    },
  },
  {
    // Guest pages: every word through t() and the Catalogue (Spec 4.2). Staff screens stay English.
    files: ["src/guest/**/*.tsx"],
    ignores: ["src/guest/**/*.test.tsx"],
    plugins: { wedding: { rules: { "no-literal-guest-text": noLiteralGuestText } } },
    rules: { "wedding/no-literal-guest-text": "error" },
  },
);

/// <reference types="vitest/config" />
import type { IncomingMessage, ServerResponse } from "node:http";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { appHeaders } from "./headers";

// The deploy writes /config.json next to the built bundle, so one build serves
// every environment. In dev (and `vite preview`) this plugin serves it from the
// same settings the API reads: APP_ENV and RELEASE.
function devConfigJson(): Plugin {
  const serve = (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    if (req.url?.split("?")[0] !== "/config.json") return next();
    const body = {
      environment: process.env.APP_ENV ?? "dev",
      release: process.env.RELEASE || "local",
      apiBase: "/api",
    };
    res.setHeader("Content-Type", "application/json");
    res.setHeader("Cache-Control", "no-store");
    res.end(JSON.stringify(body));
  };
  return {
    name: "dev-config-json",
    configureServer: (server) => void server.middlewares.use(serve),
    configurePreviewServer: (server) => void server.middlewares.use(serve),
  };
}

// Same origin as the API, as CloudFront serves it: /api/* goes to the API unchanged.
// The Host header is kept as the browser sent it (changeOrigin: false), so the API's
// Origin check sees the app's own host, as it does behind CloudFront.
const api = { target: `http://127.0.0.1:${process.env.API_PORT ?? "8000"}`, changeOrigin: false };

export default defineConfig({
  plugins: [react(), tailwindcss(), devConfigJson()],
  server: {
    host: "127.0.0.1",
    port: Number(process.env.WEB_PORT ?? 5173),
    strictPort: true,
    proxy: { "/api": api },
    // The Catalogue lives with the API (api/src/wedding_api/catalogue/en.json); Guest pages import it.
    fs: { allow: [".", "../api/src/wedding_api/catalogue"] },
    headers: appHeaders("dev"),
  },
  // `vite preview` serves the production build under the exact policy CloudFront sends (security/headers.json).
  preview: { host: "127.0.0.1", port: Number(process.env.WEB_PORT ?? 5173), strictPort: true, proxy: { "/api": api }, headers: appHeaders("preview") },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}", "eslint-rules/**/*.test.js"],
    setupFiles: ["src/test-setup.ts"],
  },
});

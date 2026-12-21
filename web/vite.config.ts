/// <reference types="vitest/config" />
import type { IncomingMessage, ServerResponse } from "node:http";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { VitePWA } from "vite-plugin-pwa";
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

// The Installable Web App (Spec 8.2, #259; ADR-003). The service worker precaches the built
// shell only (HTML, scripts, styles, fonts, icons) and answers navigations with the cached
// index.html. It never caches /api or /docs: Coordinator screens keep their own data in IndexedDB.
// /config.json (environment and Release, no Guest data) is kept so the shell knows its environment
// offline. A new version waits for the Update banner (registerType "prompt").
// The name and icon are a family choice (#120); scripts/make-icons.mjs draws the icons.
const APP_NAME = "DJ Wedding";
const installable = VitePWA({
  registerType: "prompt",
  injectRegister: false, // src/registerServiceWorker.ts registers it (no inline script under the CSP)
  filename: "sw.js",
  manifestFilename: "manifest.webmanifest",
  includeManifestIcons: false, // the icons are precached by the glob below, once each
  manifest: {
    id: "/",
    name: APP_NAME,
    short_name: APP_NAME,
    description: "Planning and running the wedding, for the families and their helpers.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#fafaf9",
    theme_color: "#be123c",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  },
  workbox: {
    globPatterns: ["**/*.{html,js,css,woff2,png}"],
    // Fonts for Kannada, Tamil and Devanagari are large; every one is part of the shell.
    maximumFileSizeToCacheInBytes: 5 * 1024 * 1024,
    navigateFallback: "/index.html",
    navigateFallbackDenylist: [/^\/api(\/|$)/, /^\/docs(\/|$)/, /^\/ceremony-assets\//],
    inlineWorkboxRuntime: true, // one file, sw.js, for publish-web to upload last
    cleanupOutdatedCaches: true,
    sourcemap: false,
    runtimeCaching: [
      {
        urlPattern: ({ url, sameOrigin }) => sameOrigin && url.pathname === "/config.json",
        handler: "NetworkFirst",
        options: { cacheName: "app-config", networkTimeoutSeconds: 3, expiration: { maxEntries: 1 } },
      },
    ],
  },
});

export default defineConfig({
  plugins: [react(), tailwindcss(), devConfigJson(), installable],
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

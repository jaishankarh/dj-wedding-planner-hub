import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearBundles } from "./i18n";

function serve(environment: string, bundles: Record<string, Record<string, string>> = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/config.json") return new Response(JSON.stringify({ environment, release: "x", apiBase: "/api" }));
      const language = url.match(/^\/api\/translations\/(\w+)$/)?.[1];
      if (language) return new Response(JSON.stringify(bundles[language] ?? {}));
      return new Response("not found", { status: 404 });
    }),
  );
}

describe("Guest text preview (dev only)", () => {
  beforeEach(() => clearBundles());

  it("shows catalogue strings in the language named in the address, with English for the rest", async () => {
    window.history.replaceState(null, "", "/dev/guest-text?lang=kn");
    serve("dev", { kn: { "rsvp.attending": "[ಕ] Attending" } });
    render(<App />);

    expect(await screen.findByText("[ಕ] Attending")).toBeInTheDocument();
    expect(screen.getByText("Save answers")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("kn");
  });

  it("offers every language in its own script", async () => {
    window.history.replaceState(null, "", "/dev/guest-text");
    serve("dev");
    render(<App />);

    for (const name of ["English", "ಕನ್ನಡ", "தமிழ்", "हिन्दी"]) expect(await screen.findByRole("link", { name })).toBeInTheDocument();
  });

  it("is not there outside dev", async () => {
    window.history.replaceState(null, "", "/dev/guest-text?lang=kn");
    serve("staging");
    render(<App />);

    expect(await screen.findByText(/not available/i)).toBeInTheDocument();
    expect(screen.queryByText("Attending")).not.toBeInTheDocument();
  });
});

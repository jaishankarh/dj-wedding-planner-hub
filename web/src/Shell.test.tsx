import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Shell } from "./Shell";

type Routes = Record<string, { status?: number; body: unknown } | "network-error">;

function serve(routes: Routes) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    const route = routes[url];
    if (route === undefined) return new Response("not found", { status: 404 });
    if (route === "network-error") throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(route.body), {
      status: route.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const config = { environment: "staging", release: "abc1234", apiBase: "/api" };

describe("Shell", () => {
  it("shows the app name, environment and Release from /config.json and the API health", async () => {
    serve({
      "/config.json": { body: config },
      "/api/health": {
        body: { environment: "staging", release: "abc1234", schema_revision: "0002", database: "ok" },
      },
    });

    render(<Shell />);

    expect(screen.getByRole("heading", { name: "Wedding Planner Hub" })).toBeInTheDocument();
    expect(await screen.findByTestId("environment")).toHaveTextContent("staging");
    expect(screen.getByTestId("release")).toHaveTextContent("abc1234");
    expect(await screen.findByTestId("api-health")).toHaveTextContent("OK");
  });

  it("shows the API as down, with the reason, when the database is unreachable", async () => {
    serve({
      "/config.json": { body: config },
      "/api/health": {
        status: 503,
        body: { environment: "staging", release: "abc1234", schema_revision: null, database: "unreachable" },
      },
    });

    render(<Shell />);

    const health = await screen.findByTestId("api-health");
    await vi.waitFor(() => expect(health).toHaveTextContent("Down"));
    expect(health).toHaveTextContent("database unreachable");
  });

  it("shows the API as down when it can't be reached at all", async () => {
    serve({ "/config.json": { body: config }, "/api/health": "network-error" });

    render(<Shell />);

    const health = await screen.findByTestId("api-health");
    await vi.waitFor(() => expect(health).toHaveTextContent("Down"));
    expect(health).toHaveTextContent("no response");
  });

  it("asks the API at the base /config.json names", async () => {
    const fetchMock = serve({
      "/config.json": { body: { ...config, apiBase: "/other-api" } },
      "/other-api/health": { body: { database: "ok", schema_revision: "0002" } },
    });

    render(<Shell />);

    await vi.waitFor(() => expect(screen.getByTestId("api-health")).toHaveTextContent("OK"));
    expect(fetchMock.mock.calls.map(([url]) => String(url))).toContain("/other-api/health");
  });

  it("says so when /config.json can't be loaded", async () => {
    serve({ "/config.json": "network-error" });

    render(<Shell />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load /config.json");
  });
});

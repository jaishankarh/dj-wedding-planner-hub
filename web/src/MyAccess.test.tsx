import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

function serve(routes: Record<string, { status?: number; body?: unknown }>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const r = routes[String(input)];
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const held = (name: string, description: string, sources: string[]) => ({ name, group: "G", description, sources });

describe("My access", () => {
  beforeEach(() => window.history.replaceState(null, "", "/my-access"));

  it("shows the Role and each Permission with its plain-English description and where it came from", async () => {
    serve({
      ...config,
      "/api/my-access": {
        body: {
          role: "admin",
          role_label: "Admin",
          permissions: ["manage_households", "view_costs"],
          held: [
            held("manage_households", "Create and edit Households and Guests.", ["role"]),
            held("view_costs", "See what the wedding costs.", ["granted"]),
          ],
        },
      },
    });
    render(<App />);

    expect(await screen.findByText("Create and edit Households and Guests.")).toBeInTheDocument();
    expect(screen.getByTestId("my-role")).toHaveTextContent("Admin");
    expect(screen.getByText("See what the wedding costs.")).toBeInTheDocument();
    expect(screen.getByText("Your Role")).toBeInTheDocument();
    expect(screen.getByText("Given to you")).toBeInTheDocument();
    expect(screen.queryByText("Each Role's default bundle")).not.toBeInTheDocument();
  });

  it("shows the Super Admin each Role's default bundle", async () => {
    serve({
      ...config,
      "/api/my-access": { body: { role: "super_admin", role_label: "Super Admin", permissions: ["view_day", "manage_people"], held: [held("view_day", "See the day view.", ["role"])] } },
      "/api/role-bundles": {
        body: {
          roles: [
            { role: "inviter", label: "Inviter", permissions: [{ name: "propose_households", group: "G", description: "Propose Households for approval." }] },
          ],
        },
      },
    });
    render(<App />);

    expect(await screen.findByText("Each Role's default bundle")).toBeInTheDocument();
    expect(await screen.findByText("Propose Households for approval.")).toBeInTheDocument();
  });
});

describe("a stale link to a screen you may not use", () => {
  it("says plainly that you don't have permission, and offers a way back", async () => {
    window.history.replaceState(null, "", "/people");
    serve({ ...config, "/api/people": { status: 403, body: { error: "forbidden" } } });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have permission to do this.");
    expect(screen.getByRole("link", { name: "See what you can do" })).toHaveAttribute("href", "/my-access");
    expect(screen.queryByLabelText("Name")).not.toBeInTheDocument();
  });
});

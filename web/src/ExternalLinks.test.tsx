import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent } from "./test-calls";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route | ((init?: RequestInit) => Route)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const found = routes[String(input)];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const access = (role: string, permissions: string[]) => ({ "/api/my-access": { body: { role, role_label: role, permissions, held: [] } } });
const muhurtham = {
  id: "c2", name: "Muhurtham", kind: "marriage", kind_label: "Marriage", city: "Bengaluru", date: "2027-02-14", start_time: "07:30",
  venue: "Seed Palace Grounds", dated: true, has_proposed_change: false, proposed_change_id: null, history: [],
};
const album = "https://photos.seed-wedding.invalid/album/muhurtham";
const links = (photo: string | null, stream: string | null) => ({
  links: {
    photo_album: photo && { url: photo, set_by: "Arvind Seedwell", set_at: "2027-01-04T09:00:00Z" },
    live_stream: stream && { url: stream, set_by: "Arvind Seedwell", set_at: "2027-01-04T09:00:00Z" },
  },
});

describe("External Links on the Ceremony screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/ceremonies/c2"));

  it("lets an Admin set the Photo Album link and shows it afterwards", async () => {
    const calls = serve({
      ...config, ...access("admin", ["manage_invitations"]),
      "/api/ceremony-kinds": { body: { kinds: [], city_suggestions: [] } },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/external-links": { body: links(null, null) },
      "/api/ceremonies/c2/external-links/photo_album": { body: links(album, null) },
    });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Assets & links" })).toBeInTheDocument();
    await userEvent.type(await screen.findByLabelText("Photo album link"), album);
    await userEvent.click(screen.getByRole("button", { name: "Set Photo album link" }));

    const put = await sent(calls, (c) => c.init?.method === "PUT");
    expect(put.path).toBe("/api/ceremonies/c2/external-links/photo_album");
    expect(JSON.parse(String(put.init?.body))).toEqual({ url: album });
    expect(await screen.findByText(/Saved/)).toBeInTheDocument();
  });

  it("shows the API's refusal in words without repeating the address", async () => {
    serve({
      ...config, ...access("admin", ["manage_invitations"]),
      "/api/ceremony-kinds": { body: { kinds: [], city_suggestions: [] } },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/external-links": { body: links(null, null) },
      "/api/ceremonies/c2/external-links/live_stream": { status: 422, body: { error: "invalid_link" } },
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Live stream link"), "http://nope.example.invalid/x");
    await userEvent.click(screen.getByRole("button", { name: "Set Live stream link" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/https/);
    expect(alert).not.toHaveTextContent("nope.example");
  });

  it("clears a link", async () => {
    const calls = serve({
      ...config, ...access("admin", ["manage_invitations"]),
      "/api/ceremony-kinds": { body: { kinds: [], city_suggestions: [] } },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/external-links": { body: links(album, null) },
      "/api/ceremonies/c2/external-links/photo_album": { body: links(null, null) },
    });
    render(<App />);

    expect(await screen.findByLabelText("Photo album link")).toHaveValue(album);
    await userEvent.click(screen.getByRole("button", { name: "Clear Photo album link" }));
    const del = await sent(calls, (c) => c.init?.method === "DELETE");
    expect(del.path).toBe("/api/ceremonies/c2/external-links/photo_album");
  });

  it("shows an Inviter the links read-only with a copy button and no form", async () => {
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    serve({
      ...config, ...access("inviter", ["send_to_circle"]),
      "/api/ceremony-kinds": { body: { kinds: [], city_suggestions: [] } },
      "/api/ceremonies/c2": { body: muhurtham },
      "/api/ceremonies/c2/external-links": { body: links(album, null) },
    });
    render(<App />);

    expect(await screen.findByText(album)).toBeInTheDocument();
    expect(screen.queryByLabelText("Photo album link")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Set/ })).not.toBeInTheDocument();
    expect(screen.getByText("No Live stream link has been added.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Copy Photo album link" }));
    expect(writeText).toHaveBeenCalledWith(album);
  });

  it("shows a Coordinator nothing and asks the API for nothing", async () => {
    const calls = serve({
      ...config, ...access("coordinator", []),
      "/api/ceremony-kinds": { body: { kinds: [], city_suggestions: [] } },
      "/api/ceremonies/c2": { body: muhurtham },
    });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Muhurtham" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Assets & links" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.includes("external-links"))).toBe(false);
  });
});

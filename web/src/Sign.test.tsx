import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Handler = (init?: RequestInit) => { status?: number; body?: unknown };

function serve(routes: Record<string, Handler>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const handler = routes[String(input)];
    if (!handler) return new Response("not found", { status: 404 });
    const { status = 200, body = {} } = handler(init);
    return new Response(status === 401 ? null : JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const me = { id: "u1", name: "Meera Seedwell", email: "meera.seedwell@seed.invalid", role: "super_admin" };

async function askForCode(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Your email"), me.email);
  await user.click(screen.getByRole("button", { name: "Send code" }));
}

describe("sign-in", () => {
  beforeEach(() => window.history.replaceState(null, "", "/sign-in?next=%2Fstatus"));

  it("takes a numeric one-time-code field and returns to the page you wanted", async () => {
    const user = userEvent.setup();
    serve({
      "/api/auth/code": () => ({ body: { ok: true } }),
      "/api/auth/verify": () => ({ body: me }),
      "/config.json": () => ({ body: { environment: "dev", release: "x", apiBase: "/api" } }),
      "/api/health": () => ({ body: { database: "ok", schema_revision: "0002" } }),
    });
    render(<App />);

    await askForCode(user);
    const code = await screen.findByLabelText("6-digit code");
    expect(code).toHaveAttribute("inputmode", "numeric");
    expect(code).toHaveAttribute("autocomplete", "one-time-code");
    await user.type(code, "123456");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(window.location.pathname).toBe("/status"));
  });

  it("hands a docs link back to the server after sign-in, so the Docs Pass can be issued", async () => {
    const user = userEvent.setup();
    const next = "/api/auth/docs-pass?next=%2Fmanuals%2Fadmin%2F";
    window.history.replaceState(null, "", `/sign-in?next=${encodeURIComponent(next)}`);
    const assign = vi.fn();
    const here = window.location;
    vi.stubGlobal("location", { ...here, search: here.search, pathname: here.pathname, assign });
    serve({
      "/api/auth/code": () => ({ body: { ok: true } }),
      "/api/auth/verify": () => ({ body: me }),
    });
    render(<App />);

    await askForCode(user);
    await user.type(await screen.findByLabelText("6-digit code"), "123456");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(assign).toHaveBeenCalledWith(next));
    vi.unstubAllGlobals();
  });

  it.each([
    ["wrong", "isn't right"],
    ["expired", "has expired"],
    ["used", "already used"],
    ["locked", "Too many wrong tries"],
  ])("says clearly when a code is %s and lets you ask for a new one", async (error, words) => {
    const user = userEvent.setup();
    const fetchMock = serve({
      "/api/auth/code": () => ({ body: { ok: true } }),
      "/api/auth/verify": () => ({ status: 400, body: { error } }),
    });
    render(<App />);
    await askForCode(user);
    await user.type(await screen.findByLabelText("6-digit code"), "123456");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(words);

    await user.click(screen.getByRole("button", { name: "Send a new code" }));
    expect(await screen.findByRole("status")).toHaveTextContent("new code");
    expect(fetchMock.mock.calls.filter(([url]) => url === "/api/auth/code")).toHaveLength(2);
  });

  it("is told when it has asked for too many codes", async () => {
    const user = userEvent.setup();
    serve({ "/api/auth/code": () => ({ status: 429, body: { error: "rate_limited" } }) });
    render(<App />);

    await askForCode(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many requests");
  });
});

describe("signed-in home", () => {
  it("shows who you are and signs you out", async () => {
    window.history.replaceState(null, "", "/");
    const user = userEvent.setup();
    const fetchMock = serve({
      "/api/auth/me": () => ({ body: me }),
      "/api/auth/sign-out": () => ({ body: { ok: true } }),
    });
    render(<App />);

    expect(await screen.findByText(me.name)).toBeInTheDocument();
    expect(screen.getByTestId("me-role")).toHaveTextContent("Super Admin");
    await user.click(screen.getByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(window.location.pathname).toBe("/sign-in"));
    expect(fetchMock.mock.calls.some(([url, init]) => url === "/api/auth/sign-out" && init?.method === "POST")).toBe(true);
  });

  it("sends a signed-out visitor to a staff screen to sign in and remembers the page", async () => {
    window.history.replaceState(null, "", "/my-access");
    serve({ "/api/auth/me": () => ({ status: 401 }), "/api/my-access": () => ({ status: 401 }), "/api/my-quota": () => ({ status: 401 }) });
    render(<App />);

    await waitFor(() => expect(window.location.pathname).toBe("/sign-in"));
  });
});

describe("my devices", () => {
  const devices = [
    { id: "s2", device_label: "Safari on Mac", signed_in_at: "2027-01-04T11:00:00Z", last_used_at: "2027-01-04T11:20:00Z", current: true },
    { id: "s1", device_label: "Chrome on Android", signed_in_at: "2027-01-03T09:00:00Z", last_used_at: "2027-01-04T08:00:00Z", current: false },
  ];

  it("lists my devices, marks this one, and signs out the others", async () => {
    window.history.replaceState(null, "", "/");
    const user = userEvent.setup();
    let list = devices;
    const fetchMock = serve({
      "/api/auth/me": () => ({ body: me }),
      "/api/auth/sessions": () => ({ body: { sessions: list } }),
      "/api/auth/sign-out-others": () => {
        list = devices.slice(0, 1);
        return { body: { ended: 1 } };
      },
    });
    render(<App />);

    const rows = await screen.findAllByTestId("device");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("Safari on Mac");
    expect(rows[0]).toHaveTextContent("This device");
    expect(rows[1]).toHaveTextContent("Chrome on Android");
    expect(rows[1]).not.toHaveTextContent("This device");

    await user.click(screen.getByRole("button", { name: "Sign out other devices" }));

    await waitFor(() => expect(screen.getAllByTestId("device")).toHaveLength(1));
    expect(screen.getByRole("status")).toHaveTextContent("Signed out of 1 other device");
    expect(fetchMock.mock.calls.some(([url, init]) => url === "/api/auth/sign-out-others" && init?.method === "POST")).toBe(true);
  });

  it("offers no sign-out-others button when this is the only device", async () => {
    window.history.replaceState(null, "", "/");
    serve({
      "/api/auth/me": () => ({ body: me }),
      "/api/auth/sessions": () => ({ body: { sessions: devices.slice(0, 1) } }),
    });
    render(<App />);

    await screen.findAllByTestId("device");
    expect(screen.queryByRole("button", { name: "Sign out other devices" })).not.toBeInTheDocument();
    expect(screen.getByText("This is the only device you're signed in on.")).toBeInTheDocument();
  });
});

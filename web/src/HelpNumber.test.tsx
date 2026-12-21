import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { clearBundles } from "./guest/i18n";
import { phoneText } from "./helpNumber";
import { sent } from "./test-calls";

// Spec 5.1 (#273): the Help Number, set in the Setup Panel and shown where a Guest gets stuck.

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route | ((init?: RequestInit) => Route)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const found = routes[String(input)];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response(JSON.stringify({ error: "not_found" }), { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const access = (permissions: string[]) => ({ "/api/my-access": { body: { role: "admin", role_label: "Admin", permissions, held: [] } } });
const SEEMA = { name: "Seema Helpwell", phone: "+919000000999" };

describe("the Help Number in the Setup Panel", () => {
  beforeEach(() => window.history.replaceState(null, "", "/help-number"));

  it("is a Setup section for Manage Setup holders", async () => {
    window.history.replaceState(null, "", "/setup");
    serve({ ...config, ...access(["manage_setup"]), "/api/ceremonies": { body: { ceremonies: [], first_ceremony_date: null, undated_count: 0 } } });
    render(<App />);

    expect(await screen.findByRole("link", { name: /Help Number/ })).toHaveAttribute("href", "/help-number");
  });

  it("shows the current Help Number and saves a new one", async () => {
    const calls = serve({
      ...config,
      ...access(["manage_setup"]),
      "/api/settings/help-number": (init) => (init?.method === "PUT" ? { body: { name: "Ravi Helpkumar", phone: "+919845012345" } } : { body: SEEMA }),
    });
    render(<App />);

    const name = await screen.findByLabelText("Name");
    await vi.waitFor(() => expect(name).toHaveValue("Seema Helpwell"));
    expect(screen.getByLabelText("Phone number")).toHaveValue("+91 90000 00999");
    await userEvent.clear(name);
    await userEvent.type(name, "Ravi Helpkumar");
    await userEvent.clear(screen.getByLabelText("Phone number"));
    await userEvent.type(screen.getByLabelText("Phone number"), "98450 12345");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    const put = await sent(calls, (c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put.init?.body))).toEqual({ name: "Ravi Helpkumar", phone: "98450 12345" });
    expect(await screen.findByRole("status")).toHaveTextContent("Saved. Guests now see Ravi Helpkumar, +91 98450 12345.");
  });

  it("clears it", async () => {
    const calls = serve({
      ...config,
      ...access(["manage_setup"]),
      "/api/settings/help-number": (init) => (init?.method === "PUT" ? { body: {} } : { body: SEEMA }),
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Clear" }));

    const put = await sent(calls, (c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put.init?.body))).toEqual({ name: null, phone: null });
    expect(await screen.findByRole("status")).toHaveTextContent("Cleared. Guests see no Help Number.");
    expect(screen.getByLabelText("Name")).toHaveValue("");
  });

  it("says what is wrong with a phone number it can't use", async () => {
    serve({
      ...config,
      ...access(["manage_setup"]),
      "/api/settings/help-number": (init) => (init?.method === "PUT" ? { status: 422, body: { error: "invalid_phone" } } : { body: {} }),
    });
    render(<App />);

    await userEvent.type(await screen.findByLabelText("Name"), "Ravi");
    await userEvent.type(screen.getByLabelText("Phone number"), "12");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That phone number can't be used");
  });

  it("tells a person without Manage Setup they don't have permission", async () => {
    serve({ ...config, ...access(["manage_households"]) });
    render(<App />);

    expect(await screen.findByText(/You don't have permission to do this/)).toBeInTheDocument();
  });
});

describe("phoneText", () => {
  it("writes an Indian number in the usual groups and leaves others as they are", () => {
    expect(phoneText("+919845012345")).toBe("+91 98450 12345");
    expect(phoneText("+447700900123")).toBe("+447700900123");
  });
});

describe("the link-not-found page", () => {
  beforeEach(() => {
    clearBundles();
    window.history.replaceState(null, "", `/h#${"Ab".repeat(11)}`);
  });

  it("shows the Help Number as a tap-to-call line", async () => {
    serve({ ...config, "/api/help-number": { body: SEEMA } });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "This link doesn't work" })).toBeInTheDocument();
    const call = await screen.findByRole("link", { name: "+91 90000 00999" });
    expect(call).toHaveAttribute("href", "tel:+919000000999");
    expect(call.closest("p")).toHaveTextContent("Can't get in? Call Seema Helpwell on +91 90000 00999.");
  });

  it("leaves the line out when no Help Number is set", async () => {
    const calls = serve({ ...config, "/api/help-number": { body: {} } });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "This link doesn't work" })).toBeInTheDocument();
    await vi.waitFor(() => expect(calls.some((c) => c.path === "/api/help-number")).toBe(true));
    expect(screen.queryByText(/Can't get in/)).not.toBeInTheDocument();
  });

  it("is in the language the address asks for", async () => {
    window.history.replaceState(null, "", `/h?lang=kn#${"Ab".repeat(11)}`);
    serve({
      ...config,
      "/api/help-number": { body: SEEMA },
      "/api/translations/kn": { body: { "link.not_found.title": "[ಕ] This link doesn't work", "help_number.line": "[ಕ] Can't get in? Call {name} on {phone}." } },
    });
    render(<App />);

    expect(await screen.findByRole("heading", { name: "[ಕ] This link doesn't work" })).toBeInTheDocument();
    expect((await screen.findByRole("link", { name: "+91 90000 00999" })).closest("p")).toHaveTextContent("[ಕ] Can't get in? Call Seema Helpwell");
    expect(document.documentElement.lang).toBe("kn");
  });
});

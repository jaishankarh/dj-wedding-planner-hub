import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { sent, type Call } from "../test-calls";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const r = routes[`${init?.method ?? "GET"} ${String(input)}`] ?? routes[String(input)];
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const field = (name: string, english: string, required: string[], dflt = english) => ({
  name, english, default: dflt, required, max_length: 300, one_line: name === "subject",
});
const fields = [
  field("subject", "Our wedding invitation", []),
  field("greeting", "Dear {household_name},", ["household_name"]),
  field("intro", "With joy, we invite you to:\n{ceremonies}", ["ceremonies"]),
  field("link", "Your page:\n{link}", ["link"]),
  field("signoff", "With love,\n{sender_name}", ["sender_name"]),
];
const overview = { version: "0123456789ab", fields, households: [{ id: "h1", name: "Rao family" }] };
const shown = (language: string, text: string, stale = false) => ({
  language, preferred_language: "kn", subject: `Subject ${language}`, text, message_version: "0123456789ab",
  fields: fields.map((f) => ({ name: f.name, key: `key.${f.name}`, english_changed: stale && f.name === "greeting" })),
});

const base = {
  "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } },
  "/api/my-access": { body: { role: "admin", permissions: ["manage_invitations", "edit_translations"] } },
  "/api/invitation-message": { body: overview },
  "/api/households/h1/invitation-message/preview": { body: shown("kn", "[ಕ] Dear Rao family {household_link}", true) },
  "/api/households/h1/invitation-message/preview?language=ta": { body: shown("ta", "[த] Dear Rao family") },
};

describe("Invitation Message settings", () => {
  beforeEach(() => window.history.replaceState(null, "", "/invitation-message"));

  it("previews a Household in its language, then another, and links to the translation to correct", async () => {
    serve(base);
    render(<App />);
    const user = userEvent.setup();

    await user.selectOptions(await screen.findByLabelText("Household to preview"), "h1");
    expect(await screen.findByText(/\[ಕ\] Dear Rao family/)).toHaveAttribute("lang", "kn");
    expect(screen.getByRole("alert")).toHaveTextContent("Greeting");
    expect(screen.getByRole("link", { name: "Correct the greeting" })).toHaveAttribute("href", "/translations?q=key.greeting");

    await user.click(screen.getByRole("button", { name: "Tamil" }));
    expect(await screen.findByText("[த] Dear Rao family")).toHaveAttribute("lang", "ta");
  });

  it("saves all the wording and says which placeholder is missing", async () => {
    const calls = serve({
      ...base,
      "PUT /api/invitation-message": { status: 422, body: { error: "invalid_request", fields: { greeting: "missing_placeholder" } } },
    });
    render(<App />);
    const user = userEvent.setup();

    const greeting = await screen.findByLabelText("Greeting");
    await user.clear(greeting);
    await user.type(greeting, "Hello");
    await user.click(screen.getByRole("button", { name: "Save wording" }));

    const put = await sent(calls, (c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put.init?.body)).wording.greeting).toBe("Hello");
    expect(await screen.findByText("Keep {household_name} in this line.")).toBeInTheDocument();
  });

  it("says no permission", async () => {
    serve({ ...base, "/api/invitation-message": { status: 403 } });
    render(<App />);

    expect(await screen.findByText(/don't have permission/i)).toBeInTheDocument();
  });
});

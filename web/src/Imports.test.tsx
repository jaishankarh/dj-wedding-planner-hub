import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

type Reply = { status?: number; body?: unknown };

function serve(routes: Record<string, Reply | ((init?: RequestInit) => Reply)>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, init });
      const key = Object.keys(routes).find((k) => url === k || url.startsWith(`${k}?`));
      const found = key ? routes[key] : undefined;
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

const summary = { households: { create: 1, update: 0, skip: 0, error: 1 }, guests: 2 };
const preview = {
  id: "b1", summary, page: 1, page_size: 50, total: 2,
  households: [
    { name: "Bad phone household", action: "error", default_side: "groom", guests: [], contacts: [], errors: [{ row: 3, field: "phone", code: "invalid_phone" }] },
    { name: "Rao family Mysuru", action: "create", default_side: "bride", guests: [{ name: "Suresh Rao", side: "bride", row: 2 }, { name: "Padma Rao", side: "bride", row: 3 }], contacts: [{ kind: "phone", value: "+919845012345", row: 2 }], errors: [] },
  ],
};
const csv = new File(["Household name,Guest name,Side,phone,email\nRao,Suresh,bride,,\n"], "list.csv", { type: "text/csv" });

describe("Imports", () => {
  beforeEach(() => window.history.replaceState(null, "", "/imports"));

  it("uploads a CSV, shows the summary with errors first and the row's reason, then applies", async () => {
    const calls = serve({
      "/api/imports": { status: 201, body: { id: "b1", status: "previewed", summary } },
      "/api/imports/b1/preview": { body: preview },
      "/api/imports/b1/apply": { body: { id: "b1", status: "applied", households_created: 1, guests_created: 2 } },
    });
    render(<App />);

    await userEvent.upload(await screen.findByLabelText("Guest list (CSV file)"), csv);

    expect(await screen.findByTestId("summary")).toHaveTextContent("1 to create (2 Guests) · 1 with errors, left out");
    const [first, second] = screen.getAllByTestId("planned");
    expect(first).toHaveTextContent("Bad phone household");
    expect(first).toHaveTextContent("Row 3: Phone isn't a valid phone number");
    expect(second).toHaveTextContent("Suresh Rao");
    expect(second).toHaveTextContent("Padma Rao");
    const sent = calls.find((c) => c.url === "/api/imports")!;
    expect(String(sent.init?.body)).toContain('name="file"');
    expect((sent.init?.headers as Record<string, string>)["Content-Type"]).toMatch(/^multipart\/form-data; boundary=/);

    await userEvent.click(screen.getByRole("button", { name: "Apply" }));

    expect(await screen.findByRole("status")).toHaveTextContent("1 Households and 2 Guests were added.");
  });

  it("cancels a preview and says nothing was saved", async () => {
    serve({
      "/api/imports": { status: 201, body: { id: "b1", status: "previewed", summary } },
      "/api/imports/b1/preview": { body: preview },
      "/api/imports/b1/cancel": { body: { id: "b1", status: "cancelled" } },
    });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV file)"), csv);
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Nothing was saved");
  });

  it("explains a refused file in plain words", async () => {
    serve({ "/api/imports": { status: 422, body: { error: "invalid_file", reason: "wrong_headings" } } });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV file)"), csv);

    expect(await screen.findByRole("alert")).toHaveTextContent("Household name, Guest name, Side, phone, email");
  });

  it("shows the fixed no-permission message to someone without Import Households", async () => {
    serve({ "/api/imports": { status: 403, body: { error: "forbidden" } } });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV file)"), csv);

    expect(await screen.findByText(/You don't have permission/)).toBeInTheDocument();
  });

  it("links to Import from Households only for holders of the Permission", async () => {
    window.history.replaceState(null, "", "/households");
    serve({
      "/api/households": { body: { households: [], total: 0 } },
      "/api/my-access": { body: { role: "admin", permissions: ["import_households"], held: [] } },
    });
    render(<App />);

    expect(await screen.findByRole("link", { name: "Import a guest list" })).toHaveAttribute("href", "/imports");
  });

  it("names the row, the field and the allowed values for a bad choice, and shows warnings, details and filters with counts", async () => {
    const detailed = {
      ...preview, summary: { households: { create: 1, update: 0, skip: 0, error: 1 }, guests: 2 },
      households: [
        { name: "Odd diet", action: "error", default_side: "groom", preferred_channel: null, preferred_language: "en", guests: [], contacts: [], warnings: [],
          errors: [
            { row: 4, field: "diet", code: "invalid_diet", allowed: ["veg", "non_veg", "jain"] },
            { row: 4, field: "phone_2", code: "invalid_phone" },
            { row: 5, field: "preferred_language", code: "conflicting_value", allowed: [] },
            { row: 5, field: "birth_date", code: "birth_date_in_future" },
          ] },
        { name: "Shared family", action: "create", default_side: "bride", preferred_channel: "whatsapp", preferred_language: "kn",
          guests: [{ name: "Kid", side: "bride", row: 2, diet: "veg", food_needs: ["no_sugar"], access_needs: ["wheelchair"], birth_date: null, stated_age: 7, age_group: "child" }],
          contacts: [{ kind: "phone", value: "+919845012345", row: 2, field: "phone" }, { kind: "postal", value: "12 Temple Rd, Mysuru, 570002", row: 2, field: "address" }],
          warnings: [{ row: 2, field: "phone", code: "shared_contact" }], errors: [] },
      ],
    };
    const calls = serve({
      "/api/imports": { status: 201, body: { id: "b1", status: "previewed", summary } },
      "/api/imports/b1/preview": { body: detailed },
    });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV file)"), csv);

    const [bad, shared] = await screen.findAllByTestId("planned");
    expect(bad).toHaveTextContent("Row 4: Diet isn't one of: veg, non veg, jain");
    expect(bad).toHaveTextContent("Row 4: Phone 2 isn't a valid phone number");
    expect(bad).toHaveTextContent("Row 5: Preferred language differs from an earlier row of this Household");
    expect(bad).toHaveTextContent("Row 5: Birth date is in the future");
    expect(shared).toHaveTextContent("Row 2: Phone is also used by another Household in this file");
    expect(shared).toHaveTextContent("Kid · child · veg · no sugar · wheelchair");
    expect(shared).toHaveTextContent("12 Temple Rd, Mysuru, 570002");
    expect(shared).toHaveTextContent("WhatsApp · Kannada");
    expect(screen.getByRole("button", { name: "Error (1)" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Update (0)" }));
    expect(calls.some((c) => c.url.includes("action=update"))).toBe(true);
  });
});

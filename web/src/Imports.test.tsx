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

    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);

    expect(await screen.findByTestId("summary")).toHaveTextContent("1 to create (2 Guests) · 1 with errors, left out");
    const [first, second] = screen.getAllByTestId("planned");
    expect(first).toHaveTextContent("Bad phone household");
    expect(first).toHaveTextContent("Row 3: Phone isn't a valid phone number");
    expect(second).toHaveTextContent("Suresh Rao, Padma Rao");
    const sent = calls.find((c) => c.url === "/api/imports")!;
    expect(new TextDecoder().decode(sent.init?.body as Uint8Array)).toContain('name="file"');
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
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Nothing was saved");
  });

  it.each([
    ["macro_enabled", "has macros"],
    ["old_excel_format", "old Excel file"],
    ["password_protected", "password-protected"],
    ["too_many_rows", "more than 5,000 rows"],
  ])("explains a refused file (%s) in plain words", async (reason, words) => {
    serve({ "/api/imports": { status: 422, body: { error: "invalid_file", reason } } });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);

    expect(await screen.findByRole("alert")).toHaveTextContent(words);
  });

  const fields = [
    { key: "household_name", label: "Household name", required: true }, { key: "guest_name", label: "Guest name", required: true },
    { key: "side", label: "Side", required: false }, { key: "phone", label: "phone", required: false },
  ];
  const sheetOf = (name: string, suggested: Record<string, number>, extra = {}) => ({
    name, hidden: false, problem: null, headings: ["Family", "Name", "Health"], rows: 2, sample: [["Rao", "Suresh", "Diabetic"]], from_saved: false, suggested, ...extra,
  });
  const xlsx = new File([new Uint8Array([80, 75, 3, 4])], "family.xlsx");

  it("chooses a sheet, matches the columns from the suggestion, needs both names, then shows the preview", async () => {
    const calls = serve({
      "/api/imports": { status: 201, body: { id: "b1", status: "uploaded", fields, sheets: [sheetOf("Groom", { household_name: 0, guest_name: 1 }), sheetOf("Old list", {}, { hidden: true })] } },
      "/api/imports/b1/mapping": { body: { id: "b1", status: "previewed", summary } },
      "/api/imports/b1/preview": { body: preview },
    });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), xlsx);

    expect(await screen.findByRole("heading", { name: "Which sheet?" })).toBeInTheDocument();
    expect(screen.getByText("hidden")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Old list/ }));
    const show = screen.getByRole("button", { name: "Show the preview" });
    expect(show).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("Still needed: Household name and Guest name.");
    await userEvent.click(screen.getByRole("button", { name: "Other sheet" }));
    await userEvent.click(screen.getByRole("button", { name: /Groom/ }));

    expect(screen.getByLabelText("Meaning of Family")).toHaveValue("household_name");
    expect(screen.getByLabelText("Meaning of Name")).toHaveValue("guest_name");
    expect(screen.getByLabelText("Meaning of Health")).toHaveValue(""); // never suggested
    await userEvent.selectOptions(screen.getByLabelText("Meaning of Health"), "side");
    await userEvent.selectOptions(screen.getByLabelText("Meaning of Name"), "household_name"); // moves it off Family
    expect(screen.getByLabelText("Meaning of Family")).toHaveValue("");
    await userEvent.selectOptions(screen.getByLabelText("Meaning of Name"), "guest_name");
    await userEvent.selectOptions(screen.getByLabelText("Meaning of Family"), "household_name");
    await userEvent.selectOptions(screen.getByLabelText("Meaning of Health"), "");
    await userEvent.click(screen.getByRole("button", { name: "Show the preview" }));

    expect(await screen.findByTestId("summary")).toHaveTextContent("1 to create");
    const sent = calls.find((c) => c.url === "/api/imports/b1/mapping")!;
    expect(JSON.parse(String(sent.init?.body))).toEqual({ sheet: "Groom", mapping: { household_name: 0, guest_name: 1 } });
  });

  it("goes straight to the mapping for a one-sheet file and says what the API refused", async () => {
    serve({
      "/api/imports": { status: 201, body: { id: "b1", status: "uploaded", fields, sheets: [sheetOf("", { household_name: 0, guest_name: 1 })] } },
      "/api/imports/b1/mapping": { status: 422, body: { error: "invalid_request", fields: { guest_name: "not_mapped" } } },
    });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);
    await userEvent.click(await screen.findByRole("button", { name: "Show the preview" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Guest name needs a column.");
  });

  it("shows the fixed no-permission message to someone without Import Households", async () => {
    serve({ "/api/imports": { status: 403, body: { error: "forbidden" } } });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);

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
});

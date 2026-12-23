import { render, screen, within } from "@testing-library/react";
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
    expect(second).toHaveTextContent("Suresh Rao");
    expect(second).toHaveTextContent("Padma Rao");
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

  it("refuses a file over 4 MB in the browser, before sending anything, and points to links", async () => {
    const calls = serve({ "/api/imports": { status: 201, body: {} } });
    render(<App />);
    const big = new File([new Uint8Array(4 * 1024 * 1024 + 1)], "big.xlsx");
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), big);

    expect(await screen.findByRole("alert")).toHaveTextContent("over 4 MB");
    expect(calls.some((c) => c.url === "/api/imports" && c.init?.method === "POST")).toBe(false);
  });

  it("sends a file just under 4 MB", async () => {
    const calls = serve({ "/api/imports": { status: 422, body: { error: "invalid_file", reason: "empty_file" } } });
    render(<App />);
    const ok = new File([new Uint8Array(4 * 1024 * 1024)], "ok.xlsx");
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), ok);

    expect(await screen.findByRole("alert")).toHaveTextContent("empty");
    expect(calls.some((c) => c.url === "/api/imports" && c.init?.method === "POST")).toBe(true);
  });

  it("shows the same message when the API answers 413", async () => {
    serve({ "/api/imports": { status: 413, body: { error: "file_too_large" } } });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);

    expect(await screen.findByRole("alert")).toHaveTextContent("over 4 MB");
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
    // The mapping step sends the file again, with the sheet and the mapping as text parts (the API keeps no cells).
    const body = new TextDecoder().decode(sent.init?.body as Uint8Array);
    expect(body).toContain('name="file"; filename="family.xlsx"');
    expect(body).toMatch(/name="sheet"\r\n\r\nGroom\r\n/);
    expect(JSON.parse(/name="mapping"\r\n\r\n(.*)\r\n/.exec(body)![1])).toEqual({ household_name: 0, guest_name: 1 });
  });

  it("names every field in sentence case, whatever casing the API's label has", async () => {
    serve({ "/api/imports": { status: 201, body: { id: "b1", status: "uploaded", fields, sheets: [sheetOf("", { household_name: 0 })] } } });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), xlsx);

    const options = within(await screen.findByLabelText("Meaning of Family")).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Ignore this column", "Household name (needed)", "Guest name (needed)", "Side", "Phone"]);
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
          warnings: [{ row: 2, field: "phone", code: "shared_contact" }, { row: 2, field: "household_name", code: "same_name_exists" }], errors: [] },
      ],
    };
    const calls = serve({
      "/api/imports": { status: 201, body: { id: "b1", status: "previewed", summary } },
      "/api/imports/b1/preview": { body: detailed },
    });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);

    const [bad, shared] = await screen.findAllByTestId("planned");
    expect(bad).toHaveTextContent("Row 4: Diet isn't one of: veg, non veg, jain");
    expect(bad).toHaveTextContent("Row 4: Phone 2 isn't a valid phone number");
    expect(bad).toHaveTextContent("Row 5: Preferred language differs from an earlier row of this Household");
    expect(bad).toHaveTextContent("Row 5: Birth date is in the future");
    expect(shared).toHaveTextContent("Row 2: Phone is also used by another Household in this file");
    expect(shared).toHaveTextContent("A Household with this name already exists but shares no phone or email");
    expect(shared).toHaveTextContent("Kid · child · veg · no sugar · wheelchair");
    expect(shared).toHaveTextContent("12 Temple Rd, Mysuru, 570002");
    expect(shared).toHaveTextContent("WhatsApp · Kannada");
    expect(screen.getByRole("button", { name: "Error (1)" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Update (0)" }));
    expect(calls.some((c) => c.url.includes("action=update"))).toBe(true);
  });

  it("shows an Update as old → new per field and a Skip as unchanged, with the counts", async () => {
    const mixed = {
      id: "b2", total: 2, page: 1, page_size: 50,
      summary: { households: { create: 0, update: 1, skip: 1, error: 0 }, guests: 3, guest_actions: { create: 1, update: 1, skip: 1 } },
      households: [
        {
          name: "Rao family Mysuru", action: "update", default_side: "bride", guests: [], contacts: [], errors: [],
          match: { id: "h1", name: "Rao family Mysuru" },
          changes: {
            household: { preferred_language: ["en", "kn"] },
            contacts: [{ kind: "phone", value: "+919845055555" }],
            guests: [
              { action: "update", name: "Padma Rao", row: 3, changes: { diet: ["non_veg", "jain"] } },
              { action: "create", name: "Kavya Rao", row: 4, changes: {} },
            ],
          },
        },
        { name: "Iyer household", action: "skip", default_side: "groom", guests: [{ name: "Gopal Iyer", side: "groom", row: 5 }], contacts: [], errors: [] },
      ],
    };
    serve({
      "/api/imports": { status: 201, body: { id: "b2", status: "previewed", summary: mixed.summary } },
      "/api/imports/b2/preview": { body: mixed },
    });
    render(<App />);

    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);

    expect(await screen.findByTestId("summary")).toHaveTextContent("0 to create · 1 to update · 1 unchanged");
    const [update, skip] = screen.getAllByTestId("planned");
    expect(update).toHaveTextContent("Preferred language: English → Kannada");
    expect(update).toHaveTextContent("New phone: +919845055555");
    expect(update).toHaveTextContent("Padma Rao");
    expect(update).toHaveTextContent("Diet: non veg → jain");
    expect(update).toHaveTextContent("New Guest: Kavya Rao");
    expect(skip).toHaveTextContent("nothing to change");
    expect(screen.getByRole("button", { name: "Apply" })).toBeEnabled();
  });

  it("says who each Household is proposed by, what waits, what is accepted, merged or over Quota", async () => {
    const none = { household: {}, contacts: [], guests: [] };
    const base = { default_side: "bride", guests: [], contacts: [], errors: [], warnings: [], changes: none };
    const nikhil = { email: "nikhil@example.test", row: 2, name: "Nikhil Fakename" };
    const planned = {
      id: "b3", total: 9, page: 1, page_size: 50, summary: { households: { create: 2, update: 2, skip: 1, error: 4 }, guests: 5 },
      households: [
        { ...base, name: "Over", action: "error", proposer: nikhil, errors: [{ row: 7, field: "proposer", code: "over_quota", quota: 20, used: 20 }] },
        { ...base, name: "Nobody", action: "error", proposer: { ...nikhil, name: null }, errors: [{ row: 8, field: "proposer", code: "unknown_proposer" }] },
        { ...base, name: "Not mine", action: "error", proposer: nikhil, errors: [{ row: 9, field: "status", code: "cannot_accept_for_proposer" }, { row: 9, field: "status", code: "invalid_status", allowed: ["proposed", "accepted"] }] },
        { ...base, name: "Twice", action: "error", proposer: nikhil, errors: [{ row: 10, field: "household", code: "already_proposed", matches: [{ name: "Kelkar family" }] }] },
        { ...base, name: "Waits", action: "create", proposer: nikhil, status: "proposed", accepts: false, warnings: [{ row: 2, field: "phone", code: "shared_with_accepted", households: ["Kelkar parents"] }] },
        { ...base, name: "Accepted", action: "create", proposer: nikhil, status: "accepted", accepts: true },
        { ...base, name: "Merges", action: "update", proposer: nikhil, accepts: false, merge: { name: "Kelkar family", proposers: ["Rohan Makebelieve"], several: false } },
        { ...base, name: "Decides", action: "update", proposer: nikhil, status: "accepted", accepts: true },
        { ...base, name: "Elsewhere", action: "skip", proposer: nikhil, warnings: [{ row: 6, field: "household", code: "proposal_not_yours" }] },
      ],
    };
    serve({
      "/api/imports": { status: 201, body: { id: "b3", status: "previewed", summary: planned.summary } },
      "/api/imports/b3/preview": { body: planned },
      "/api/imports/b3/apply": { body: { id: "b3", status: "applied", households_created: 2, households_proposed: 1, households_updated: 2, guests_created: 3 } },
    });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);

    const [over, nobody, notMine, twice, waits, accepted, merges, decides, elsewhere] = await screen.findAllByTestId("planned");
    expect(over).toHaveTextContent("Row 7: this would take the proposer over their Invitation Quota (20 of 20 Households used");
    expect(nobody).toHaveTextContent("Row 8: Proposer isn't the staff email of anyone in the app");
    expect(notMine).toHaveTextContent("Row 9: Status is Accepted, but you can't accept for this proposer");
    expect(notMine).toHaveTextContent("Row 9: Status isn't one of: proposed, accepted");
    expect(twice).toHaveTextContent("Row 10: this proposer already proposed a Household with the same phone or email (Kelkar family)");
    expect(waits).toHaveTextContent("Proposed by Nikhil Fakename: waits for Acceptance");
    expect(waits).toHaveTextContent("Row 2: Phone is also used by Kelkar parents, already accepted");
    expect(accepted).toHaveTextContent("Accepted for Nikhil Fakename");
    expect(merges).toHaveTextContent("Same phone or email as Kelkar family, proposed by Rohan Makebelieve. The two are merged into one Household; a Guest or Contact already there isn't added twice.");
    expect(decides).toHaveTextContent("Accepts the proposal of Nikhil Fakename");
    expect(elsewhere).toHaveTextContent("waiting for another Admin");
    expect(elsewhere).not.toHaveTextContent("exactly like this");

    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByRole("status")).toHaveTextContent("2 Households and 3 Guests were added. 1 of them waits for Acceptance. 2 Households were updated.");
  });

  it("offers to preview again when Apply says the preview is stale, and writes nothing", async () => {
    let again = false;
    const calls = serve({
      "/api/imports": { status: 201, body: { id: "b1", status: "previewed", summary } },
      "/api/imports/b1/preview": { body: preview },
      "/api/imports/b1/apply": { status: 409, body: { error: "stale_preview" } },
      "/api/imports/b1/mapping": () => { again = true; return { body: { id: "b1", status: "previewed", summary } }; },
    });
    render(<App />);
    await userEvent.upload(await screen.findByLabelText("Guest list (CSV or Excel file)"), csv);
    await userEvent.click(await screen.findByRole("button", { name: "Apply" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("nothing was saved");
    expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Preview again" }));

    expect(await screen.findByRole("button", { name: "Apply" })).toBeEnabled();
    expect(again).toBe(true);
    const sent = calls.find((c) => c.url === "/api/imports/b1/mapping")!;
    expect(JSON.parse(String(sent.init?.body))).toEqual({ repeat: true });
  });

  it("lists Past imports with who, when, file name and counts", async () => {
    serve({
      "/api/imports": (init) =>
        init?.method === "POST" ? { status: 201, body: {} } : {
          body: {
            imports: [
              {
                id: "p1", status: "applied", file_kind: "csv", file_name: "master-list.csv", uploaded_by: { id: "u1", name: "Lakshmi Testrao" },
                created_at: "2026-12-20T05:30:00+00:00", applied_at: "2026-12-20T05:31:00+00:00",
                summary: { households: { create: 2, update: 1, skip: 0, error: 0 }, guests: 5, applied: { households_created: 2, households_updated: 1, guests_created: 4, guests_updated: 1 } },
              },
            ],
          },
        },
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Past imports" }));

    const row = await screen.findByTestId("past-import");
    expect(row).toHaveTextContent("master-list.csv");
    expect(row).toHaveTextContent("Applied");
    expect(row).toHaveTextContent("Lakshmi Testrao");
    expect(row).toHaveTextContent("2 created · 1 updated · 5 Guests written");
  });
});

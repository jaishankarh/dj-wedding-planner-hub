import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

// Contacts on the Household screen, the Preferred Channel warning, the "can't be reached" filter,
// Household removal and the history screen (Spec 2.1, #136).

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

const phone = { id: "c1", kind: "phone", value: "+919845012345", apps: ["whatsapp", "signal"], address_lines: null, city: null, postal_code: null, country: null, owner_guest_id: "g1", shared_with: [{ id: "h2", name: "Rao son, Bengaluru" }] };
const postal = { id: "c2", kind: "postal", value: null, apps: [], address_lines: "12 Temple Road", city: "Mysuru", postal_code: "570004", country: "IN", owner_guest_id: null, shared_with: [] };
const household = {
  id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: "email", home_city: "Mysuru",
  created_at: "2027-01-04T09:00:00+00:00", removed: false,
  guests: [{ id: "g1", name: "Suresh Rao", side: "bride", diet: null, food_needs: [], access_needs: [], staff_note: null, origin: "staff" }],
  contacts: [phone, postal],
  warnings: ["unreachable_on_preferred_channel"],
};

describe("Contacts on a Household", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1"));

  it("shows each Contact, who it belongs to, who else has it, and the Preferred Channel warning", async () => {
    serve({ "/api/households/h1": { body: household } });
    render(<App />);

    const contacts = await screen.findAllByTestId("contact");
    expect(contacts[0]).toHaveTextContent("+91 98450 12345");
    expect(contacts[0]).toHaveTextContent("WhatsApp · Signal");
    expect(contacts[0]).toHaveTextContent("Suresh Rao's own");
    expect(contacts[0]).toHaveTextContent("Also a Contact of 1 other Household: Rao son, Bengaluru");
    expect(contacts[1]).toHaveTextContent("12 Temple Road, Mysuru 570004");
    expect(contacts[1]).toHaveTextContent("The Household's");
    expect(screen.getByRole("status")).toHaveTextContent("Can't be reached by Email: add an email address");
  });

  it("badges an email address that bounces or was marked as spam, and says what to do", async () => {
    const email = { ...postal, id: "c3", kind: "email", value: "rao@seed.invalid", address_lines: null, city: null, postal_code: null, country: null, bounce_state: "bouncing" };
    serve({ "/api/households/h1": { body: { ...household, contacts: [email, { ...email, id: "c4", value: "son@seed.invalid", bounce_state: "complained" }, { ...email, id: "c5", value: "aunt@seed.invalid", bounce_state: "unsubscribed" }], warnings: [] } } });
    render(<App />);

    const [bouncing, complained, unsubscribed] = await screen.findAllByTestId("contact");
    expect(within(bouncing).getByTestId("bounce-badge")).toHaveTextContent("Bouncing");
    expect(bouncing).toHaveTextContent("Correct the address, or send their Invitation personally.");
    expect(within(complained).getByTestId("bounce-badge")).toHaveTextContent("Marked as spam");
    expect(within(unsubscribed).getByTestId("bounce-badge")).toHaveTextContent("Unsubscribed");
    expect(unsubscribed).toHaveTextContent("They unsubscribed");
  });

  it("adds a phone with WhatsApp ticked by default and says who else has it", async () => {
    const calls = serve({
      "/api/households/h1": { body: { ...household, contacts: [], warnings: [] } },
      "/api/households/h1/contacts": { status: 201, body: { ...household, contacts: [phone], warnings: [], contact: phone } },
    });
    render(<App />);
    const form = await screen.findByRole("form", { name: "Add a Contact" });

    await userEvent.type(within(form).getByLabelText("Phone number"), "98450 12345");
    expect(within(form).getByLabelText("WhatsApp")).toBeChecked();
    await userEvent.click(within(form).getByLabelText("Signal"));
    await userEvent.selectOptions(within(form).getByLabelText("Whose is it?"), "g1");
    await userEvent.click(within(form).getByRole("button", { name: "Add Contact" }));

    const post = await vi.waitFor(() => calls.find((c) => c.init?.method === "POST") ?? Promise.reject(new Error("no POST yet")));
    expect(JSON.parse(String(post?.init?.body))).toEqual({ kind: "phone", value: "98450 12345", apps: ["whatsapp", "signal"], owner_guest_id: "g1", how: "app" });
    expect(await screen.findByRole("status")).toHaveTextContent("Also a Contact of 1 other Household: Rao son, Bengaluru");
  });

  it("says why a Contact was refused, without repeating what was typed", async () => {
    serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/contacts": { status: 422, body: { error: "invalid_request", fields: { value: "invalid_phone" } } },
    });
    render(<App />);
    const form = await screen.findByRole("form", { name: "Add a Contact" });
    await userEvent.type(within(form).getByLabelText("Phone number"), "12");
    await userEvent.click(within(form).getByRole("button", { name: "Add Contact" }));

    expect(await within(form).findByRole("alert")).toHaveTextContent(
      "Phone number isn't a phone number we can use. A number outside India needs its + country code.",
    );
  });

  it("adds a postal address in India by default with a PIN, or abroad with its country and postal code", async () => {
    const london = { ...postal, id: "c4", address_lines: "9 Invented Mews", city: "London", postal_code: "SW1A 1AA", country: "GB" };
    const calls = serve({
      "/api/households/h1": { body: { ...household, contacts: [] } },
      "/api/households/h1/contacts": { status: 201, body: { ...household, contacts: [london], contact: london } },
    });
    render(<App />);
    const form = await screen.findByRole("form", { name: "Add a Contact" });
    await userEvent.selectOptions(within(form).getByLabelText("Kind"), "postal");

    expect(within(form).getByLabelText("Country")).toHaveValue("IN");
    expect(within(form).getByLabelText("PIN code")).toBeInTheDocument();
    await userEvent.type(within(form).getByLabelText("Address"), "9 Invented Mews");
    await userEvent.type(within(form).getByLabelText("City"), "London");
    await userEvent.selectOptions(within(form).getByLabelText("Country"), "GB");
    await userEvent.type(within(form).getByLabelText("Postal code"), "SW1A 1AA");
    await userEvent.click(within(form).getByRole("button", { name: "Add Contact" }));

    const post = await vi.waitFor(() => calls.find((c) => c.init?.method === "POST") ?? Promise.reject(new Error("no POST yet")));
    expect(JSON.parse(String(post?.init?.body))).toEqual({
      kind: "postal", address_lines: "9 Invented Mews", city: "London", postal_code: "SW1A 1AA", country: "GB", owner_guest_id: null, how: "app",
    });
    expect(await screen.findByTestId("contact")).toHaveTextContent("9 Invented Mews, London SW1A 1AA, United Kingdom");
  });

  it("says when a PIN or a postal code abroad isn't right", async () => {
    serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/contacts": (init) => ({
        status: 422,
        body: { error: "invalid_request", fields: JSON.parse(String(init?.body)).country === "IN" ? { postal_code: "invalid_pin" } : { postal_code: "invalid_postal_code" } },
      }),
    });
    render(<App />);
    const form = await screen.findByRole("form", { name: "Add a Contact" });
    await userEvent.selectOptions(within(form).getByLabelText("Kind"), "postal");
    await userEvent.click(within(form).getByRole("button", { name: "Add Contact" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("PIN code must be a 6-digit PIN code.");

    await userEvent.selectOptions(within(form).getByLabelText("Country"), "GB");
    await userEvent.click(within(form).getByRole("button", { name: "Add Contact" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("Postal code must be up to 12 letters, digits, spaces or dashes.");
  });

  it("corrects and removes a Contact in this Household only", async () => {
    const calls = serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/contacts/c1": { body: { ...household, contacts: [{ ...phone, value: "+919845012346", id: "c3", shared_with: [] }, postal] } },
      "/api/households/h1/contacts/c2/remove": { body: { ...household, contacts: [phone] } },
    });
    render(<App />);
    const [first] = await screen.findAllByTestId("contact");
    await userEvent.click(within(first).getByRole("button", { name: "Correct" }));
    const field = within(first).getByLabelText("Phone number");
    await userEvent.clear(field);
    await userEvent.type(field, "98450 12346");
    await userEvent.click(within(first).getByRole("button", { name: "Save" }));
    expect(await screen.findByText("+91 98450 12346")).toBeInTheDocument();
    expect(calls.find((c) => c.init?.method === "PATCH")?.url).toBe("/api/households/h1/contacts/c1");

    const second = screen.getAllByTestId("contact")[1];
    await userEvent.click(within(second).getByRole("button", { name: "Remove" }));
    await userEvent.click(within(second).getByRole("button", { name: "Yes, remove it from this Household" }));
    await waitFor(() => expect(screen.getAllByTestId("contact")).toHaveLength(1));
  });

  it("removes a Household after asking, and goes back to the list", async () => {
    const calls = serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/remove": { body: { ...household, removed: true } },
      "/api/households": { body: { households: [], total: 0 } },
    });
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Remove Household" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, remove Rao family, Mysuru" }));

    expect(await screen.findByRole("heading", { level: 1, name: "Households" })).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/api/households/h1/remove" && c.init?.method === "POST")).toBe(true);
  });
});

describe("The Household history screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1/history"));

  it("lists each change with who made it, how and when", async () => {
    serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/history": {
        body: {
          total: 2,
          entries: [
            { id: "e2", at: "2027-01-04T10:30:00+00:00", action: "contact_corrected", how: "phone", actor: { id: "u1", name: "Arvind Seedwell" }, guest_id: null, contact_id: "c3", changes: { contact_id: { old: "c1", new: "c3" }, value: { old: "+919845012345", new: "+919845012346" } } },
            { id: "e1", at: "2026-06-01T09:00:00+00:00", action: "household_created", how: "family_list", actor: null, guest_id: null, contact_id: null, changes: { name: { old: null, new: "Rao family, Mysuru" }, import_batch_id: { old: null, new: "7c9e6679-7425-40de-944b-e07fc1f90ae7" } } },
          ],
        },
      },
    });
    render(<App />);

    const entries = await screen.findAllByTestId("history-entry");
    expect(entries[0]).toHaveTextContent("Contact corrected");
    expect(entries[0]).toHaveTextContent("Arvind Seedwell · By phone");
    expect(entries[0]).toHaveTextContent("Value: +91 98450 12345 → +91 98450 12346");
    expect(entries[0]).not.toHaveTextContent("c1");
    expect(entries[1]).toHaveTextContent("Household added");
    expect(entries[1]).toHaveTextContent("Seed data · From the family's list");
    expect(entries[1]).toHaveTextContent("Import Batch: 7c9e6679"); // which Bulk Import wrote it
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("History");
  });
});

describe("The Household history screen, for addresses abroad and Home locations", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households/h1/history"));

  it("shows a country by name and a Home location as its coordinates", async () => {
    serve({
      "/api/households/h1": { body: household },
      "/api/households/h1/history": {
        body: {
          total: 2,
          entries: [
            { id: "e2", at: "2027-01-04T10:30:00+00:00", action: "household_changed", how: "app", actor: { id: "u1", name: "Arvind Seedwell" }, guest_id: null, contact_id: null, changes: { home_location: { old: null, new: { lat: 12.3051, lng: 76.6551 } } } },
            { id: "e1", at: "2027-01-04T10:00:00+00:00", action: "contact_added", how: "app", actor: { id: "u1", name: "Arvind Seedwell" }, guest_id: null, contact_id: "c4", changes: { kind: { old: null, new: "postal" }, country: { old: null, new: "GB" }, postal_code: { old: null, new: "SW1A 1AA" } } },
          ],
        },
      },
    });
    render(<App />);

    const entries = await screen.findAllByTestId("history-entry");
    expect(entries[0]).toHaveTextContent("Home location: 12.3051, 76.6551");
    expect(entries[1]).toHaveTextContent("Postal code: SW1A 1AA");
    expect(entries[1]).toHaveTextContent("Country: United Kingdom");
  });
});

describe("The Households list", () => {
  beforeEach(() => window.history.replaceState(null, "", "/households"));

  it("filters on can't be reached and marks those Households", async () => {
    const row = { id: "h1", name: "Rao family, Mysuru", default_side: "bride", preferred_language: "kn", preferred_channel: "email", home_city: "Mysuru", guest_count: 1, sides: { bride: 1, groom: 0 }, warnings: ["unreachable_on_preferred_channel"] };
    const calls = serve({ "/api/households": { body: { households: [row], total: 1 } } });
    render(<App />);

    expect(await screen.findByTestId("household")).toHaveTextContent("Can't be reached");
    await userEvent.click(screen.getByLabelText("Only those that can't be reached"));
    await vi.waitFor(() => expect(calls.some((c) => c.url.includes("unreachable=true"))).toBe(true));
    expect(screen.getByLabelText("Search Households")).toHaveAttribute("placeholder", "Name, phone or email");
  });
});

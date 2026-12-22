import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { HouseholdLinks } from "./HouseholdLinks";

// The Links section of the Household screen (Spec 4.3, #205): who has a live link and who issued it,
// get, replace (confirmed) and stop (confirmed); a link is shown once, to copy.

const none = { live: false, issued_at: null, issued_by: null };
const live = { live: true, issued_at: "2027-01-04T09:00:00+00:00", issued_by: { id: "u1", name: "Arvind Seedwell" } };
const overview = {
  household: live,
  guests: [
    { guest_id: "g1", name: "Padma Rao", minor: false, ...none },
    { guest_id: "g2", name: "Anil Rao", minor: true, ...none },
  ],
};
const address = "https://app.example.org/g#AAAAAAAAAAAAAAAAAAAAAA";

function serve(post: Record<string, { status?: number; body: unknown }> = {}) {
  const calls: { url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (!init?.method || init.method === "GET") return new Response(JSON.stringify(overview));
      calls.push({ url, body: JSON.parse(String(init.body)) });
      const reply = post[url];
      return reply ? new Response(JSON.stringify(reply.body), { status: reply.status ?? 200 }) : new Response("{}", { status: 404 });
    }),
  );
  return calls;
}

const rows = async () => screen.findAllByTestId("link-row");

describe("Links on a Household", () => {
  it("says who has a live link, who issued it, and that minors are reached through the Household", async () => {
    serve();
    render(<HouseholdLinks householdId="h1" />);

    const [household, padma, anil] = await rows();
    expect(household).toHaveTextContent("Household Link");
    expect(household).toHaveTextContent(/Live · issued 4 Jan 2027.* by Arvind Seedwell/);
    expect(padma).toHaveTextContent("No live link");
    expect(within(padma).getByRole("button", { name: "Get link: Padma Rao" })).toBeInTheDocument();
    expect(anil).toHaveTextContent("A child: no link of their own, reached through the Household Link.");
    expect(within(anil).queryByRole("button")).toBeNull();
  });

  it("keeps the new link on screen when the list can't be refreshed after it", async () => {
    let reads = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === "POST") return new Response(JSON.stringify({ link: address }), { status: 201 });
        reads += 1;
        if (reads === 1) return new Response(JSON.stringify(overview));
        if (reads === 2) return new Response("{}", { status: 503 });
        throw new TypeError("offline");
      }),
    );
    render(<HouseholdLinks householdId="h1" />);
    await userEvent.click(await screen.findByRole("button", { name: "Get link: Padma Rao" }));

    expect(await screen.findByLabelText("Link for Padma Rao")).toHaveValue(address);
    await waitFor(() => expect(reads).toBe(2));
    expect(screen.getByLabelText("Link for Padma Rao")).toHaveValue(address);
  });

  it("says so when the server can't be reached, and lets the person try again", async () => {
    let first = true;
    vi.stubGlobal("fetch", vi.fn(async () => {
      if (!first) throw new TypeError("offline");
      first = false;
      return new Response(JSON.stringify(overview));
    }));
    render(<HouseholdLinks householdId="h1" />);
    const get = await screen.findByRole("button", { name: "Get link: Padma Rao" });
    await userEvent.click(get);

    expect(await screen.findByRole("alert")).toHaveTextContent("That didn't work. Try again.");
    await waitFor(() => expect(get).toBeEnabled());
  });

  it("shows a new link once, to copy", async () => {
    const calls = serve({ "/api/households/h1/links": { status: 201, body: { link: address } } });
    const writeText = vi.fn(async () => undefined);
    const user = userEvent.setup();
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<HouseholdLinks householdId="h1" />);

    await user.click(await screen.findByRole("button", { name: "Get link: Padma Rao" }));

    const field = await screen.findByLabelText("Link for Padma Rao");
    expect(field).toHaveValue(address);
    expect(field).toHaveAttribute("readonly");
    expect(screen.getByText(/won't be shown again/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith(address);
    expect(calls).toEqual([{ url: "/api/households/h1/links", body: { guest_id: "g1" } }]);
  });

  it("asks before replacing a link, naming what stops working", async () => {
    const calls = serve({ "/api/households/h1/links/reissue": { body: { link: address } } });
    render(<HouseholdLinks householdId="h1" />);

    await userEvent.click(await screen.findByRole("button", { name: "New link: Household Link" }));
    expect(screen.getByText(/link in messages already sent stops working at once/)).toBeInTheDocument();
    expect(calls).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Yes, make a new link" }));

    expect(await screen.findByLabelText("Link for Household Link")).toHaveValue(address);
    expect(calls).toEqual([{ url: "/api/households/h1/links/reissue", body: {} }]);
  });

  it("asks before stopping a link", async () => {
    const calls = serve({ "/api/households/h1/links/revoke": { body: {} } });
    render(<HouseholdLinks householdId="h1" />);

    await userEvent.click(await screen.findByRole("button", { name: "Stop this link: Household Link" }));
    expect(screen.getByText(/stops working at once/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Yes, stop this link" }));

    await waitFor(() => expect(calls).toEqual([{ url: "/api/households/h1/links/revoke", body: {} }]));
  });

  it("says when someone else got there first", async () => {
    serve({ "/api/households/h1/links": { status: 409, body: { error: "link_exists" } } });
    render(<HouseholdLinks householdId="h1" />);

    await userEvent.click(await screen.findByRole("button", { name: "Get link: Padma Rao" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("There's already a live link");
  });

  it("can't be cancelled or repeated while a new link is being made", async () => {
    serve({});
    render(<HouseholdLinks householdId="h1" />);
    await userEvent.click(await screen.findByRole("button", { name: "New link: Household Link" }));
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));

    await userEvent.click(screen.getByRole("button", { name: "Yes, make a new link" }));

    expect(screen.getByRole("button", { name: "Yes, make a new link" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Keep the current link" })).toBeDisabled();
  });
});

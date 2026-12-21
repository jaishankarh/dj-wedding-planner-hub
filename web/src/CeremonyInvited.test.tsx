import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CeremonyInvited, previewText } from "./CeremonyInvited";

const invited = {
  ceremony: { id: "c1", name: "Reception", date: "2027-02-16" },
  counts: { households: 2, guests: 6, by_side: { bride: 4, groom: 2 }, excluded: 1, individual: 0 },
  total: 2,
  households: [
    { id: "h1", name: "Rao family, Mysuru", default_side: "bride", guests_invited: 3, guests_total: 4, excluded: 1, individual: 0 },
    { id: "h2", name: "Iyer family, Pune", default_side: "groom", guests_invited: 3, guests_total: 3, excluded: 0, individual: 0 },
  ],
};
const preview = { action: "invite", households: 42, guests: 156, skipped: [{ id: "h1", name: "Rao family, Mysuru", reason: "already_invited" }], preview_token: "t1" };

function serve(routes: Record<string, { status?: number; body: unknown }[]>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const key = Object.keys(routes).find((k) => url.includes(k)) ?? "";
    const queue = routes[key];
    const next = queue.length > 1 ? queue.shift()! : queue[0];
    return new Response(JSON.stringify(next.body), { status: next.status ?? 200 });
  }));
  return calls;
}

describe("A Ceremony's Invited screen", () => {
  it("shows the invited counts as a ceiling and the invited Households", async () => {
    serve({ "/invited?": [{ body: invited }] });
    render(<CeremonyInvited ceremonyId="c1" />);

    expect(await screen.findByTestId("invited-counts")).toHaveTextContent("2 Households · 6 Guests");
    expect(screen.getByTestId("invited-counts")).toHaveTextContent("1 left out");
    expect(screen.getByText(/not a Headcount/)).toBeInTheDocument();
    expect(screen.getAllByTestId("invited-household")[0]).toHaveTextContent("3 of 4 Guests · 1 left out");
  });

  it("shows the Super Admin's override marker on the overridden Household's row only", async () => {
    serve({ "/invited?": [{ body: { ...invited, households: [{ ...invited.households[0], override: { since: "2027-01-04T09:00:00Z" } }, invited.households[1]] } }] });
    render(<CeremonyInvited ceremonyId="c1" />);

    const rows = await screen.findAllByTestId("invited-household");
    expect(rows[0]).toHaveTextContent("Set by the Super Admin");
    expect(rows[1]).not.toHaveTextContent("Set by the Super Admin");
    expect(screen.getAllByTestId("override-marker")).toHaveLength(1);
  });

  it("previews a bulk invite by Side, then applies it", async () => {
    const calls = serve({ "/invited?": [{ body: invited }], "/preview": [{ body: preview }], "/apply": [{ body: { action: "invite", applied: 42 } }] });
    render(<CeremonyInvited ceremonyId="c1" />);

    fireEvent.change(await screen.findByLabelText("Side"), { target: { value: "bride" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByTestId("bulk-preview")).toHaveTextContent("42 Households, 156 Guests; 1 already invited");
    fireEvent.click(screen.getByRole("button", { name: "Invite 42 Households" }));

    expect(await screen.findByText("Invited 42 Households.")).toBeInTheDocument();
    expect(JSON.parse(String(calls.find((c) => c.url.includes("/preview"))?.init?.body))).toEqual({ action: "invite", side: "bride" });
    expect(JSON.parse(String(calls.find((c) => c.url.includes("/apply"))?.init?.body))).toEqual({ preview_token: "t1" });
  });

  it("says nothing was done when the set changed since the preview", async () => {
    serve({ "/invited?": [{ body: invited }], "/preview": [{ body: preview }], "/apply": [{ status: 409, body: { error: "preview_stale" } }] });
    render(<CeremonyInvited ceremonyId="c1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
    fireEvent.click(await screen.findByRole("button", { name: "Invite 42 Households" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("nothing was done. Preview again.");
  });

  it("words a preview for uninviting", () => {
    expect(previewText({ ...preview, action: "end", households: 1, guests: 1, skipped: [] } as never)).toBe("1 Household, 1 Guest");
  });

  it("turns on the Default Invitation and previews inviting the Households already accepted", async () => {
    const calls = serve({ "/invited?": [{ body: invited }], "/default-invitation": [{ body: { default_invitation: { on: true, since: "2027-01-04T09:00:00Z" }, preview } }] });
    render(<CeremonyInvited ceremonyId="c1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Turn on Default Invitation" }));
    fireEvent.click(screen.getByRole("button", { name: "Turn on and preview the others" }));

    expect(await screen.findByTestId("bulk-preview")).toHaveTextContent("42 Households, 156 Guests");
    const put = calls.find((c) => c.url.includes("/default-invitation"));
    expect(put?.init?.method).toBe("PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ on: true, invite_existing: true });
  });
});

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent, type Call } from "./test-calls";

const PREVIEW = {
  preview_token: "t1", households: 1, emails: 2, already_sent: 3, already_waiting: 0, links_replaced: 1,
  recipients: [{
    household_id: "h1", name: "Testwani family", addresses: ["a@seed.invalid", "b@seed.invalid"],
    emails: [{ address: "a@seed.invalid", guest: { id: "g1", name: "Priya Testwani" } }, { address: "b@seed.invalid", guest: null }],
  }],
  personal_emails: 1, household_emails: 1, addresses_already_sent: 2, guest_links_replaced: 1,
  personal_sample: { household_name: "Testwani family", guest_name: "Priya Testwani", language: "en", subject: "Our wedding invitation", text: "Dear Priya" },
  no_email: [{ household_id: "h2", name: "Noemail family", inviter_name: "Nikhil Fakename" }],
  bouncing: [], going_today: 1, waiting_later: 1, expected_empty_at: null, account: "gmail", account_ready: true,
  sample: { household_name: "Testwani family", language: "en", subject: "Our wedding invitation", text: "Dear family" },
};

function serve(permissions = ["bulk_send"]) {
  const calls: Call[] = [];
  const answers: Record<string, { status: number; body: unknown }> = {
    "/api/my-access": { status: 200, body: { permissions } },
    "/api/bulk-runs/options": { status: 200, body: { inviters: [], ceremonies: [], account: "gmail", account_ready: true } },
    "/api/bulk-runs/preview": { status: 200, body: PREVIEW },
    "/api/bulk-runs": { status: 409, body: { error: "preview_stale" } },
  };
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ path: String(input), init });
    const found = answers[String(input)] ?? { status: 404, body: {} };
    return new Response(JSON.stringify(found.body), { status: found.status });
  }));
  return calls;
}

describe("Bulk send", () => {
  beforeEach(() => window.history.replaceState(null, "", "/bulk-send"));

  it("previews, warns about Gmail and replaced links, and confirms with the app kept ready", async () => {
    const calls = serve();
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: "Preview" }));
    expect(await screen.findByTestId("preview-total")).toHaveTextContent("2 emails to 1 Household");
    expect(screen.getByTestId("preview-when")).toHaveTextContent("1 go within 24 hours; 1 wait for the daily budget");
    expect(screen.getByRole("note")).toHaveTextContent("the earlier link stops working");
    expect(screen.getByRole("note")).toHaveTextContent("1 Guest already has a Guest Link");
    expect(screen.getByTestId("preview-links")).toHaveTextContent("1 personal email with their own Guest Link · 1 with the Household Link");
    expect(screen.getByText(/Left out:/)).toHaveTextContent("3 already sent, 2 other addresses already sent or covered by an earlier link");
    expect(screen.getByRole("list", { name: "Recipients" })).toHaveTextContent("a@seed.invalid · Priya Testwani's Guest Link");
    expect(screen.getByRole("list", { name: "Recipients" })).toHaveTextContent("b@seed.invalid · Household Link");
    expect(screen.getByText("Dear Priya")).toBeInTheDocument();
    expect(screen.getByText(/Handed over to Gmail/)).toBeInTheDocument();
    expect(screen.getByText("Inviter: Nikhil Fakename")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Continue to send" }));
    expect(screen.getByLabelText("Keep the app ready for the next 6 hours")).toBeChecked();
    await user.click(screen.getByRole("button", { name: "Send 2 emails" }));

    const call = await sent(calls, (c) => c.path === "/api/bulk-runs" && c.init?.method === "POST");
    expect(call.init?.body).toBe(JSON.stringify({ preview_token: "t1", keep_ready: true }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The list has changed since you previewed it");
  });

  it("says no permission to a person without Bulk Send", async () => {
    serve([]);
    render(<App />);

    expect(await screen.findByText(/don't have permission/i)).toBeInTheDocument();
  });
});

describe("A Bulk Run with a bounce", () => {
  beforeEach(() => window.history.replaceState(null, "", "/bulk-send/runs/r1"));

  const run = (account: string) => ({
    id: "r1", started_at: "2027-01-04T09:00:00+00:00", started_by: { id: "u1", name: "Anil Seedwell" }, filters: {}, filter_names: {},
    sending_account: account, cancelled_at: null, households: 1, emails: 2,
    counts: { queued: 0, handed_over: 0, delivered: 1, bounced: 1, complained: 0, failed: 0, cancelled: 0 },
  });

  function serveRun(account: string, emails: object[]) {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      const body = path === "/api/my-access" ? { permissions: ["bulk_send"] }
        : path === "/api/bulk-runs/r1" ? { ...run(account), households: [{ household_id: "h1", name: "Testwani family", emails }] } : null;
      return new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404 });
    }));
  }

  it("badges the bouncing address and says to send personally", async () => {
    serveRun("wedding_domain", [
      { address: "a@seed.invalid", status: "bounced", at: "2027-01-04T09:00:00+00:00", bounce_state: "bouncing" },
      { address: "b@seed.invalid", status: "delivered", at: "2027-01-04T09:00:00+00:00", bounce_state: "none" },
    ]);
    render(<App />);

    const household = await screen.findByTestId("run-household");
    expect(household).toHaveTextContent("a@seed.invalid · Bounced");
    expect(within(household).getAllByTestId("bounce-badge").map((b) => b.textContent)).toEqual(["Bouncing"]);
    expect(screen.queryByText(/Gmail reports no delivery/)).not.toBeInTheDocument();
  });

  it("says why an email was cancelled", async () => {
    serveRun("wedding_domain", [{ address: "a@seed.invalid", status: "cancelled", reason: "link_replaced", at: "2027-01-04T09:00:00+00:00", bounce_state: "none" }]);
    render(<App />);

    expect(await screen.findByTestId("run-household")).toHaveTextContent("a@seed.invalid · Cancelled: a newer Household Link had been made");
  });

  it("names the Guest a personal email was for", async () => {
    serveRun("wedding_domain", [{ address: "a@seed.invalid", guest: "Priya Testwani", status: "cancelled", reason: "link_replaced", at: "2027-01-04T09:00:00+00:00", bounce_state: "none" }]);
    render(<App />);

    expect(await screen.findByTestId("run-household")).toHaveTextContent("a@seed.invalid · for Priya Testwani · Cancelled: a newer Guest Link had been made");
  });

  it("says that a Gmail account reports no delivery", async () => {
    serveRun("gmail", [{ address: "a@seed.invalid", status: "handed_over", at: "2027-01-04T09:00:00+00:00", bounce_state: "none" }]);
    render(<App />);

    expect(await screen.findByText(/Gmail reports no delivery or bounces/)).toBeInTheDocument();
  });
});

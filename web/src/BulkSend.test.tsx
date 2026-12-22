import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { sent, type Call } from "./test-calls";

const PREVIEW = {
  preview_token: "t1", households: 1, emails: 2, already_sent: 3, already_waiting: 0, links_replaced: 1,
  recipients: [{ household_id: "h1", name: "Testwani family", addresses: ["a@seed.invalid", "b@seed.invalid"] }],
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

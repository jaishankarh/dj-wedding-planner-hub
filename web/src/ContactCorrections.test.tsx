import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ContactCorrections } from "./ContactCorrections";

function serve(corrections: unknown[]) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ corrections }), { status: 200 })));
}

describe("Contact corrections on the Household", () => {
  it("shows who fixed which Contact, the old and the new value, and when", async () => {
    serve([
      {
        id: "e1", kind: "phone", action: "fixed", by: { id: "u1", name: "Nikhil Fakename" },
        old: { value: "+919845012345" }, new: { value: "+919845077123" }, at: "2027-01-05T09:30:00Z",
      },
      { id: "e2", kind: "email", action: "removed", by: { id: "u1", name: "Nikhil Fakename" }, old: { value: "a@seed.invalid" }, new: null, at: "2027-01-04T09:30:00Z" },
    ]);
    render(<ContactCorrections householdId="h1" />);

    const items = await screen.findAllByTestId("correction");
    expect(items[0]).toHaveTextContent("Fixed phone");
    expect(items[0]).toHaveTextContent("From: +91 98450 12345");
    expect(items[0]).toHaveTextContent("To: +91 98450 77123");
    expect(items[0]).toHaveTextContent("Nikhil Fakename");
    expect(items[1]).toHaveTextContent("Removed email");
    expect(items[1]).toHaveTextContent("To: none");
  });

  it("says when nothing has been corrected", async () => {
    serve([]);
    render(<ContactCorrections householdId="h1" />);

    expect(await screen.findByText("No Inviter has corrected a Contact of this Household.")).toBeInTheDocument();
  });
});

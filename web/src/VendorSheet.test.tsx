import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { VendorSheet } from "./VendorSheet";

const split = {
  by_diet: { veg: 3, non_veg: 3, jain: 2 }, by_food_need: { no_sugar: 2, low_salt: 0, satvik: 0, vegan: 0 },
  plates: { adult: 6, child: 1, infant: 1 },
};
const sheet = {
  vendor: { id: "v1", name: "Seed Kitchen", kind: "caterer" },
  ceremony: { id: "c1", name: "Reception", date: "2027-02-14", start_time: "19:00", city: "Puducherry" },
  items: [
    { item_id: "i1", name: "Dinner", kind: "meals", finalized: true, number: 8, split, finalized_at: "2027-01-04T09:00:00+00:00" },
    { item_id: "i2", name: "Chairs", kind: "seats", finalized: false, number: null, split: null, finalized_at: null },
  ],
};

function serve(body: unknown, status = 200) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.includes("/my-access")) return new Response(JSON.stringify({ role: "admin", permissions: ["manage_headcounts"] }));
    return new Response(JSON.stringify(body), { status });
  }));
}

describe("The Vendor sheet", () => {
  it("shows the Finalized numbers and their splits, says what is not final, and offers print and CSV", async () => {
    serve(sheet);
    render(<VendorSheet ceremonyId="c1" vendorId="v1" />);

    const [dinner, chairs] = await screen.findAllByTestId("sheet-item");
    expect(dinner).toHaveTextContent("8");
    expect(dinner).toHaveTextContent("Jain2");
    expect(dinner).toHaveTextContent("Adult plates6");
    expect(dinner).toHaveTextContent("Finalized 4 Jan 2027");
    expect(dinner).not.toHaveTextContent("Low salt"); // zeroes are left out
    expect(chairs).toHaveTextContent("Not final yet");
    expect(screen.getByRole("heading", { name: "Seed Kitchen" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download CSV" })).toHaveAttribute("href", "/api/vendors/v1/sheet?ceremony=c1&format=csv");
    expect(screen.getByRole("button", { name: "Print" })).toBeInTheDocument();
  });

  it("says when the Vendor doesn't serve the Ceremony", async () => {
    serve({ error: "not_found" }, 404);
    render(<VendorSheet ceremonyId="c1" vendorId="v9" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("doesn't serve this Ceremony");
  });
});

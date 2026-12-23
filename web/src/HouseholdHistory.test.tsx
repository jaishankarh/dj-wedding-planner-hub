import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HouseholdHistory } from "./HouseholdHistory";

const entry = {
  id: "e1", at: "2026-12-20T10:00:00+00:00", action: "attendance_answered", how: "app", guest_id: "g1", contact_id: null,
  actor: { id: "l1", name: "Asha Fakename's Guest Link", link: true },
  changes: { guest: { old: null, new: "Bala Fakename" }, ceremony: { old: null, new: "Muhurtham" }, attendance: { old: "attending", new: "not_attending" } },
};

describe("the Household history", () => {
  it("names the link that changed an attendance answer, and says what changed", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/config.json") return new Response(JSON.stringify({ environment: "dev", release: "x", apiBase: "/api" }));
      const body = url.includes("/history") ? { entries: [entry], total: 1 } : { name: "Fakename family" };
      return new Response(JSON.stringify(body));
    }));
    render(<HouseholdHistory id="h1" />);

    expect(await screen.findByText("Attendance answered")).toBeInTheDocument();
    expect(screen.getByText("Asha Fakename's Guest Link")).toBeInTheDocument();
    expect(screen.getByText("Attendance: Attending → Not attending")).toBeInTheDocument();
    expect(screen.getByText("Ceremony: Muhurtham")).toBeInTheDocument();
  });
});

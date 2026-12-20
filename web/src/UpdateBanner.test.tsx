import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { forgetUpdate, updateReady } from "./appUpdate";
import { App } from "./App";
import { UpdateBanner } from "./UpdateBanner";

// A new version waits for the person (Spec 8.2, #259): the app never reloads by itself.

afterEach(() => forgetUpdate());

describe("Update banner", () => {
  it("shows nothing while the running version is the latest", () => {
    render(<UpdateBanner />);
    expect(screen.queryByRole("button", { name: "Update" })).not.toBeInTheDocument();
  });

  it("appears when a new version is waiting and applies it only when Update is tapped", async () => {
    const apply = vi.fn(async () => undefined);
    render(<UpdateBanner />);
    act(() => updateReady(apply));

    expect(screen.getByRole("status")).toHaveTextContent("A new version of the app is ready.");
    expect(apply).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Update" }));
    expect(apply).toHaveBeenCalledTimes(1);
  });

  it("can be put off until later", async () => {
    render(<UpdateBanner />);
    act(() => updateReady(async () => undefined));
    await userEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(screen.queryByRole("button", { name: "Update" })).not.toBeInTheDocument();
  });

  it("never shows on a Guest's Magic Link page", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
    window.history.replaceState(null, "", "/g");
    render(<App />);
    act(() => updateReady(async () => undefined));
    expect(screen.queryByRole("button", { name: "Update" })).not.toBeInTheDocument();
  });
});

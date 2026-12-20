import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { type Asset } from "./CeremonyAssets";
import { sent } from "./test-calls";

type Route = { status?: number; body?: unknown };

function serve(routes: Record<string, Route | ((init?: RequestInit) => Route)>) {
  const calls: { path: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ path: String(input), init });
      const found = routes[String(input)];
      const r = typeof found === "function" ? found(init) : found;
      if (!r) return new Response("not found", { status: 404 });
      return new Response(r.status === 204 ? null : JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
    }),
  );
  return calls;
}

/** The storage upload goes through XMLHttpRequest, not fetch: a stand-in that finishes with `status`. */
function stubUpload(status: number) {
  const posted: { url: string; data: FormData }[] = [];
  class FakeRequest {
    upload: { onprogress?: (e: unknown) => void } = {};
    onload?: () => void;
    onerror?: () => void;
    status = 0;
    url = "";
    open(_method: string, url: string) {
      this.url = url;
    }
    send(data: FormData) {
      posted.push({ url: this.url, data });
      this.upload.onprogress?.({ lengthComputable: true, loaded: 5, total: 10 });
      this.status = status;
      setTimeout(() => this.onload?.(), 0);
    }
  }
  vi.stubGlobal("XMLHttpRequest", FakeRequest);
  return posted;
}

const config = { "/config.json": { body: { environment: "dev", release: "x", apiBase: "/api" } } };
const access = (role: string, permissions: string[]) => ({ "/api/my-access": { body: { role, role_label: role, permissions, held: [] } } });
const muhurtham = {
  id: "c2", name: "Muhurtham", kind: "marriage", kind_label: "Marriage", city: "Bengaluru", date: "2027-02-14", start_time: "07:30",
  venue: "Seed Palace Grounds", dated: true, has_proposed_change: false, proposed_change_id: null, history: [],
};
const asset = (over: Partial<Asset> = {}): Asset => ({
  id: "a1", kind: "card", label: "Wedding card", status: "ready", content_type: "image/png", size: 2048, file_name: "card.png",
  uploaded_by: "Lakshmi Testrao", uploaded_at: "2027-01-04T09:00:00Z", address: "/api/dev/public/ceremony-assets/x/card.png", failure: null,
  language: null, position: 1, shared_by_default: false, retired: false, deleted: false, before_schedule_change: false, ...over,
});
const ceremony = { "/api/ceremonies/c2": { body: muhurtham }, "/api/ceremony-kinds": { body: { kinds: [], city_suggestions: [] } } };
const admin = { ...config, ...access("admin", ["manage_invitations"]), ...ceremony };

describe("Assets & links on the Ceremony screen", () => {
  beforeEach(() => window.history.replaceState(null, "", "/ceremonies/c2"));
  afterEach(() => vi.unstubAllGlobals());

  it("warns that assets are public and lists them with kind, size, uploader, a preview and a Copy address button", async () => {
    serve({ ...admin, "/api/ceremonies/c2/assets": { body: { assets: [asset(), asset({ id: "a2", label: "Clip", kind: "video", content_type: "video/mp4", address: "/v.mp4" })] } } });
    render(<App />);

    const section = await screen.findByTestId("assets-section");
    expect(within(section).getByRole("heading", { name: "Assets & links" })).toBeInTheDocument();
    expect(await within(section).findByRole("note")).toHaveTextContent("Assets are public");
    expect(await within(section).findByAltText("Preview of Wedding card")).toHaveAttribute("src", "/api/dev/public/ceremony-assets/x/card.png");
    expect(within(section).getByLabelText("Video: Clip")).toBeInTheDocument();
    expect(within(section).getAllByTestId("asset")[0]).toHaveTextContent("Card · Any language · 2 KB · Lakshmi Testrao");
    expect(within(section).getAllByRole("button", { name: /Copy address/ })).toHaveLength(2);
  });

  it("opens a PDF in a new tab", async () => {
    serve({ ...admin, "/api/ceremonies/c2/assets": { body: { assets: [asset({ content_type: "application/pdf", address: "/card.pdf" })] } } });
    render(<App />);

    const link = await screen.findByRole("link", { name: "Open the PDF in a new tab" });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("uploads: starts, sends the file straight to the storage form, confirms and shows the new asset", async () => {
    const posted = stubUpload(204);
    let listed: Asset[] = [];
    const calls = serve({
      ...admin,
      "/api/ceremonies/c2/assets": (init) =>
        init?.method === "POST"
          ? { status: 201, body: { asset: asset({ id: "n1", status: "uploading", address: null }), upload: { url: "/api/dev/uploads/public", fields: { key: "ceremony-assets/k/card.png" }, expires_at: 1 } } }
          : { body: { assets: listed } },
      "/api/ceremonies/c2/assets/n1/confirm": () => {
        listed = [asset({ id: "n1" })];
        return { body: listed[0] };
      },
    });
    render(<App />);
    await screen.findByText("No assets yet.");

    const file = new File([new Uint8Array(2048)], "Wedding card.png", { type: "image/png" });
    await userEvent.upload(screen.getByLabelText("File"), file);
    expect(screen.getByLabelText("Label")).toHaveValue("Wedding card");
    await userEvent.click(screen.getByRole("button", { name: "Upload" }));

    const start = await sent(calls, (c) => c.path === "/api/ceremonies/c2/assets" && c.init?.method === "POST");
    expect(JSON.parse(String(start.init?.body))).toEqual({ kind: "card", label: "Wedding card", file_name: "Wedding card.png", content_type: "image/png", size: 2048 });
    await sent(calls, (c) => c.path.endsWith("/n1/confirm"));
    expect(posted[0].url).toBe("/api/dev/uploads/public");
    expect([...posted[0].data.keys()]).toEqual(["key", "file"]); // the file is the last field
    expect(await screen.findByRole("status")).toHaveTextContent("Uploaded");
    expect(await screen.findByAltText("Preview of Wedding card")).toBeInTheDocument();
  });

  it("shows why a file was refused after it uploaded, lists it as failed and lets staff remove it", async () => {
    stubUpload(204);
    const failed = asset({ id: "f1", status: "failed", address: null, failure: { code: "content_mismatch", message: "The file's contents don't match its type, so it was removed." } });
    let listed: Asset[] = [];
    const calls = serve({
      ...admin,
      "/api/ceremonies/c2/assets": (init) =>
        init?.method === "POST"
          ? { status: 201, body: { asset: failed, upload: { url: "/u", fields: { key: "k" }, expires_at: 1 } } }
          : { body: { assets: listed } },
      "/api/ceremonies/c2/assets/f1/confirm": () => {
        listed = [failed];
        return { status: 422, body: { error: "upload_failed", reason: "content_mismatch", message: failed.failure!.message, asset: failed } };
      },
      "/api/ceremonies/c2/assets/f1": () => {
        listed = [];
        return { status: 204 };
      },
    });
    render(<App />);
    await screen.findByText("No assets yet.");

    await userEvent.upload(screen.getByLabelText("File"), new File(["x"], "evil.png", { type: "image/png" }));
    await userEvent.click(screen.getByRole("button", { name: "Upload" }));

    const alerts = await screen.findAllByRole("alert");
    expect(alerts.map((a) => a.textContent).join(" ")).toContain("contents don't match its type");
    expect(await screen.findByTestId("asset")).toHaveTextContent("Failed:");
    await userEvent.click(screen.getByRole("button", { name: "Remove Wedding card" }));
    await sent(calls, (c) => c.init?.method === "DELETE");
    expect(await screen.findByText("No assets yet.")).toBeInTheDocument();
  });

  it("refuses an SVG before it uploads, without calling the API", async () => {
    const calls = serve({ ...admin, "/api/ceremonies/c2/assets": { body: { assets: [] } } });
    render(<App />);
    await screen.findByText("No assets yet.");

    await userEvent.upload(screen.getByLabelText("File"), new File(["<svg/>"], "card.svg", { type: "image/svg+xml" }), { applyAccept: false });
    await userEvent.click(screen.getByRole("button", { name: "Upload" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("can't be used");
    expect(calls.some((c) => c.init?.method === "POST")).toBe(false);
  });

  it("shows an Inviter the list read-only: no upload form, no Remove", async () => {
    serve({
      ...config, ...access("inviter", ["send_to_circle"]), ...ceremony,
      "/api/ceremonies/c2/assets": { body: { assets: [asset(), asset({ id: "a3", label: "Half", status: "uploading", address: null })] } },
    });
    render(<App />);

    expect(await screen.findByAltText("Preview of Wedding card")).toBeInTheDocument();
    expect(within(screen.getByTestId("assets-section")).getByRole("note")).toBeInTheDocument();
    expect(screen.queryByLabelText("File")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy address of Wedding card" })).toBeInTheDocument();
  });

  it("gives a Coordinator no Assets & links section", async () => {
    const calls = serve({ ...config, ...access("coordinator", ["view_day"]), ...ceremony });
    render(<App />);

    await screen.findByRole("heading", { name: "Muhurtham" });
    expect(screen.queryByText("Assets & links")).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/assets"))).toBe(false);
  });

  const listing = (assets: Asset[]) => ({ "/api/ceremonies/c2/assets": { body: { assets } } });
  const superAdmin = { ...config, ...access("super_admin", ["manage_invitations", "delete_ceremony_asset_files"]), ...ceremony };

  it("edits label, kind and language with one PATCH", async () => {
    const calls = serve({ ...admin, ...listing([asset()]), "/api/ceremonies/c2/assets/a1": { body: asset() } });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Edit Wedding card" }));
    const form = screen.getByRole("form", { name: "Edit Wedding card" });
    await userEvent.clear(within(form).getByLabelText("Label"));
    await userEvent.type(within(form).getByLabelText("Label"), "Card, Kannada");
    await userEvent.selectOptions(within(form).getByLabelText("Kind"), "image");
    await userEvent.selectOptions(within(form).getByLabelText("Language"), "kn");
    await userEvent.click(within(form).getByRole("button", { name: "Save changes" }));

    const call = await sent(calls, (c) => c.init?.method === "PATCH");
    expect(call.path).toBe("/api/ceremonies/c2/assets/a1");
    expect(JSON.parse(String(call.init?.body))).toEqual({ label: "Card, Kannada", kind: "image", language: "kn" });
  });

  it("starts an upload with the chosen language", async () => {
    stubUpload(204);
    const calls = serve({
      ...admin,
      "/api/ceremonies/c2/assets": (init) =>
        init?.method === "POST" ? { status: 201, body: { asset: asset({ id: "n1" }), upload: { url: "/u", fields: { key: "k" }, expires_at: 1 } } } : { body: { assets: [] } },
      "/api/ceremonies/c2/assets/n1/confirm": { body: asset({ id: "n1" }) },
    });
    render(<App />);
    await screen.findByText("No assets yet.");

    await userEvent.upload(screen.getByLabelText("File"), new File([new Uint8Array(10)], "k.png", { type: "image/png" }));
    await userEvent.selectOptions(screen.getAllByLabelText("Language")[0], "ta");
    await userEvent.click(screen.getByRole("button", { name: "Upload" }));

    const start = await sent(calls, (c) => c.path === "/api/ceremonies/c2/assets" && c.init?.method === "POST");
    expect(JSON.parse(String(start.init?.body)).language).toBe("ta");
  });

  it("moves an asset up with one PUT of the new order", async () => {
    const calls = serve({ ...admin, ...listing([asset({ id: "a1", label: "First" }), asset({ id: "a2", label: "Second" })]), "/api/ceremonies/c2/assets/order": { body: { assets: [] } } });
    render(<App />);

    expect(await screen.findByRole("button", { name: "Move First up" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Move Second up" }));

    const call = await sent(calls, (c) => c.init?.method === "PUT");
    expect(JSON.parse(String(call.init?.body))).toEqual({ order: ["a2", "a1"] });
  });

  it("marks Shared by default and clears it, and badges the shared one with its language", async () => {
    const calls = serve({
      ...admin,
      ...listing([asset({ id: "a1", language: "kn", shared_by_default: true }), asset({ id: "a2", label: "Other", language: "en" })]),
      "/api/ceremonies/c2/assets/a1/shared-by-default": { body: asset() },
      "/api/ceremonies/c2/assets/a2/shared-by-default": { body: asset() },
    });
    render(<App />);

    const [shared, other] = await screen.findAllByTestId("asset");
    expect(within(shared).getByText("Shared by default", { exact: true })).toBeInTheDocument();
    expect(shared).toHaveTextContent("Kannada");
    expect(within(other).queryByText("Shared by default", { exact: true })).not.toBeInTheDocument();
    await userEvent.click(within(other).getByRole("button", { name: /Make Shared by default/ }));
    await sent(calls, (c) => c.path.endsWith("/a2/shared-by-default") && c.init?.method === "POST");
    await userEvent.click(within(shared).getByRole("button", { name: /Clear Shared by default/ }));
    await sent(calls, (c) => c.path.endsWith("/a1/shared-by-default") && c.init?.method === "DELETE");
  });

  it("retires an asset, lists retired ones apart and restores them", async () => {
    const calls = serve({
      ...admin,
      ...listing([asset({ id: "a1", label: "Current" }), asset({ id: "a2", label: "Old card", retired: true })]),
      "/api/ceremonies/c2/assets/a1/retire": { body: asset() },
      "/api/ceremonies/c2/assets/a2/restore": { body: asset() },
    });
    render(<App />);

    const retired = await screen.findByTestId("retired-assets");
    expect(within(retired).getByRole("heading", { name: "Retired (1)" })).toBeInTheDocument();
    expect(within(retired).getByText("Old card")).toBeInTheDocument();
    expect(within(retired).queryByRole("button", { name: /Retire/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retire Current" }));
    await sent(calls, (c) => c.path.endsWith("/a1/retire"));
    await userEvent.click(within(retired).getByRole("button", { name: "Restore Old card" }));
    await sent(calls, (c) => c.path.endsWith("/a2/restore"));
  });

  it("offers Delete file only to the Super Admin, warns first, and deletes only after the second press", async () => {
    const old = asset({ id: "a2", label: "Old card", retired: true });
    const calls = serve({ ...superAdmin, ...listing([old]), "/api/ceremonies/c2/assets/a2/delete-file": { body: old } });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Delete file Old card" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Any link already sent stops working within the hour");
    expect(calls.some((c) => c.path.endsWith("/delete-file"))).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Delete file for good: Old card" }));
    await sent(calls, (c) => c.path.endsWith("/a2/delete-file") && c.init?.method === "POST");
  });

  it("gives an Admin no Delete file button, and shows a deleted asset as gone with no way back", async () => {
    serve({ ...admin, ...listing([asset({ id: "a2", label: "Old card", retired: true, deleted: true, address: null })]) });
    render(<App />);

    const gone = await screen.findByTestId("asset");
    expect(gone).toHaveTextContent("File deleted");
    expect(within(gone).queryByRole("button", { name: /Delete file|Restore|Edit|Copy/ })).not.toBeInTheDocument();
  });

  it("flags assets uploaded before the latest schedule change without hiding any button", async () => {
    serve({ ...admin, ...listing([asset({ before_schedule_change: true })]) });
    render(<App />);

    const flagged = await screen.findByTestId("asset");
    expect(flagged).toHaveTextContent("Uploaded before the latest schedule change");
    expect(within(flagged).getByRole("button", { name: "Copy address of Wedding card" })).toBeEnabled();
  });

  it("shows an Inviter no keeping buttons", async () => {
    serve({ ...config, ...access("inviter", ["send_to_circle"]), ...ceremony, ...listing([asset(), asset({ id: "a2", label: "Old", retired: true })]) });
    render(<App />);

    await screen.findByAltText("Preview of Wedding card");
    expect(screen.queryByRole("button", { name: /Edit|Retire|Restore|Move|Shared by default|Delete file/ })).not.toBeInTheDocument();
  });
});

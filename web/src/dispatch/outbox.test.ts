import { beforeEach, describe, expect, it, vi } from "vitest";
import { didNotSend, flush, onDelivered, pending, tapSend } from "./outbox";

// The on-device outbox of Personal sends (Spec 4.4, #214): a tap is recorded once even when the
// network drops while the mail app opens.

const body = {
  client_id: "11111111-1111-4111-8111-111111111111", channel: "email", contact_id: "c1", language: "en",
  message_version: "0123456789ab", ceremony_ids: ["r"],
};
const entry = { owner: "me", householdId: "h1", body };

function serve(handle: (url: string) => Response | Promise<Response>) {
  const calls: { url: string; body: string; keepalive?: boolean }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/auth/me") return new Response(JSON.stringify({ id: "me" }));
      calls.push({ url, body: String(init?.body ?? ""), keepalive: init?.keepalive });
      return handle(url);
    }),
  );
  return calls;
}
const offline = () => Promise.reject(new TypeError("offline"));
const made = () => new Response(JSON.stringify({ id: "d1" }), { status: 201 });

beforeEach(() => localStorage.clear());

describe("the dispatch outbox", () => {
  it("records the tap at once, with keepalive", async () => {
    const calls = serve(made);

    expect(await tapSend(entry)).toEqual({ recorded: true, id: "d1" });

    expect(calls).toEqual([{ url: "/api/households/h1/dispatches", body: JSON.stringify(body), keepalive: true }]);
    expect(pending()).toEqual([]);
  });

  it("keeps a failed one and sends it again with the same client id on the next flush, once", async () => {
    serve(offline);
    expect(await tapSend(entry)).toEqual({ recorded: false });
    expect(pending()).toHaveLength(1);

    const calls = serve(made);
    await Promise.all([flush(), flush()]);
    await flush();

    expect(calls.map((c) => JSON.parse(c.body).client_id)).toEqual([body.client_id]);
    expect(pending()).toEqual([]);
  });

  it("keeps it when the server is failing or the session ended, and drops one it refuses", async () => {
    serve(() => new Response("{}", { status: 503 }));
    await tapSend(entry);
    serve(() => new Response("{}", { status: 401 }));
    await flush();
    expect(pending()).toHaveLength(1);

    serve(() => new Response("{}", { status: 404 }));
    await flush();
    expect(pending()).toEqual([]);
  });

  it("never sends another person's tap", async () => {
    serve(offline);
    await tapSend({ ...entry, owner: "someone-else" });

    const calls = serve(made);
    await flush();

    expect(calls).toEqual([]);
    expect(pending()).toHaveLength(1);
  });

  it("marks a still unrecorded one Not sent once it has been recorded", async () => {
    serve(offline);
    await tapSend(entry);
    await didNotSend(entry, undefined);

    const calls = serve((url) => (url.endsWith("/not-sent") ? new Response("{}") : made()));
    await flush();

    expect(calls.map((c) => c.url)).toEqual(["/api/households/h1/dispatches", "/api/dispatches/d1/not-sent"]);
    expect(pending()).toEqual([]);
  });

  it("marks Not sent a tap that a flush already recorded and dropped, by sending the same tap again", async () => {
    serve(offline);
    await tapSend(entry);
    serve(made);
    await flush();
    expect(pending()).toEqual([]);

    // The screen never learnt the Dispatch's id; the API answers the same client id with it.
    const calls = serve((url) => (url.endsWith("/not-sent") ? new Response("{}") : new Response(JSON.stringify({ id: "d1" }))));
    expect(await didNotSend(entry, undefined)).toEqual({ recorded: true, id: "d1" });

    expect(calls.map((c) => c.url)).toEqual(["/api/households/h1/dispatches", "/api/dispatches/d1/not-sent"]);
    expect(pending()).toEqual([]);
  });

  it("answers refused, and stops, for a tap the API will never record", async () => {
    serve(() => new Response("{}", { status: 409 }));
    expect(await tapSend(entry)).toEqual({ recorded: false, refused: true });

    const calls = serve(() => new Response("{}", { status: 409 }));
    expect(await didNotSend(entry, undefined)).toEqual({ recorded: false, refused: true });

    expect(calls.map((c) => c.url)).toEqual(["/api/households/h1/dispatches"]);
    expect(pending()).toEqual([]);
  });

  it("tells whoever is listening how each tap ended, however it was sent", async () => {
    serve(offline);
    await tapSend(entry);
    const heard: unknown[] = [];
    const stop = onDelivered((clientId, result) => heard.push([clientId, result]));

    serve(made);
    await flush();
    stop();

    expect(heard).toEqual([[body.client_id, { recorded: true, id: "d1" }]]);
  });
});

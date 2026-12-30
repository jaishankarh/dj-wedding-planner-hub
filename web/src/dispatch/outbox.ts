import { apiFetch } from "../api";

// The on-device outbox of Personal sends (Spec 4.4, #214). A tap is written here before the request
// starts, so a dropped connection never loses it; the same client id is sent again on the next screen
// load, and the API records it once. An entry holds ids and codes only: no message, link or Contact value.

export type Tap = {
  client_id: string; channel: string; contact_id: string | null; language: string; message_version: string; ceremony_ids: string[];
  assets?: { id: string; how: "attached" | "linked" }[];
  /** The Send Run this tap was made in (#217). */
  send_run_id?: string;
  guest_id?: string; // one Guest's Guest Link
};
export type Entry = { owner: string; householdId: string; body: Tap; id?: string; notSent?: boolean };

const KEY = "dispatch-outbox";

export function pending(): Entry[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]");
  } catch {
    return [];
  }
}

const keyOf = (e: Entry) => e.body.client_id;

function put(entry: Entry) {
  const rest = pending().filter((e) => keyOf(e) !== keyOf(entry));
  localStorage.setItem(KEY, JSON.stringify([...rest, entry]));
}

function drop(entry: Entry) {
  localStorage.setItem(KEY, JSON.stringify(pending().filter((e) => keyOf(e) !== keyOf(entry))));
}

const current = (key: string) => pending().find((e) => keyOf(e) === key);

/** Whether the server's answer means "try again later". Any other refusal will never succeed. */
const retryable = (status: number) => status === 401 || status === 408 || status === 429 || status >= 500;

/**
 * How a delivery ended. `refused`: the API will never take it (with `recorded` false there is no
 * Dispatch at all; with `recorded` true it stayed marked as sent). `waiting`: recorded, and "not sent"
 * still has to reach the server.
 */
export type Result = { recorded: boolean; id?: string; refused?: boolean; waiting?: boolean };

const running = new Map<string, Promise<Result>>();
const listeners = new Set<(clientId: string, result: Result) => void>();

/** Hears how each tap ended, also one sent by a later flush. Returns the unsubscribe. */
export function onDelivered(listener: (clientId: string, result: Result) => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** Sends what one entry still owes: the record, then "not sent" if asked. One at a time per entry. */
function deliver(key: string): Promise<Result> {
  let run = running.get(key);
  if (!run) {
    run = send(key)
      .then((result) => {
        listeners.forEach((listener) => listener(key, result));
        return result;
      })
      .finally(() => running.delete(key));
    running.set(key, run);
  }
  return run;
}

async function send(key: string): Promise<Result> {
  let entry = current(key);
  if (!entry) return { recorded: true };
  try {
    if (!entry.id) {
      const response = await apiFetch(`/households/${entry.householdId}/dispatches`, {
        method: "POST", body: JSON.stringify(entry.body), keepalive: true,
      });
      if (!response.ok) {
        if (retryable(response.status)) return { recorded: false };
        drop(entry);
        return { recorded: false, refused: true };
      }
      const id = (await response.json()).id as string;
      entry = { ...(current(key) ?? entry), id }; // "I didn't send it" may have been pressed meanwhile
      put(entry);
    }
    const id = entry.id!;
    if (entry.notSent) {
      const response = await apiFetch(`/dispatches/${id}/not-sent`, { method: "POST", keepalive: true });
      if (!response.ok) {
        if (retryable(response.status)) return { recorded: true, id, waiting: true };
        drop(entry);
        return { recorded: true, id, refused: true };
      }
    }
    drop(entry);
    return { recorded: true, id };
  } catch {
    return { recorded: false };
  }
}

/** The sender tapped: remember it, then record it now. */
export function tapSend(entry: Entry): Promise<Result> {
  put(entry);
  return deliver(keyOf(entry));
}

/**
 * "I didn't send it", whether or not the tap has reached the server yet (`id` once the screen knows
 * it). A tap already recorded and dropped from the queue is sent again with its client id, which the
 * API answers with the same Dispatch, and that one is marked.
 */
export function didNotSend(tap: Entry, id: string | undefined): Promise<Result> {
  put({ ...(current(keyOf(tap)) ?? { ...tap, id }), notSent: true });
  return deliver(keyOf(tap));
}

/** Sends everything the signed-in person still owes. Called on each screen load and when back online. */
export async function flush(): Promise<void> {
  if (pending().length === 0) return;
  try {
    const me = await apiFetch("/auth/me");
    if (!me.ok) return;
    const { id } = await me.json();
    for (const entry of pending()) {
      if (entry.owner === id) await deliver(keyOf(entry));
    }
  } catch {
    // Offline: the next screen load tries again.
  }
}

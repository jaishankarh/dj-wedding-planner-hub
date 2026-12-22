import { apiFetch } from "../api";

// The on-device outbox of Personal sends (Spec 4.4, #214). A tap is written here before the request
// starts, so a dropped connection never loses it; the same client id is sent again on the next screen
// load, and the API records it once. An entry holds ids and codes only: no message, link or Contact value.

export type Tap = {
  client_id: string; channel: string; contact_id: string; language: string; message_version: string; ceremony_ids: string[];
};
export type Entry = { owner: string; householdId: string; body?: Tap; clientId?: string; id?: string; notSent?: boolean };

const KEY = "dispatch-outbox";

export function pending(): Entry[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]");
  } catch {
    return [];
  }
}

const keyOf = (e: Entry) => e.body?.client_id ?? e.clientId ?? e.id;

function put(entry: Entry) {
  const rest = pending().filter((e) => keyOf(e) !== keyOf(entry));
  localStorage.setItem(KEY, JSON.stringify([...rest, entry]));
}

function drop(entry: Entry) {
  localStorage.setItem(KEY, JSON.stringify(pending().filter((e) => keyOf(e) !== keyOf(entry))));
}

const current = (key: string | undefined) => pending().find((e) => keyOf(e) === key);

/** Whether the server's answer means "try again later". Any other refusal will never succeed. */
const retryable = (status: number) => status === 401 || status === 408 || status === 429 || status >= 500;

const running = new Map<string, Promise<Result>>();
export type Result = { recorded: boolean; id?: string };

/** Sends what one entry still owes: the record, then "not sent" if asked. One at a time per entry. */
function deliver(key: string): Promise<Result> {
  let run = running.get(key);
  if (!run) {
    run = send(key).finally(() => running.delete(key));
    running.set(key, run);
  }
  return run;
}

async function send(key: string): Promise<Result> {
  let entry = current(key);
  if (!entry) return { recorded: true };
  try {
    if (!entry.id && entry.body) {
      const response = await apiFetch(`/households/${entry.householdId}/dispatches`, {
        method: "POST", body: JSON.stringify(entry.body), keepalive: true,
      });
      if (!response.ok) {
        if (!retryable(response.status)) drop(entry);
        return { recorded: false };
      }
      const id = (await response.json()).id as string;
      entry = { ...(current(key) ?? entry), id }; // "I didn't send it" may have been pressed meanwhile
      put(entry);
    }
    const id = entry.id;
    if (entry.notSent && id) {
      const response = await apiFetch(`/dispatches/${id}/not-sent`, { method: "POST", keepalive: true });
      if (!response.ok && retryable(response.status)) return { recorded: true, id };
    } else if (current(key)?.notSent) return send(key);
    drop(entry);
    return { recorded: true, id };
  } catch {
    return { recorded: false };
  }
}

/** The sender tapped: remember it, then record it now. */
export function tapSend(entry: Entry & { body: Tap }): Promise<Result> {
  put(entry);
  return deliver(entry.body.client_id);
}

/** "I didn't send it", whether or not the tap has reached the server yet (`id` once it has). */
export function didNotSend(owner: string, householdId: string, clientId: string, id: string | undefined): Promise<Result> {
  put({ ...(current(clientId) ?? { owner, householdId, clientId, id }), notSent: true });
  return deliver(clientId);
}

/** Sends everything the signed-in person still owes. Called on each screen load and when back online. */
export async function flush(): Promise<void> {
  if (pending().length === 0) return;
  try {
    const me = await apiFetch("/auth/me");
    if (!me.ok) return;
    const { id } = await me.json();
    for (const entry of pending()) {
      if (entry.owner === id) await deliver(keyOf(entry)!);
    }
  } catch {
    // Offline: the next screen load tries again.
  }
}

import { vi } from "vitest";

export type Call = { path: string; init?: RequestInit };

/** The first recorded fetch call matching `match`, once it has been sent.
 *  The app's fetch wrapper hashes a write's body before sending it (crypto.subtle is
 *  async), so a call can land a moment after the click that caused it; under a busy
 *  test run, reading `calls` straight after the click was flaky. */
export async function sent(calls: Call[], match: (call: Call) => boolean): Promise<Call> {
  return vi.waitFor(() => {
    const call = calls.find(match);
    if (!call) throw new Error("the request hasn't been sent yet");
    return call;
  });
}

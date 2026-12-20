import { useEffect, useState } from "react";
import { linkFetch, linkToken } from "./api";

// The placeholder landing of a Magic Link (Spec 0.2, #155): `/h#<token>` for a Household Link,
// `/g#<token>` for a Guest Link (ADR-030). The token is read from the address's fragment, which
// browsers never send to a server, and goes to the API only in the X-Link-Token header.
// Spec 4.3 builds the real link pages here, and Spec 4.2 puts this text through the translation layer.

type State = { state: "checking" } | { state: "ok"; kind: "household" | "guest" } | { state: "broken" };

const HEADINGS = {
  household: "Your family's invitation link works",
  guest: "Your personal invitation link works",
};

export function LinkLanding() {
  const [result, setResult] = useState<State>({ state: "checking" });

  useEffect(() => {
    let live = true;
    const token = linkToken(window.location.hash);
    (async () => {
      if (!token) return setResult({ state: "broken" });
      try {
        const response = await linkFetch("/link", token);
        const body = response.ok ? ((await response.json()) as { kind?: string }) : null;
        if (!live) return;
        if (body?.kind === "household" || body?.kind === "guest") setResult({ state: "ok", kind: body.kind });
        else setResult({ state: "broken" });
      } catch {
        if (live) setResult({ state: "broken" });
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <p className="text-xs font-medium uppercase tracking-widest text-rose-700">Wedding invitation</p>
      </header>
      {result.state === "checking" ? (
        <p className="text-base text-stone-600" role="status">Opening your link…</p>
      ) : result.state === "ok" ? (
        <section className="flex flex-col gap-3 rounded-2xl border border-stone-200 bg-white px-5 py-6">
          <h1 className="text-2xl font-semibold text-stone-900">{HEADINGS[result.kind]}</h1>
          <p className="text-base text-stone-700">
            Your invitation, with the Ceremonies and your RSVP, will appear here soon. Keep this message so you can open it again.
          </p>
        </section>
      ) : (
        <section className="flex flex-col gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-6">
          <h1 className="text-2xl font-semibold text-stone-900">This link doesn't work</h1>
          <p className="text-base text-stone-700">
            It may be old or incomplete. Please ask the person who sent it to you for a new link.
          </p>
        </section>
      )}
    </main>
  );
}

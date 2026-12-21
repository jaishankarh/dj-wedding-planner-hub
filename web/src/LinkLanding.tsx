import { useEffect, useState } from "react";
import { linkFetch, linkToken } from "./api";
import { GuestFrame } from "./guest/GuestFrame";
import { languageFromAddress } from "./guest/i18n";
import { useT } from "./guest/useT";
import { phoneText, type HelpNumber } from "./helpNumber";

// The placeholder landing of a Magic Link (Spec 0.2, #155): `/h#<token>` for a Household Link,
// `/g#<token>` for a Guest Link (ADR-030). The token is read from the address's fragment, which
// browsers never send to a server, and goes to the API only in the X-Link-Token header.
// Spec 4.3 builds the real link pages here. The "link not found" answer goes through the
// translation layer (Spec 4.2) and shows the Help Number (Spec 5.1, #273); with no Household to
// go by, its language is `?lang=` or the browser's, until Spec 4.2's picker (#168) lands here.

type State = { state: "checking" } | { state: "ok"; kind: "household" | "guest" } | { state: "broken" };

const HEADINGS = {
  household: "Your family's invitation link works",
  guest: "Your personal invitation link works",
};

export function LinkLanding() {
  return (
    <GuestFrame language={languageFromAddress()}>
      <Landing />
    </GuestFrame>
  );
}

function Landing() {
  const t = useT();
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
        <p className="text-base text-stone-600" role="status">{t("link.checking")}</p>
      ) : result.state === "ok" ? (
        <section className="flex flex-col gap-3 rounded-2xl border border-stone-200 bg-white px-5 py-6">
          <h1 className="text-2xl font-semibold text-stone-900">{HEADINGS[result.kind]}</h1>
          <p className="text-base text-stone-700">
            Your invitation, with the Ceremonies and your RSVP, will appear here soon. Keep this message so you can open it again.
          </p>
        </section>
      ) : (
        <section className="flex flex-col gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-5 py-6">
          <h1 className="text-2xl font-semibold text-stone-900">{t("link.not_found.title")}</h1>
          <p className="text-base text-stone-700">{t("link.not_found.body")}</p>
          <HelpLine />
        </section>
      )}
    </main>
  );
}

const SLOT = "\u0000";

/** "Can't get in? Call <name> on <phone>." with the phone as a tap-to-call link; nothing when none is set. */
export function HelpLine() {
  const t = useT();
  const [help, setHelp] = useState<HelpNumber | null>(null);

  useEffect(() => {
    let live = true;
    fetch("/api/help-number", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => live && body?.name && body?.phone && setHelp({ name: body.name, phone: body.phone }))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  if (!help) return null;
  // The translation may put {phone} anywhere; split the filled line there and put the link in.
  const [before, after = ""] = t("help_number.line", { name: help.name, phone: SLOT }).split(SLOT);
  return (
    <p className="text-base text-stone-800">
      {before}
      <a href={`tel:${help.phone}`} className="font-semibold text-rose-700 underline">
        {phoneText(help.phone)}
      </a>
      {after}
    </p>
  );
}

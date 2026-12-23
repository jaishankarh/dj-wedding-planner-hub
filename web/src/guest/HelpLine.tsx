import { useEffect, useState } from "react";
import { phoneText, type HelpNumber } from "../helpNumber";
import { useT } from "./useT";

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

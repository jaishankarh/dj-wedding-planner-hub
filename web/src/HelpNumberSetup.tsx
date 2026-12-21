import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { phoneText, type HelpNumber } from "./helpNumber";
import { NoPermission } from "./NoPermission";
import { Page, card, input, primary, secondary } from "./ui";
import { useMyAccess } from "./useMyAccess";

// The Help Number (Spec 5.1, #273): the name and phone number Guests call when they can't get in.
// Holders of Manage Setup set or clear it here; the "link not found" page, the Card QR page and
// the Auto-Reply all show the same one. Staff screen: English only.

const PROBLEMS: Record<string, string> = {
  invalid_phone: "That phone number can't be used. Type 10 digits, or + and the country code.",
  invalid_name: "The name must be 1 to 80 characters.",
  name_and_phone_needed: "Give both a name and a phone number, or press Clear.",
};

export function HelpNumberSetup() {
  const access = useMyAccess();
  const allowed = !!access?.permissions.includes("manage_setup");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [message, setMessage] = useState<{ kind: "status" | "alert"; text: string } | null>(null);

  useEffect(() => {
    if (!allowed) return;
    let live = true;
    apiFetch("/settings/help-number")
      .then(async (r) => {
        if (!live || !r.ok) return;
        const body = (await r.json()) as Partial<HelpNumber>;
        setName(body.name ?? "");
        setPhone(body.phone ? phoneText(body.phone) : "");
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [allowed]);

  if (access && !allowed) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  async function put(body: { name: string | null; phone: string | null }) {
    setMessage(null);
    const response = await apiFetch("/settings/help-number", { method: "PUT", body: JSON.stringify(body) });
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) return setMessage({ kind: "alert", text: PROBLEMS[answer.error] ?? "That didn't work. Try again." });
    setName(answer.name ?? "");
    setPhone(answer.phone ? phoneText(answer.phone) : "");
    setMessage(
      answer.name
        ? { kind: "status", text: `Saved. Guests now see ${answer.name}, ${phoneText(answer.phone)}.` }
        : { kind: "status", text: "Cleared. Guests see no Help Number." },
    );
  }

  return (
    <Page eyebrow="Setup" title="Help Number" back={{ to: "/setup", label: "Setup" }}>
      <p className="text-sm text-stone-600">
        The person Guests call when they can't get into their link or the wedding card's QR code. It is shown on the Card QR page,
        on "link not found" pages and in every Auto-Reply, so pick someone who can send a Household its link.
      </p>
      <form
        className={card}
        onSubmit={(e) => {
          e.preventDefault();
          void put({ name, phone });
        }}
      >
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
          Name
          <input className={input} value={name} maxLength={80} autoComplete="off" onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
          Phone number
          <input className={input} value={phone} type="tel" inputMode="tel" autoComplete="off" onChange={(e) => setPhone(e.target.value)} />
        </label>
        <div className="flex gap-3">
          <button type="submit" className={`${primary} flex-1`}>Save</button>
          <button type="button" className={`${secondary} flex-1`} onClick={() => void put({ name: null, phone: null })}>
            Clear
          </button>
        </div>
      </form>
      {message && (
        <p role={message.kind} className={message.kind === "alert" ? "text-sm text-red-700" : "rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-800"}>
          {message.text}
        </p>
      )}
    </Page>
  );
}

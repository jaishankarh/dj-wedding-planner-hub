import { useEffect, useState } from "react";
import { NoPermission } from "../NoPermission";
import { Page, card, primary, secondary } from "../ui";
import { useMyAccess } from "../useMyAccess";
import { cardAddress, drawPng, printedAddress, qrSvg } from "./cardQr";

// Setup -> Card QR (Spec 5.1, #280): the one QR code printed on every wedding card, for the card
// designer. Drawn here from this app's own origin (production's in production); any other
// environment marks the address TEST so a staging code never reaches the printer.

function save(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function CardQrSetup() {
  const access = useMyAccess();
  const [environment, setEnvironment] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    fetch("/config.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((body) => live && setEnvironment(typeof body?.environment === "string" ? body.environment : "unknown"))
      .catch(() => live && setEnvironment("unknown"));
    return () => {
      live = false;
    };
  }, []);

  if (access && !access.permissions.includes("manage_setup")) return <main className="mx-auto max-w-md px-5 py-8"><NoPermission /></main>;

  const origin = window.location.origin;
  const address = cardAddress(origin);
  const printed = printedAddress(origin);
  const svg = qrSvg(address);
  const test = environment !== null && environment !== "production";

  function downloadPng() {
    const canvas = document.createElement("canvas");
    drawPng(canvas, address);
    canvas.toBlob((blob) => blob && save(blob, "card-qr.png"), "image/png");
  }

  return (
    <Page eyebrow="Setup" title="Card QR" back={{ to: "/setup", label: "Setup" }}>
      <p className="text-sm text-stone-600">
        Every printed card carries this one code with the address under it. Guests scan it, or type the address, to reach their
        Household's RSVP. Give both downloads and the address to the card designer.
      </p>
      <section aria-label="The Card QR" className={`${card} items-center`}>
        {test && (
          <p data-testid="card-qr-test-mark" className="self-stretch rounded-lg bg-amber-400 px-3 py-2 text-center text-sm font-semibold text-stone-900">
            TEST <span className="font-normal">· this is the {environment} address; never print it</span>
          </p>
        )}
        <div role="img" aria-label={`QR code for ${printed}`} className="w-60 max-w-full [&>svg]:h-auto [&>svg]:w-full" dangerouslySetInnerHTML={{ __html: svg }} />
        <p className="text-sm text-stone-500">Print under the code:</p>
        <p data-testid="card-qr-address" className="select-all text-xl font-semibold text-stone-900">{printed}</p>
      </section>
      <div className="flex gap-3">
        <button type="button" className={`${primary} flex-1`} onClick={() => save(new Blob([svg], { type: "image/svg+xml" }), "card-qr.svg")}>
          Download SVG
        </button>
        <button type="button" className={`${secondary} flex-1`} onClick={downloadPng}>
          Download PNG
        </button>
      </div>
      <p className="rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-800">
        Scan the printed proof with a phone before printing them all: it must open the Card QR page at {printed}. The SVG scales to
        any size; the PNG is 1200 px square. Keep the white border around the code.
      </p>
    </Page>
  );
}

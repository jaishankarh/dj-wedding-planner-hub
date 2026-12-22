import { useState } from "react";
import { LANGUAGE_NAMES } from "./i18n";
import { ASSET_KEYS, type LinkAsset, type LinkExternalLinks } from "./linkTypes";
import { useT } from "./useT";

// A Ceremony's Assets and External Links on the link pages (Spec 4.3, #206), read-only. Addresses are the public
// ones on the app's own origin, so the CSP (`default-src 'self'`) covers them. A picture or video that won't load
// becomes a link to the same address.

const LINK = "flex min-h-11 items-center justify-center rounded-lg border border-stone-300 px-4 text-center text-base font-semibold text-rose-700";

export function CeremonyMedia({ assets = [], links = {} }: { assets?: LinkAsset[]; links?: LinkExternalLinks }) {
  const t = useT();
  if (assets.length === 0 && !links.photo_album && !links.live_stream) return null;
  return (
    <div className="flex flex-col gap-3">
      {assets.map((asset) => <Asset key={asset.id} asset={asset} />)}
      {links.live_stream && <NewTab href={links.live_stream}>{t("link.media.live_stream")}</NewTab>}
      {links.photo_album && <NewTab href={links.photo_album}>{t("link.media.photo_album")}</NewTab>}
    </div>
  );
}

function Asset({ asset }: { asset: LinkAsset }) {
  const t = useT();
  const [failed, setFailed] = useState(false);
  // What it is, in the page's language; the staff-written label stays with staff.
  const label = t(ASSET_KEYS[asset.kind]) + (asset.language ? ` · ${LANGUAGE_NAMES[asset.language]}` : "");
  if (failed) return <NewTab href={asset.url}>{t("link.media.open", { label })}</NewTab>;
  if (asset.content_type.startsWith("image/"))
    return (
      <img src={asset.url} alt={label} loading="lazy" decoding="async" onError={() => setFailed(true)}
        className="aspect-[5/7] w-full rounded-lg bg-stone-100 object-contain" />
    );
  if (asset.content_type.startsWith("video/"))
    return (
      <video src={asset.url} aria-label={label} controls playsInline preload="none" onError={() => setFailed(true)}
        className="aspect-video w-full rounded-lg bg-stone-100" />
    );
  return <NewTab href={asset.url}>{t("link.media.open_pdf", { label })}</NewTab>;
}

function NewTab({ href, children }: { href: string; children: string }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={LINK}>
      {children}
    </a>
  );
}

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";
import { uploadToStorage } from "./storageUpload";
import { useMyAccess } from "./useMyAccess";
import { card, input, primary, secondary } from "./ui";

// The Ceremony Assets half of the Ceremony screen's "Assets & links" section (Spec 3.2, #178): Cards, Images and Videos for one Ceremony.
// Ceremonies.tsx draws the section and its heading; ExternalLinks.tsx (#180) is the other half.
// Keeping them right (#179): edit, reorder, Shared by default, Retire and Restore, and the Super Admin's Delete file.
// Writes need Manage Invitations; the list also shows for Send to Circle (read-only); Delete file needs Delete Ceremony Asset Files
// (the Super Admin alone). The API decides every call.

export type Asset = {
  id: string;
  kind: "card" | "image" | "video";
  label: string;
  status: "uploading" | "ready" | "failed";
  content_type: string;
  size: number;
  file_name: string;
  uploaded_by: string;
  uploaded_at: string;
  address: string | null;
  failure: { code: string; message: string } | null;
  language: Language | null;
  position: number;
  shared_by_default: boolean;
  retired: boolean;
  deleted: boolean;
  before_schedule_change: boolean;
};

export type Language = "en" | "kn" | "ta" | "hi";
const LANGUAGES: { key: Language; label: string }[] = [
  { key: "en", label: "English" },
  { key: "kn", label: "Kannada" },
  { key: "ta", label: "Tamil" },
  { key: "hi", label: "Hindi" },
];
const languageName = (language: Language | null) => LANGUAGES.find((l) => l.key === language)?.label ?? "Any language";

type Notice = { kind: "status" | "alert"; text: string };

const KINDS: { key: Asset["kind"]; label: string }[] = [
  { key: "card", label: "Card" },
  { key: "image", label: "Image" },
  { key: "video", label: "Video" },
];
const ACCEPT = "application/pdf,image/jpeg,image/png,image/webp,video/mp4";
const MB = 1024 * 1024;
const CAPS: Record<string, number> = { "application/pdf": 15 * MB, "image/jpeg": 15 * MB, "image/png": 15 * MB, "image/webp": 15 * MB, "video/mp4": 50 * MB };

const PROBLEMS: Record<string, string> = {
  unknown_kind: "Choose Card, Image or Video.",
  type_not_allowed: "That kind of file can't be used here. Cards and Images are PDF, JPEG, PNG or WebP; Videos are MP4.",
  too_large: "That file is too big. Cards and Images can be up to 15 MB; Videos up to 50 MB.",
  invalid_size: "That file is empty or its size could not be read.",
  invalid_label: "Give it a short label (up to 80 characters).",
  invalid_file_name: "That file's name could not be used.",
  not_found: "That Ceremony or asset isn't there any more. Reload the page.",
  not_uploaded: "The file hasn't arrived yet. Wait a moment and try again, or remove it and upload again.",
  already_failed: "That upload failed and can only be removed.",
  asset_is_ready: "A finished asset can't be removed here.",
  unknown_language: "Choose English, Kannada, Tamil, Hindi or any language.",
  invalid_request: "That change couldn't be understood. Try again.",
  invalid_order: "The order couldn't be saved. Reload the page and try again.",
  asset_deleted: "That file was deleted for good, so it can't be changed or restored.",
  not_current: "Only a finished asset that isn't retired can be Shared by default.",
  not_ready: "That upload isn't finished, so this can't be done to it.",
  forbidden: "You don't have permission to do that.",
  storage_unavailable: "The file store didn't answer. Try again in a minute.",
};
const problem = (code: unknown) => (typeof code === "string" && PROBLEMS[code]) || "That didn't work. Try again.";

export function sizeText(bytes: number): string {
  return bytes >= MB ? `${(bytes / MB).toFixed(bytes >= 10 * MB ? 0 : 1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function whenText(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
}

function kindFor(file: File): Asset["kind"] {
  return file.type === "video/mp4" ? "video" : "card";
}

function labelFor(file: File): string {
  return file.name.replace(/\.[^.]+$/, "").slice(0, 80);
}

function Preview({ asset }: { asset: Asset }) {
  if (asset.status !== "ready" || !asset.address) return null;
  if (asset.content_type.startsWith("image/")) return <img src={asset.address} alt={`Preview of ${asset.label}`} className="h-40 w-full rounded-lg bg-stone-100 object-contain" />;
  if (asset.content_type.startsWith("video/")) return <video src={asset.address} controls preload="metadata" aria-label={`Video: ${asset.label}`} className="w-full rounded-lg bg-stone-100" />;
  return <a href={asset.address} target="_blank" rel="noopener noreferrer" className="text-sm font-medium text-rose-700">Open the PDF in a new tab</a>;
}

type Actions = {
  mayWrite: boolean;
  mayDelete: boolean;
  onCopy: (a: Asset) => void;
  onRemove: (a: Asset) => void;
  onMove: (a: Asset, by: -1 | 1) => void;
  onShare: (a: Asset) => void;
  onRetire: (a: Asset) => void;
  onRestore: (a: Asset) => void;
  onDeleteFile: (a: Asset) => void;
  onSave: (a: Asset, changes: { label: string; kind: Asset["kind"]; language: Language | null }) => void;
};

function EditForm({ asset, onSave, onCancel }: { asset: Asset; onSave: Actions["onSave"]; onCancel: () => void }) {
  const [label, setLabel] = useState(asset.label);
  const [kind, setKind] = useState(asset.kind);
  const [language, setLanguage] = useState<Language | "">(asset.language ?? "");
  return (
    <form
      aria-label={`Edit ${asset.label}`}
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(asset, { label, kind, language: language || null });
      }}
    >
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
        Label
        <input className={input} value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
        Kind
        <select className={input} value={kind} onChange={(e) => setKind(e.target.value as Asset["kind"])}>
          {KINDS.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
        Language
        <select className={input} value={language} onChange={(e) => setLanguage(e.target.value as Language | "")}>
          <option value="">Any language</option>
          {LANGUAGES.map((l) => <option key={l.key} value={l.key}>{l.label}</option>)}
        </select>
      </label>
      <div className="flex gap-3">
        <button type="submit" className={`${primary} flex-1`}>Save changes</button>
        <button type="button" onClick={onCancel} className={`${secondary} flex-1`}>Cancel</button>
      </div>
    </form>
  );
}

function AssetCard({ asset, actions, first, last }: { asset: Asset; actions: Actions; first: boolean; last: boolean }) {
  const kind = KINDS.find((k) => k.key === asset.kind)?.label ?? asset.kind;
  const [editing, setEditing] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const ready = asset.status === "ready" && !asset.deleted;
  const current = ready && !asset.retired;
  return (
    <article data-testid="asset" className={`${card} gap-2`}>
      <Preview asset={asset} />
      <h3 className="text-base font-semibold text-stone-900">{asset.label}</h3>
      <p className="text-sm text-stone-600">{kind} · {languageName(asset.language)} · {sizeText(asset.size)} · {asset.uploaded_by} · {whenText(asset.uploaded_at)}</p>
      <div className="flex flex-wrap gap-2 empty:hidden">
        {asset.shared_by_default && <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-medium text-emerald-900">Shared by default</span>}
        {asset.retired && !asset.deleted && <span className="rounded-full bg-stone-200 px-3 py-1 text-xs font-medium text-stone-800">Retired: its address still works</span>}
        {asset.deleted && <span className="rounded-full bg-red-100 px-3 py-1 text-xs font-medium text-red-900">File deleted</span>}
        {asset.before_schedule_change && !asset.deleted && (
          <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-medium text-amber-900">Uploaded before the latest schedule change</span>
        )}
      </div>
      {asset.status === "uploading" && <p className="text-sm text-amber-800">Not finished: the upload never completed.</p>}
      {asset.status === "failed" && <p role="alert" className="text-sm text-red-700">Failed: {asset.failure?.message ?? "the upload failed."}</p>}
      {editing ? (
        <EditForm asset={asset} onSave={(a, c) => { actions.onSave(a, c); setEditing(false); }} onCancel={() => setEditing(false)} />
      ) : (
        <div className="flex flex-wrap gap-3">
          {ready && <button type="button" onClick={() => actions.onCopy(asset)} className={`${secondary} flex-1`} aria-label={`Copy address of ${asset.label}`}>Copy address</button>}
          {actions.mayWrite && asset.status !== "ready" && <button type="button" onClick={() => actions.onRemove(asset)} className={`${secondary} flex-1`} aria-label={`Remove ${asset.label}`}>Remove</button>}
          {actions.mayWrite && !asset.deleted && <button type="button" onClick={() => setEditing(true)} className={`${secondary} flex-1`} aria-label={`Edit ${asset.label}`}>Edit</button>}
          {actions.mayWrite && current && (
            <>
              <button type="button" onClick={() => actions.onMove(asset, -1)} disabled={first} className={`${secondary} flex-1 disabled:opacity-40`} aria-label={`Move ${asset.label} up`}>Move up</button>
              <button type="button" onClick={() => actions.onMove(asset, 1)} disabled={last} className={`${secondary} flex-1 disabled:opacity-40`} aria-label={`Move ${asset.label} down`}>Move down</button>
              <button type="button" onClick={() => actions.onShare(asset)} className={`${secondary} flex-1`} aria-label={`${asset.shared_by_default ? "Clear Shared by default for" : "Make Shared by default:"} ${asset.label}`}>
                {asset.shared_by_default ? "Clear Shared by default" : "Make Shared by default"}
              </button>
              <button type="button" onClick={() => actions.onRetire(asset)} className={`${secondary} flex-1`} aria-label={`Retire ${asset.label}`}>Retire</button>
            </>
          )}
          {actions.mayWrite && ready && asset.retired && <button type="button" onClick={() => actions.onRestore(asset)} className={`${secondary} flex-1`} aria-label={`Restore ${asset.label}`}>Restore</button>}
          {actions.mayDelete && ready && !confirmingDelete && (
            <button type="button" onClick={() => setConfirmingDelete(true)} className="flex-1 rounded-xl border border-red-300 bg-white px-4 py-3 text-center text-base font-medium text-red-800" aria-label={`Delete file ${asset.label}`}>Delete file</button>
          )}
        </div>
      )}
      {confirmingDelete && (
        <div role="alertdialog" aria-label={`Delete the file of ${asset.label}`} className="flex flex-col gap-2 rounded-xl border border-red-300 bg-red-50 p-3">
          <p className="text-sm text-red-900">
            Delete this file for good? Any link already sent stops working within the hour. This can&apos;t be undone; to just stop offering it, Retire it instead.
          </p>
          <div className="flex gap-3">
            <button type="button" onClick={() => { setConfirmingDelete(false); actions.onDeleteFile(asset); }} className="flex-1 rounded-xl bg-red-700 px-4 py-3 text-base font-medium text-white" aria-label={`Delete file for good: ${asset.label}`}>Delete for good</button>
            <button type="button" onClick={() => setConfirmingDelete(false)} className={`${secondary} flex-1`}>Keep it</button>
          </div>
        </div>
      )}
    </article>
  );
}

export function CeremonyAssets({ ceremonyId }: { ceremonyId: string }) {
  const access = useMyAccess();
  const mayWrite = !!access?.permissions.includes("manage_invitations");
  const mayDelete = !!access?.permissions.includes("delete_ceremony_asset_files");
  const mayRead = mayWrite || !!access?.permissions.includes("send_to_circle");
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [label, setLabel] = useState("");
  const [kind, setKind] = useState<Asset["kind"]>("card");
  const [language, setLanguage] = useState<Language | "">("");
  const [progress, setProgress] = useState<number | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const base = `/ceremonies/${ceremonyId}/assets`;

  const [version, setVersion] = useState(0); // bump to reload the list
  const reload = () => setVersion((v) => v + 1);

  useEffect(() => {
    if (!mayRead) return;
    let live = true;
    apiFetch(base)
      .then(async (response) => (live && response.ok ? setAssets((await response.json()).assets) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [mayRead, base, version]);

  if (!mayRead) return null;

  function choose(e: React.ChangeEvent<HTMLInputElement>) {
    const chosen = e.target.files?.[0] ?? null;
    setFile(chosen);
    setNotice(null);
    if (chosen) {
      setKind(kindFor(chosen));
      setLabel(labelFor(chosen));
    }
  }

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return setNotice({ kind: "alert", text: "Choose a file first." });
    if (!(file.type in CAPS)) return setNotice({ kind: "alert", text: PROBLEMS.type_not_allowed });
    if (file.size > CAPS[file.type]) return setNotice({ kind: "alert", text: PROBLEMS.too_large });
    setNotice(null);
    setProgress(0);
    try {
      const started = await apiFetch(base, {
        method: "POST",
        body: JSON.stringify({ kind, label, file_name: file.name, content_type: file.type, size: file.size, ...(language ? { language } : {}) }),
      });
      const begun = await started.json().catch(() => ({}));
      if (!started.ok) return setNotice({ kind: "alert", text: problem(begun.error) });
      const arrived = await uploadToStorage(begun.upload, file, setProgress);
      if (!arrived) {
        setNotice({ kind: "alert", text: "The upload didn't finish. Check your connection and try again; the unfinished upload is listed below, and you can remove it." });
        return;
      }
      setProgress(100);
      const confirmed = await apiFetch(`${base}/${begun.asset.id}/confirm`, { method: "POST", body: "{}" });
      const result = await confirmed.json().catch(() => ({}));
      if (confirmed.ok) {
        setNotice({ kind: "status", text: "Uploaded. It is ready to use." });
        setFile(null);
        setLabel("");
        if (picker.current) picker.current.value = "";
      } else setNotice({ kind: "alert", text: result.message ?? problem(result.error) });
    } catch {
      setNotice({ kind: "alert", text: "The upload didn't finish. Check your connection and try again." });
    } finally {
      setProgress(null);
      reload();
    }
  }

  async function copy(asset: Asset) {
    const address = new URL(asset.address!, window.location.origin).href;
    try {
      await navigator.clipboard.writeText(address);
      setNotice({ kind: "status", text: `Address of ${asset.label} copied.` });
    } catch {
      setNotice({ kind: "status", text: `Copy the address of ${asset.label}: ${address}` });
    }
  }

  /** One keeping call: say what happened, or why not, then reload the list. */
  async function keep(path: string, init: { method: string; body?: string }, done: string) {
    try {
      const response = await apiFetch(`${base}${path}`, init);
      if (response.ok) setNotice({ kind: "status", text: done });
      else setNotice({ kind: "alert", text: problem((await response.json().catch(() => ({}))).error) });
    } catch {
      setNotice({ kind: "alert", text: "That didn't work. Check your connection and try again." });
    }
    reload();
  }

  const current = (assets ?? []).filter((a) => a.status !== "ready" ? !a.retired : !a.retired && !a.deleted);
  const retired = (assets ?? []).filter((a) => a.retired || a.deleted);

  const actions: Actions = {
    mayWrite,
    mayDelete,
    onCopy: copy,
    onRemove: remove,
    onMove(asset, by) {
      const ids = (assets ?? []).filter((a) => !a.retired && !a.deleted && a.status === "ready").map((a) => a.id);
      const at = ids.indexOf(asset.id);
      if (at < 0 || at + by < 0 || at + by >= ids.length) return;
      [ids[at], ids[at + by]] = [ids[at + by], ids[at]];
      const rest = (assets ?? []).map((a) => a.id).filter((id) => !ids.includes(id));
      return keep("/order", { method: "PUT", body: JSON.stringify({ order: [...ids, ...rest] }) }, `Moved ${asset.label}.`);
    },
    onShare: (a) =>
      keep(`/${a.id}/shared-by-default`, { method: a.shared_by_default ? "DELETE" : "POST", body: a.shared_by_default ? undefined : "{}" },
        a.shared_by_default ? `${a.label} is no longer Shared by default.` : `${a.label} is now Shared by default for ${languageName(a.language)}.`),
    onRetire: (a) => keep(`/${a.id}/retire`, { method: "POST", body: "{}" }, `${a.label} retired. Its address still works.`),
    onRestore: (a) => keep(`/${a.id}/restore`, { method: "POST", body: "{}" }, `${a.label} restored.`),
    onDeleteFile: (a) => keep(`/${a.id}/delete-file`, { method: "POST", body: "{}" }, `The file of ${a.label} was deleted for good.`),
    onSave: (a, changes) => keep(`/${a.id}`, { method: "PATCH", body: JSON.stringify(changes) }, `${changes.label} saved.`),
  };

  async function remove(asset: Asset) {
    const response = await apiFetch(`${base}/${asset.id}`, { method: "DELETE" });
    if (response.ok) setNotice({ kind: "status", text: "Removed." });
    else setNotice({ kind: "alert", text: problem((await response.json().catch(() => ({}))).error) });
    reload();
  }

  return (
    <div className="flex flex-col gap-3">
      <p role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
        Assets are public: anyone who has an address can open the file. Never upload anything that holds a Guest&apos;s personal details, such as a guest list, an ID or a phone number.
      </p>
      {notice && <p role={notice.kind} className={notice.kind === "alert" ? "text-sm text-red-700" : "rounded-xl bg-stone-100 px-4 py-3 text-sm text-stone-800"}>{notice.text}</p>}
      {mayWrite && (
        <form onSubmit={upload} className={card} aria-label="Upload an asset">
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            File
            <input ref={picker} type="file" accept={ACCEPT} onChange={choose} className="text-base" />
          </label>
          <p className="text-sm text-stone-600">PDF, JPEG, PNG or WebP up to 15 MB; MP4 video up to 50 MB.</p>
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            Label
            <input className={input} value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} placeholder="Wedding card" />
          </label>
          <fieldset className="flex gap-4">
            <legend className="mb-1 text-sm font-medium text-stone-700">Kind</legend>
            {KINDS.map((k) => (
              <label key={k.key} className="flex items-center gap-2 text-base text-stone-800">
                <input type="radio" name="asset-kind" checked={kind === k.key} onChange={() => setKind(k.key)} />
                {k.label}
              </label>
            ))}
          </fieldset>
          <label className="flex flex-col gap-1 text-sm font-medium text-stone-700">
            Language
            <select className={input} value={language} onChange={(e) => setLanguage(e.target.value as Language | "")}>
              <option value="">Any language</option>
              {LANGUAGES.map((l) => <option key={l.key} value={l.key}>{l.label}</option>)}
            </select>
          </label>
          {progress !== null && (
            <div className="flex flex-col gap-1">
              <progress aria-label="Upload progress" value={progress} max={100} className="w-full" />
              <p className="text-sm text-stone-600">Uploading… {progress}%</p>
            </div>
          )}
          <button type="submit" disabled={progress !== null} className={primary}>Upload</button>
        </form>
      )}
      {assets && assets.length === 0 && <p className="text-sm text-stone-500">No assets yet.</p>}
      {current.map((a, i) => <AssetCard key={a.id} asset={a} actions={actions} first={i === 0} last={i === current.length - 1} />)}
      {retired.length > 0 && (
        <section aria-labelledby="retired-heading" data-testid="retired-assets" className="flex flex-col gap-3">
          <h3 id="retired-heading" className="text-base font-semibold text-stone-900">Retired ({retired.length})</h3>
          <p className="text-sm text-stone-600">Hidden from every picker, but their addresses still work. Restore one to offer it again.</p>
          {retired.map((a) => <AssetCard key={a.id} asset={a} actions={actions} first last />)}
        </section>
      )}
    </div>
  );
}

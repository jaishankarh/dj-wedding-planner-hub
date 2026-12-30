import { navigate } from "./router";

// Shared pieces of the Households screens (Spec 2.1): styles, an in-app link and a labelled select.

export const input = "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";
export const label = "flex flex-col gap-1 text-sm text-stone-600";
export const primary = "rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60";
export const secondary = "rounded-xl border border-stone-300 bg-white px-4 py-3 text-base font-medium text-stone-800";
export const card = "flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm";

export function Link({ to, children, className, "aria-label": ariaLabel }: { to: string; children: React.ReactNode; className?: string; "aria-label"?: string }) {
  return (
    <a href={to} onClick={(e) => { e.preventDefault(); navigate(to); }} className={className} aria-label={ariaLabel}>
      {children}
    </a>
  );
}

export function Select({ text, value, onChange, options, blank }: { text: string; value: string; onChange: (v: string) => void; options: Record<string, string>; blank?: string }) {
  return (
    <label className={label}>
      {text}
      <select value={value} onChange={(e) => onChange(e.target.value)} className={input}>
        {blank !== undefined && <option value="">{blank}</option>}
        {Object.entries(options).map(([v, l]) => (
          <option key={v} value={v}>{l}</option>
        ))}
      </select>
    </label>
  );
}

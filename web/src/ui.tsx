import { navigate } from "./router";

// Small shared pieces for the Setup screens.

export const input = "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base text-stone-900";
export const card = "flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm";
export const primary = "rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60";
export const secondary = "rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800";

/** An in-app link that navigates without a page load. */
export function Go({ to, className, children, label }: { to: string; className?: string; children: React.ReactNode; label?: string }) {
  return (
    <a href={to} aria-label={label} className={className} onClick={(e) => { e.preventDefault(); navigate(to); }}>
      {children}
    </a>
  );
}

export function Page({ eyebrow, title, back, children }: { eyebrow: string; title: string; back?: { to: string; label: string }; children: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        {back && <Go to={back.to} className="text-sm font-medium text-rose-700 print:hidden">← {back.label}</Go>}
        <p className="mt-2 text-xs font-medium uppercase tracking-widest text-rose-700">{eyebrow}</p>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">{title}</h1>
      </header>
      {children}
    </main>
  );
}

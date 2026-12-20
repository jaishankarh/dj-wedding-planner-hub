// The one "Set by the Super Admin" marker every screen shows on an overridden value (Spec 1.2).
// Feature responses carry `override: { since } | null`; the reason is never sent to anyone else.

export type OverrideMark = { since: string } | null | undefined;

export function OverrideMarker({ mark }: { mark: OverrideMark }) {
  if (!mark) return null;
  const date = new Date(mark.since).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  return (
    <span data-testid="override-marker" className="inline-flex w-fit items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
      Set by the Super Admin · {date}
    </span>
  );
}

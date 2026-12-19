import { navigate } from "./router";

/** What a person sees when the API answers 403 on a screen they reached by a stale link. */
export function NoPermission() {
  return (
    <div className="flex flex-col gap-3">
      <p role="alert" className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800">
        You don't have permission to do this. If you think you should, ask the Super Admin.
      </p>
      <a href="/my-access" onClick={(e) => { e.preventDefault(); navigate("/my-access"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
        See what you can do
      </a>
    </div>
  );
}

import { useEffect, useState } from "react";
import { apiFetch, SIGN_IN_PATH } from "./api";
import { navigate } from "./router";

// The signed-in home: who you are, sign out, and the system status.

type Me = { id: string; name: string; email: string; role: string };

const ROLE_LABELS: Record<string, string> = {
  super_admin: "Super Admin",
  admin: "Admin",
  inviter: "Inviter",
  coordinator: "Coordinator",
};

export function Home() {
  const [me, setMe] = useState<Me | null>(null);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/auth/me");
      if (live && response.ok) setMe(await response.json());
    })().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  async function signOut() {
    setSigningOut(true);
    await apiFetch("/auth/sign-out", { method: "POST" }).catch(() => undefined);
    navigate(SIGN_IN_PATH, { replace: true });
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <p className="text-xs font-medium uppercase tracking-widest text-rose-700">Signed in</p>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Wedding Planner Hub</h1>
      </header>

      <section aria-label="You" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        <Row label="Name" testId="me-name">{me?.name ?? "…"}</Row>
        <Row label="Email" testId="me-email">{me?.email ?? "…"}</Row>
        <Row label="Role" testId="me-role">{me ? (ROLE_LABELS[me.role] ?? me.role) : "…"}</Row>
      </section>

      <nav className="flex flex-col gap-3">
        <a href="/status" onClick={(e) => { e.preventDefault(); navigate("/status"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
          System status
        </a>
        <button type="button" onClick={signOut} disabled={signingOut} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60">
          Sign out
        </button>
      </nav>
    </main>
  );
}

function Row({ label, testId, children }: { label: string; testId: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3">
      <dt className="text-sm text-stone-500">{label}</dt>
      <dd data-testid={testId} className="break-all text-right text-base font-medium text-stone-900">{children}</dd>
    </div>
  );
}

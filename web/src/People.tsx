import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { AccessPanel } from "./Access";
import { navigate } from "./router";

// People (Super Admin): who is on the staff, and add an Admin. Roles other than Admin arrive with
// later tickets; the API decides which Roles may be assigned.

type Person = { id: string; name: string; email: string; role: string; active: boolean };

const ROLE_LABELS: Record<string, string> = {
  super_admin: "Super Admin",
  admin: "Admin",
  inviter: "Inviter",
  coordinator: "Coordinator",
};

const MESSAGES: Record<string, string> = {
  email_taken: "Someone already has that email address.",
  invalid_request: "Check the name and the email address.",
  role_not_assignable: "That Role can't be given here.",
};

export function People() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [refused, setRefused] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");

  async function load(live: () => boolean = () => true) {
    const response = await apiFetch("/people");
    if (!live()) return;
    if (response.status === 403) return setRefused(true);
    if (response.ok) setPeople((await response.json()).people);
  }

  useEffect(() => {
    let live = true;
    (async () => load(() => live))().catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    setProblem("");
    try {
      const response = await apiFetch("/people", { method: "POST", body: JSON.stringify({ name, email, role: "admin" }) });
      if (response.ok) {
        const added = await response.json();
        setNotice(`${added.name} was added as an Admin. A welcome email is on its way.`);
        setName("");
        setEmail("");
        await load();
      } else {
        const { error } = await response.json().catch(() => ({ error: "" }));
        setProblem(MESSAGES[error] ?? "Couldn't add them. Try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <a href="/" onClick={(e) => { e.preventDefault(); navigate("/"); }} className="text-sm text-rose-700">← Home</a>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">People</h1>
      </header>

      {refused ? (
        <p role="alert" className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-base text-stone-800">
          You don't have permission to do this. Ask the Super Admin.
        </p>
      ) : (
        <>
          <form onSubmit={add} aria-label="Add an Admin" className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
            <h2 className="text-lg font-semibold text-stone-900">Add an Admin</h2>
            <label className="flex flex-col gap-1 text-sm text-stone-600">
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} className="rounded-lg border border-stone-300 px-3 py-2 text-base text-stone-900" />
            </label>
            <label className="flex flex-col gap-1 text-sm text-stone-600">
              Email
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={320} autoCapitalize="none" className="rounded-lg border border-stone-300 px-3 py-2 text-base text-stone-900" />
            </label>
            <button type="submit" disabled={busy} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60">
              Add Admin
            </button>
            {notice && <p role="status" className="text-sm text-stone-700">{notice}</p>}
            {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
          </form>

          <ul aria-label="Staff" className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
            {(people ?? []).map((p) => (
              <li key={p.id} data-testid="person" className="px-4 py-3">
                <p className="flex items-center justify-between gap-3 text-base font-medium text-stone-900">
                  {p.name}
                  <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">{ROLE_LABELS[p.role] ?? p.role}</span>
                </p>
                <p className="break-all text-sm text-stone-500">{p.email}</p>
                {!p.active && <p className="text-sm text-stone-500">Deactivated</p>}
              </li>
            ))}
          </ul>

          <AccessPanel />
        </>
      )}
    </main>
  );
}

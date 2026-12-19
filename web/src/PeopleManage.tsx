import { useState } from "react";
import { apiFetch } from "./api";

// Manage people (Super Admin, #83): add a person with a Role (and an Inviter's reporting Admin),
// change Role or reporting Admin, deactivate or reactivate. The API enforces every rule; this
// screen shows its reasons in plain words.

export type Person = { id: string; name: string; email: string; role: string; active: boolean; reports_to: string | null };

export const ROLE_LABELS: Record<string, string> = {
  super_admin: "Super Admin",
  admin: "Admin",
  inviter: "Inviter",
  coordinator: "Coordinator",
};
const ASSIGNABLE = ["admin", "inviter", "coordinator"];

const MESSAGES: Record<string, string> = {
  email_taken: "Someone already has that email address.",
  invalid_request: "Check the name and the email address.",
  role_not_assignable: "That Role can't be given here.",
  reporting_admin_required: "An Inviter needs an active Admin to report to.",
  reporting_admin_not_applicable: "Only Inviters report to an Admin.",
  reporting_admin_inactive: "Their Admin is deactivated. Reactivate the Admin or pick another first.",
  admin_has_inviters: "This Admin still has Inviters. Move them to another Admin first.",
  super_admin_fixed: "The Super Admin can't be changed or deactivated.",
};
export const messageFor = (error: string) => MESSAGES[error] ?? "That didn't work. Try again.";

const field = "rounded-lg border border-stone-300 px-3 py-2 text-base text-stone-900";

function AdminSelect({ admins, value, onChange, label }: { admins: Person[]; value: string; onChange: (v: string) => void; label: string }) {
  return (
    <label className="flex flex-col gap-1 text-sm text-stone-600">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className={field}>
        <option value="">Choose an Admin</option>
        {admins.map((a) => (
          <option key={a.id} value={a.id}>{a.name}</option>
        ))}
      </select>
    </label>
  );
}

export function AddPerson({ people, onAdded }: { people: Person[]; onAdded: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("admin");
  const [admin, setAdmin] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");
  const admins = people.filter((p) => p.role === "admin" && p.active);

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    setProblem("");
    try {
      const body: Record<string, string> = { name, email, role };
      if (role === "inviter") body.reports_to = admin;
      const response = await apiFetch("/people", { method: "POST", body: JSON.stringify(body) });
      if (response.ok) {
        const added = await response.json();
        setNotice(`${added.name} was added as ${role === "admin" ? "an" : "a"} ${ROLE_LABELS[role]}. A welcome email is on its way.`);
        setName("");
        setEmail("");
        await onAdded();
      } else {
        const { error } = await response.json().catch(() => ({ error: "" }));
        setProblem(messageFor(error));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={add} aria-label="Add a person" className="flex flex-col gap-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <h2 className="text-lg font-semibold text-stone-900">Add a person</h2>
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} className={field} />
      </label>
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        Email
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={320} autoCapitalize="none" className={field} />
      </label>
      <label className="flex flex-col gap-1 text-sm text-stone-600">
        Role
        <select value={role} onChange={(e) => setRole(e.target.value)} className={field}>
          {ASSIGNABLE.map((r) => (
            <option key={r} value={r}>{ROLE_LABELS[r]}</option>
          ))}
        </select>
      </label>
      {role === "inviter" && <AdminSelect admins={admins} value={admin} onChange={setAdmin} label="Reporting Admin" />}
      <button type="submit" disabled={busy} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60">
        Add person
      </button>
      {notice && <p role="status" className="text-sm text-stone-700">{notice}</p>}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </form>
  );
}

/** Edit Role / reporting Admin, deactivate or reactivate one person. Nothing for the Super Admin. */
export function PersonActions({ person, people, onChanged }: { person: Person; people: Person[]; onChanged: () => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [role, setRole] = useState(person.role);
  const [admin, setAdmin] = useState(person.reports_to ?? "");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const admins = people.filter((p) => p.role === "admin" && p.active);
  if (person.role === "super_admin") return null;

  async function call(path: string, init: RequestInit) {
    setBusy(true);
    setProblem("");
    try {
      const response = await apiFetch(path, init);
      if (response.ok) {
        setOpen(false);
        await onChanged();
      } else {
        const { error } = await response.json().catch(() => ({ error: "" }));
        setProblem(messageFor(error));
      }
    } finally {
      setBusy(false);
    }
  }

  const save = (event: React.FormEvent) => {
    event.preventDefault();
    const body: Record<string, string | null> = { role };
    if (role === "inviter") body.reports_to = admin;
    return call(`/people/${person.id}`, { method: "PATCH", body: JSON.stringify(body) });
  };
  const toggle = () => call(`/people/${person.id}/${person.active ? "deactivate" : "reactivate"}`, { method: "POST" });
  const button = "rounded-xl border border-stone-300 px-3 py-2 text-sm font-medium text-stone-800 disabled:opacity-60";

  return (
    <div className="mt-2 flex flex-col gap-2">
      <div className="flex gap-2">
        <button type="button" onClick={() => setOpen(!open)} className={button} aria-expanded={open}>
          Edit {person.name}
        </button>
        <button type="button" onClick={toggle} disabled={busy} className={button}>
          {person.active ? "Deactivate" : "Reactivate"} {person.name}
        </button>
      </div>
      {open && (
        <form onSubmit={save} aria-label={`Edit ${person.name}`} className="flex flex-col gap-3 rounded-lg bg-stone-50 p-3">
          <label className="flex flex-col gap-1 text-sm text-stone-600">
            Role
            <select value={role} onChange={(e) => setRole(e.target.value)} className={field}>
              {ASSIGNABLE.map((r) => (
                <option key={r} value={r}>{ROLE_LABELS[r]}</option>
              ))}
            </select>
          </label>
          {role === "inviter" && <AdminSelect admins={admins} value={admin} onChange={setAdmin} label="Reporting Admin" />}
          <p className="text-sm text-stone-500">Changing a Role signs them out everywhere. Their individual grants stay.</p>
          <button type="submit" disabled={busy} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60">
            Save
          </button>
        </form>
      )}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}
    </div>
  );
}

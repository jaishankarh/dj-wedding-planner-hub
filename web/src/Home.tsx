import { useEffect, useState } from "react";
import { apiFetch, SIGN_IN_PATH } from "./api";
import { ROLE_LABELS } from "./roles";
import { navigate } from "./router";
import { useMyAccess } from "./useMyAccess";

// The signed-in home: who you are, sign out, and the system status.

type Device = { id: string; device_label: string; signed_in_at: string; last_used_at: string; current: boolean };

function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

type Me = { id: string; name: string; email: string; role: string };


export function Home() {
  const [me, setMe] = useState<Me | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [devices, setDevices] = useState<Device[] | null>(null);
  const [notice, setNotice] = useState("");
  const access = useMyAccess();

  async function loadDevices() {
    const response = await apiFetch("/auth/sessions");
    if (response.ok) setDevices((await response.json()).sessions);
  }

  async function signOutOthers() {
    const response = await apiFetch("/auth/sign-out-others", { method: "POST" });
    if (!response.ok) return setNotice("Couldn't sign out the other devices. Try again.");
    const { ended } = await response.json();
    setNotice(ended === 1 ? "Signed out of 1 other device." : `Signed out of ${ended} other devices.`);
    await loadDevices();
  }

  useEffect(() => {
    let live = true;
    (async () => {
      const response = await apiFetch("/auth/me");
      if (live && response.ok) setMe(await response.json());
    })().catch(() => undefined);
    (async () => {
      const response = await apiFetch("/auth/sessions");
      if (live && response.ok) setDevices((await response.json()).sessions);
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

      <section aria-labelledby="devices-heading" className="flex flex-col gap-3">
        <h2 id="devices-heading" className="text-lg font-semibold text-stone-900">My devices</h2>
        <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          {(devices ?? []).map((d) => (
            <li key={d.id} data-testid="device" className="px-4 py-3">
              <p className="flex items-center justify-between gap-3 text-base font-medium text-stone-900">
                {d.device_label}
                {d.current && <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-700">This device</span>}
              </p>
              <p className="mt-1 text-sm text-stone-500">Signed in {when(d.signed_in_at)}</p>
              <p className="text-sm text-stone-500">Last used {when(d.last_used_at)}</p>
            </li>
          ))}
        </ul>
        {devices && devices.length <= 1 ? (
          <p className="text-sm text-stone-500">This is the only device you're signed in on.</p>
        ) : devices ? (
          <button type="button" onClick={signOutOthers} className="rounded-xl border border-rose-700 bg-white px-4 py-3 text-base font-medium text-rose-700">
            Sign out other devices
          </button>
        ) : null}
        {notice && <p role="status" className="text-sm text-stone-700">{notice}</p>}
      </section>

      <nav className="flex flex-col gap-3">
        {access?.permissions.includes("propose_households") && (
          <a href="/proposals" onClick={(e) => { e.preventDefault(); navigate("/proposals"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            My proposals
          </a>
        )}
        {access?.permissions.includes("fix_contacts") && (
          <a href="/circle" onClick={(e) => { e.preventDefault(); navigate("/circle"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            My Circle
          </a>
        )}
        {access?.permissions.some((p) => ["accept_households", "accept_for_anyone"].includes(p)) && (
          <a href="/acceptance-queue" onClick={(e) => { e.preventDefault(); navigate("/acceptance-queue"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Acceptance Queue
          </a>
        )}
        {access?.permissions.includes("accept_households") && (
          <a href="/quota-usage" onClick={(e) => { e.preventDefault(); navigate("/quota-usage"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Quota usage
          </a>
        )}
        {access?.permissions.some((p) => ["record_attendance", "enter_rsvps"].includes(p)) && (
          <a href="/rsvp" onClick={(e) => { e.preventDefault(); navigate("/rsvp"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            RSVP summary
          </a>
        )}
        {access?.permissions.includes("handle_replies") && (
          <a href="/triage" onClick={(e) => { e.preventDefault(); navigate("/triage"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Triage Inbox
          </a>
        )}
        {access?.permissions.includes("manage_households") && (
          <a href="/households" onClick={(e) => { e.preventDefault(); navigate("/households"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Households
          </a>
        )}
        {access?.permissions.some((p) => ["manage_setup", "manage_bookings"].includes(p)) && (
          <a href="/setup" onClick={(e) => { e.preventDefault(); navigate("/setup"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Setup
          </a>
        )}
        {access?.permissions.includes("manage_invitations") && (
          <a href="/sending-progress" onClick={(e) => { e.preventDefault(); navigate("/sending-progress"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Sending progress
          </a>
        )}
        {access?.permissions.includes("bulk_send") && (
          <a href="/bulk-send" onClick={(e) => { e.preventDefault(); navigate("/bulk-send"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Bulk send
          </a>
        )}
        {access?.permissions.includes("manage_invitations") && (
          <a href="/invitation-message" onClick={(e) => { e.preventDefault(); navigate("/invitation-message"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Invitation Message
          </a>
        )}
        {access?.permissions.includes("manage_hot_periods") && (
          <a href="/hot-periods" onClick={(e) => { e.preventDefault(); navigate("/hot-periods"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Hot Periods
          </a>
        )}
        {access?.permissions.some((p) => ["propose_schedule_change", "manage_setup", "confirm_schedule_change"].includes(p)) && (
          <a href="/schedule-changes" onClick={(e) => { e.preventDefault(); navigate("/schedule-changes"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Schedule Changes
          </a>
        )}
        <a href="/ceremonies" onClick={(e) => { e.preventDefault(); navigate("/ceremonies"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
          Ceremonies
        </a>
        {(me?.role === "super_admin" || access?.permissions.includes("manage_circles")) && (
          <a href="/people" onClick={(e) => { e.preventDefault(); navigate("/people"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            {me?.role === "super_admin" ? "People" : "Inviters' Circles"}
          </a>
        )}
        {(me?.role === "super_admin" || me?.role === "admin") && (
          <a href="/id-proofs" onClick={(e) => { e.preventDefault(); navigate("/id-proofs"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            ID Proofs access
          </a>
        )}
        {me?.role === "super_admin" && (
          <a href="/settings" onClick={(e) => { e.preventDefault(); navigate("/settings"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Settings
          </a>
        )}
        {me?.role === "super_admin" && (
          <a href="/overrides" onClick={(e) => { e.preventDefault(); navigate("/overrides"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Overrides
          </a>
        )}
        {me?.role === "super_admin" && (
          <a href="/rsvp-access" onClick={(e) => { e.preventDefault(); navigate("/rsvp-access"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Enter RSVPs requests
          </a>
        )}
        {access?.permissions.includes("handle_deletion_requests") && (
          <a href="/deletion-requests" onClick={(e) => { e.preventDefault(); navigate("/deletion-requests"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Deletion Requests
          </a>
        )}
        {access?.permissions.includes("view_health_notes") && (
          <a href="/health-notes" onClick={(e) => { e.preventDefault(); navigate("/health-notes"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Health Notes
          </a>
        )}
        {access?.permissions.includes("manage_permissions") && (
          <a href="/health-notes/views" onClick={(e) => { e.preventDefault(); navigate("/health-notes/views"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
            Health Note views
          </a>
        )}
        <a href="/translations" onClick={(e) => { e.preventDefault(); navigate("/translations"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
          Translations
        </a>
        <a href="/my-access" onClick={(e) => { e.preventDefault(); navigate("/my-access"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
          My access
        </a>
        <a href="/this-phone" onClick={(e) => { e.preventDefault(); navigate("/this-phone"); }} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center text-base font-medium text-stone-800">
          This phone
        </a>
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

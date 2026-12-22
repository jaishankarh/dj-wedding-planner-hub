// A Household's Invitation status (Spec 4.4, #214), worked out by the API from its Dispatches.

export type InvitationStatus = { status: "not_sent" | "queued" | "sent" | "delivered" | "bounced"; mode: "personal" | "bulk" | null };

export function statusText({ status, mode }: InvitationStatus): string {
  if (status === "not_sent") return "Not sent";
  if (status === "sent") return mode === "personal" ? "Sent (Personal, not confirmable)" : "Sent";
  return { queued: "Queued", delivered: "Delivered", bounced: "Bounced" }[status];
}

export function StatusBadge({ status }: { status: InvitationStatus }) {
  const colour = status.status === "not_sent" ? "bg-stone-100 text-stone-700" : status.status === "bounced" ? "bg-amber-100 text-amber-900" : "bg-emerald-100 text-emerald-900";
  return (
    <span data-testid="invitation-status" className={`self-start rounded-full px-2 py-0.5 text-xs font-medium ${colour}`}>
      {statusText(status)}
    </span>
  );
}

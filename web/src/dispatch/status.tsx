// A Household's Invitation status (Spec 4.4, #214), worked out by the API from its Dispatches.

export type InvitationStatus = { status: "not_sent" | "queued" | "sent" | "delivered" | "bounced"; mode: "personal" | "bulk" | null };

export function statusText({ status, mode }: InvitationStatus): string {
  if (status === "not_sent") return "Not sent";
  if (status === "sent") return mode === "personal" ? "Sent (Personal, not confirmable)" : "Sent";
  return { queued: "Queued", delivered: "Delivered", bounced: "Bounced or complained · send personally" }[status];
}

export function StatusBadge({ status }: { status: InvitationStatus }) {
  const colour = status.status === "not_sent" ? "bg-stone-100 text-stone-700" : status.status === "bounced" ? "bg-amber-100 text-amber-900" : "bg-emerald-100 text-emerald-900";
  return (
    <span data-testid="invitation-status" className={`self-start rounded-full px-2 py-0.5 text-xs font-medium ${colour}`}>
      {statusText(status)}
    </span>
  );
}

/** What SES reported about an email address (Spec 4.5, #192): a permanent bounce, or marked as spam. */
export type BounceState = "none" | "bouncing" | "complained";

export function BounceBadge({ children }: { children: string }) {
  return (
    <span data-testid="bounce-badge" className="self-start rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
      {children}
    </span>
  );
}

export const BOUNCE_WORDS: Record<Exclude<BounceState, "none">, string> = { bouncing: "Bouncing", complained: "Marked as spam" };

// A Household's Invitation status (Spec 4.4, #214), worked out by the API from its Dispatches.

export type InvitationStatus = { status: "not_sent" | "some_sent" | "queued" | "sent" | "delivered" | "bounced"; mode: "personal" | "bulk" | null };

/** Each Invitation status by name, in sending order: the filters and Sending progress (#218). */
export const INVITATION_STATUS_LABELS: Record<InvitationStatus["status"], string> = {
  not_sent: "Not sent", some_sent: "Some sent", queued: "Queued", sent: "Sent", delivered: "Delivered", bounced: "Bounced or complained",
};

export function statusText({ status, mode }: InvitationStatus): string {
  if (status === "not_sent") return "Not sent";
  if (status === "sent") return mode === "personal" ? "Sent (Personal, not confirmable)" : "Sent";
  return { some_sent: "Some sent", queued: "Queued", delivered: "Delivered", bounced: "Bounced or complained · send personally" }[status];
}

export function StatusBadge({ status }: { status: InvitationStatus }) {
  const colour = status.status === "not_sent" ? "bg-stone-100 text-stone-700" : status.status === "bounced" || status.status === "some_sent" ? "bg-amber-100 text-amber-900" : "bg-emerald-100 text-emerald-900";
  return (
    <span data-testid="invitation-status" className={`self-start rounded-full px-2 py-0.5 text-xs font-medium ${colour}`}>
      {statusText(status)}
    </span>
  );
}

/** What SES reported about an email address (Spec 4.5, #192): a permanent bounce, or marked as spam. */
export type BounceState = "none" | "bouncing" | "complained" | "unsubscribed";

export function BounceBadge({ children }: { children: string }) {
  return (
    <span data-testid="bounce-badge" className="self-start rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
      {children}
    </span>
  );
}

export const BOUNCE_WORDS: Record<Exclude<BounceState, "none">, string> = { bouncing: "Bouncing", complained: "Marked as spam", unsubscribed: "Unsubscribed" };
export const BOUNCE_ADVICE: Record<Exclude<BounceState, "none">, string> = {
  bouncing: "Email to this address came back. Correct the address, or send their Invitation personally.",
  complained: "They marked our email as spam, so Bulk email to it has stopped. Send their Invitation personally.",
  unsubscribed: "They unsubscribed, so Bulk email to it has stopped. Send their Invitation personally.",
};

/** Why a Bulk email was cancelled when the app, not a person, withdrew it. */
const CANCEL_REASONS: Record<string, (link: string) => string> = {
  link_replaced: (link) => `a newer ${link} had been made`,
  link_revoked: (link) => `the ${link} had been revoked`,
};

export function cancelledText(reason: string | null | undefined, personal = false): string {
  const why = reason ? CANCEL_REASONS[reason]?.(personal ? "Guest Link" : "Household Link") : undefined;
  return why ? `Cancelled: ${why}` : "Cancelled";
}

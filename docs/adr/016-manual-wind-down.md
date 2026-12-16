# ADR-016: Post-Wedding Wind-Down Is Manual, Driven by the Super Admin

- **Status:** Decided (2026-12-17)
- **Context:** After the last Ceremony the app still holds every Guest's Contacts, travel details and ID Proofs, plus 30 days of hourly backups. Settlement between the Sides can drag on for weeks. Printed Card QRs keep pointing at the domain for years. Automatic deadlines risk cutting off a Settlement still in dispute, or links still in use.
- **Decision:**
  - **Nothing winds down automatically.** The Super Admin moves the app through three **Wind-down Stages**, each with a confirmation:
    1. **Live:** everything works.
    2. **Archived:** Household Links, Guest Links and the Card QR show a thank-you page. No Invitations, Digests or warm pings are sent. People holding cost Permissions keep read-only access until the Super Admin marks the Settlement closed. Tickets and vouchers are deleted.
    3. **Closed:** the Super Admin downloads a final export (guest list with Sides, Households and attendance per Ceremony; the Settlement statement). Then the database, S3 buckets (backups included, once their Object Lock lapses) and SES identities are deleted.
  - **ID Proofs are purged by the Super Admin**, as an action that deletes every version in the private bucket, and Health Notes (ADR-023) with them. It replaces ADR-005's automatic lifecycle rule.
  - **Suggested dates are settings, not triggers.** The suggestions are: purge ID Proofs 15 days after the last Ceremony; archive 30 days after; close once the Settlement is closed, at most 90 days after. When a suggested date passes without action, the Planning Digest lists it as a task, e.g. "ID Proofs still stored, 3 days past the suggested purge date".
  - **Domain:** kept for one more year after Closed, serving only a static thank-you page, then left to lapse, so old Card QRs never lead to a stranger's site.
- **Considered Options:** fixed automatic deadlines (rejected: the families want the call, and Settlement disputes do not follow a calendar).
- **Consequences:** ID Proofs stay stored until someone acts. The Digest reminder is the only safeguard, so the Super Admin's Digest must stay on until the purge is done.

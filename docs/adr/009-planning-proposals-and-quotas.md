# ADR-009: Planning Stage — Proposals, Acceptance & Quotas

- **Status:** Decided (amended 2026-12-17: what Inviters see after Acceptance; Inviters holding Enter RSVPs see and enter needs, ADR-022)
- **Context:** Many family members want to invite their own people. The total must be negotiated between the families before anything is sent, and nobody should be able to invite unilaterally.
- **Decision:**
  - **Propose → Accept → Send.** Inviters (and Admins) create **Proposed Households**. Each Inviter reports to one Admin, whose queue receives their proposals. Only after an Admin's **Acceptance** does a Proposed Household become a Household that Invitations can be sent to.
  - **Invitation Quota counts Households, not people**, one Quota per proposer (Admins included), set by the Super Admin. Admins have no separate cap on top of their Inviters.
  - **Household Size Cap** (Super Admin setting, default 8) is a hard limit on Guests per Household, including people the Household adds through its link. This is what bounds headcount growth after Acceptance.
  - **Duplicate proposals** (same phone number) are merged into one Proposed Household showing every proposer; it counts once, against whoever it is accepted under.
  - **After Acceptance, an Inviter sees their Circle:** their own Household, every Household accepted under them, and any others an Admin or the Super Admin adds. For each one they can:
    - correct Contacts (logged);
    - see Invitation Dispatch status and run send runs;
    - see RSVP status, i.e. who attends which Ceremony.
    - with the **Enter RSVPs** Permission (ADR-022), enter the whole RSVP on a Household's behalf, and see its travel, stay and transfer needs and Assistance Requests.
    They never see bookings, costs, ID Proofs, or Households outside the Circle. Without Enter RSVPs they can record attendance only and see no travel, stay or transfer details. If they are a Digest Recipient, their Planning Digest covers only their Circle. A Household proposed by several people sits in the Circle of whoever it was accepted under; the other proposers see only that it was accepted.
- **Consequences:** Worst-case headcount is Σ Quotas × Size Cap, which the Super Admin can show venues and caterers. A Household Size Cap reduction does not remove existing Guests; it only blocks further additions.
- **Considered Options:** A per-Admin quota counted in people, rejected in favour of per-proposer Household counts plus a size cap, which matches how the families actually negotiate ("you get 20 invitations").

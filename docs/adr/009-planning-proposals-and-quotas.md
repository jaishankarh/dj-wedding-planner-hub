# ADR-009: Planning Stage — Proposals, Acceptance & Quotas

- **Status:** Decided
- **Context:** Many family members want to invite their own people. The total must be negotiated between the families before anything is sent, and nobody should be able to invite unilaterally.
- **Decision:**
  - **Propose → Accept → Send.** Inviters (and Admins) create **Proposed Households**. Each Inviter reports to one Admin, whose queue receives their proposals. Only after an Admin's **Acceptance** does a Proposed Household become a Household that Invitations can be sent to.
  - **Invitation Quota counts Households, not people**, one Quota per proposer (Admins included), set by the Super Admin. Admins have no separate cap on top of their Inviters.
  - **Household Size Cap** (Super Admin setting, default 8) is a hard limit on Guests per Household, including people the Household adds through its link. This is what bounds headcount growth after Acceptance.
  - **Duplicate proposals** (same phone number) are merged into one Proposed Household showing every proposer; it counts once, against whoever it is accepted under.
- **Consequences:** Worst-case headcount is Σ Quotas × Size Cap, which the Super Admin can show venues and caterers. A Household Size Cap reduction does not remove existing Guests; it only blocks further additions.
- **Considered Options:** A per-Admin quota counted in people, rejected in favour of per-proposer Household counts plus a size cap, which matches how the families actually negotiate ("you get 20 invitations").

# ADR-023: Per-Guest Diet, Food Needs and Access Needs; Consented Health Notes

- **Status:** Decided (2026-12-17)
- **Context:** Dietary and special-needs flags were kept per Household, so a caterer's Headcount could not split one family's plates, and Cab Pooling could not tell which Guest needs a step-free cab. The families also want caterers to plan sugar-free and low-salt food, and want Coordinators to know when a Guest is, for example, diabetic or has high blood pressure, in case a pickup runs late. A diagnosis is health data: it needs explicit consent (DPDP Act, core duties enforceable from May 2027), and a leak harms far more than a leaked phone number.
- **Decision:**
  1. **Per Guest, asked in the RSVP** (and pre-fillable by Bulk Import):
     - **Diet:** Veg, Non-veg or Jain.
     - **Food Needs** (any of): No sugar, Low salt, Satvik (no onion or garlic), Vegan.
     - **Access Needs** (any of): Wheelchair, Can't manage stairs, Needs help walking.
  2. **Where they go:**
     - Diet and Food Needs feed meal Headcount Items (ADR-018) as **counts only**; caterers never see names.
     - Access Needs steer rooms (Room Types marked ground floor or lift access) and cabs (Vehicle Types marked step-free or wheelchair-ready; Cab Pooling never puts a Wheelchair Guest in one that isn't), and appear on Coordinators' pickup lists.
  3. **Health Notes, separate and optional:** a Guest (or someone entering on their behalf, ADR-022) may tick Diabetic, High BP or Other with a short note, **only after an explicit consent line shown at that point**. They are:
     - visible only to holders of **View Health Notes**, a Permission the Super Admin grants (typically to the Coordinators handling that Guest and the hotel desk lead), with every view logged;
     - stored apart from other Guest data and never sent to Headcounts, the AI estimator, logs, exports or Vendors;
     - withdrawable at any time from the Guest or Household Link (deleted at once);
     - **purged together with ID Proofs** by the Super Admin after the wedding (ADR-016).
  4. **No free-text health notes elsewhere.** Admins may add a short staff-only note per Guest for practical arrangements; it is not a place for diagnoses.
- **Considered Options:**
  - *Food Needs only, no Health Notes:* least risk, but Coordinators would not know who needs care if a day goes wrong.
  - *Household-level flags (as before):* cannot split plates or cabs.
  - *Free-text medical notes:* collects more than needed and leaks into logs and exports.
- **Consequences:** The privacy notice (session 3, Q8) must cover Health Notes and their consent. The logging module (ADR-021) and the AI allow-list (ADR-018) must exclude Health Notes by construction.

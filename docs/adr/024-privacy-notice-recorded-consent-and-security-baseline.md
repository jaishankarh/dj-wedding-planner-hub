# ADR-024: Privacy Notice, Recorded Consent and a Security Baseline

- **Status:** Decided (2026-12-17; amended 2026-12-17, session 4: the notice mentions Bill Reading, ADR-025; forced deploys may bypass CI gates, ADR-020)
- **Context:** Guests are asked for Contacts, attendance, travel and stay needs, Diet and Access Needs, optional Health Notes and, for some, ID Proofs. Many are elderly or minors. The DPDP Act's notice and consent duties become enforceable in May 2027, close to the wedding. The families require that the data stays in India (ADR-012) and is never stolen, so security must be enforced by how the app is built, not left to care.
- **Decision:**
  1. **Who is responsible:** the Super Admin, Jaishankar Hebballi, on behalf of both families, with the family mailbox (ADR-017) as the contact. The builder's consultancy is never named. The families' names in the notice are a Super Admin setting.
  2. **Every consent is shown and must be accepted before the data it covers is entered**, in the Household's Preferred Language:
     - **Privacy Notice:** accepted on the first visit to a Household Link, Guest Link or Card QR page, before anything can be answered. It says what is collected, why, who sees it, that it is kept in India, that bills from hotels and cab agencies may be read by an AI service hosted in India to record costs (ADR-025), how long (deleted within 90 days of the last Ceremony, ADR-016) and how to see, correct or delete it; with a "Read more" page.
     - **ID Proof consent** at upload (used only for check-in at the named Hotel, seen only by named people, deleted after the wedding).
     - **Health Note consent** when one is added (ADR-023).
     - **Guardian consent** when an adult enters a minor's details (ADR-023).
     - **Assisted entry:** answers entered on behalf (ADR-022) stay unconfirmed until someone on the Household Link accepts the Privacy Notice; until then only attendance counts.
  3. **Consents are records:** who accepted (Guest or Household, on which link), when, which wording version, and any withdrawal. A changed wording asks again. Withdrawal of an optional consent deletes that data at once; a **Delete our details** request on the Household Link reaches the Super Admin.
  4. **Security baseline, enforced in code and CI:**
     - **One access check.** Every Guest-facing request is scoped by its Magic Link in a single place; staff requests are checked against Permissions and Circles in a single place. Automated tests try to read and write another Household's data through every endpoint, and must fail.
     - **Magic Links and codes:** link tokens of at least 128 random bits, stored only as hashes, revocable and re-issuable by an Admin; One-Time Codes expire in 10 minutes, allow 5 tries, and Card QR and code requests are rate-limited per Contact and per address.
     - **Encryption:** TLS everywhere (HSTS); S3 buckets private by default with public access blocked except the Ceremony Asset bucket; ID Proofs and Health Notes encrypted with their own KMS keys; Supabase encrypted at rest; backups encrypted and locked (ADR-013).
     - **Least privilege:** each Lambda has its own IAM role with only what it needs; the API reaches the database as an app role that cannot drop tables; backups use a read-only role.
     - **Nothing sensitive in URLs, logs or analytics** beyond the link token; logs scrubbed at the source (ADR-021); strict Content Security Policy and no third-party scripts on Guest pages except place search (ADR-015).
     - **CI gates:** dependency and container vulnerability scans, secret scanning, and the cross-Household access tests block a production deploy (ADR-020), except a **forced deploy**, the break-glass path the builder chose in session 4 (ADR-020, amended): the checks still run, the run is marked FORCED, Tech Deputies are notified and a `forced-deploy` issue stays open until they pass.
     - **Access log** of every staff view of Health Notes and ID Proofs, and every export, readable by the Super Admin.
     - **Before invitations go out:** an independent security review of Slices 0–5 by a reviewer who did not build them, against OWASP ASVS level 2, and every high finding fixed.
     - **Breach response** in the runbook: contain, rotate, tell the Super Admin, and notify affected Households and the Data Protection Board as the law requires.
- **Considered Options:**
  - *A notice without recorded acceptance:* nothing to show who agreed to what.
  - *Consent only at the end of the RSVP:* data would already be entered before it is agreed to.
- **Consequences:** Each Guest-facing slice carries its consent screens and access tests; a slice is not done until its cross-Household tests pass. The independent review is a BUILD-PLAN task with a deadline before the invitation date.

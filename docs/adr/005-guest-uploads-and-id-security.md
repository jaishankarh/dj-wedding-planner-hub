# ADR-005: Guest Uploads & ID Proof Security

- **Status:** Decided (amended 2026-12-16: bucket is Amazon S3 in Mumbai, per ADR-012/013; amended 2026-12-17: purge is a Super Admin action, ADR-016)
- **Context:** Guests will upload self-booked tickets and sensitive government ID proofs (Aadhaar/Passport) via their Magic Link for hotel bulk check-in.
- **Decision:** Store uploads in a **private** Amazon S3 bucket in Mumbai (`ap-south-1`) using short-lived (5-minute) presigned `PUT` URLs. Restrict viewing to `Admin` and `Coordinator` roles via 5-minute signed `GET` URLs. The Super Admin permanently purges all `id-proofs/` objects (every version) as a deliberate action, suggested 15 days after the final Ceremony; the Planning Digest reminds them until it is done (ADR-016).

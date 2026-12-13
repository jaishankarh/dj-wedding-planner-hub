# ADR-005: Guest Uploads & ID Proof Security

- **Status:** Decided
- **Context:** Guests will upload self-booked tickets and sensitive government ID proofs (Aadhaar/Passport) via their Magic Link for hotel bulk check-in.
- **Decision:** Store uploads in a **private** Cloudflare R2/S3 bucket using short-lived (5-minute) presigned `PUT` URLs. Restrict viewing to `Admin` and `Coordinator` roles via 5-minute signed `GET` URLs. Apply a bucket lifecycle rule to permanently purge all `id-proofs/` objects 15–30 days after the final ceremony.

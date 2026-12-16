# ADR-005: Guest Uploads & ID Proof Security

- **Status:** Decided (amended 2026-12-16: bucket is Amazon S3 in Mumbai, per ADR-012/013; amended 2026-12-17: purge is a Super Admin action, ADR-016; viewing is a scoped Permission)
- **Context:** Guests will upload self-booked tickets and sensitive government ID proofs (Aadhaar/Passport) via their Magic Link for hotel bulk check-in.
- **Decision:** Store uploads in a **private** Amazon S3 bucket in Mumbai (`ap-south-1`) using short-lived (5-minute) presigned `PUT` URLs. Viewing requires the **View ID Proofs** Permission, which no Role carries except Super Admin. An Admin grants it to individuals, scoped to chosen hotel Places (seeing only Guests with a Lodging Allocation there) or to all hotels.
  - **Viewing** happens in the app through 5-minute signed `GET` URLs, watermarked with the purpose and date (e.g. "For Hotel A check-in, <date>").
  - **Downloading** is a separate, deliberate action.
  - **ID pack:** a hotel's front desk gets a single PDF for that hotel and check-in date, generated on demand, instead of images forwarded one by one.
  - **Logging:** every grant, view, download and ID pack is recorded (who, whose, when), and the Super Admin can read the log. The Super Admin permanently purges all `id-proofs/` objects (every version) as a deliberate action, suggested 15 days after the final Ceremony; the Planning Digest reminds them until it is done (ADR-016).

# ADR-005: Guest Uploads & ID Proof Security

- **Status:** Decided (amended 2026-12-16: bucket is Amazon S3 in Mumbai, per ADR-012/013; amended 2026-12-17: purge is a Super Admin action, ADR-016; viewing is a scoped Permission; ID Proofs asked only when a booking needs them)
- **Context:** Guests will upload self-booked tickets and sensitive government ID proofs (Aadhaar/Passport) via their Magic Link for hotel bulk check-in.
- **When an ID Proof is asked for (amended 2026-12-17):** only when a booking actually needs it, never as part of the RSVP:
  - a Guest with an **Approved** stay (ADR-022) at a Hotel marked *ID required at check-in*;
  - a Host-arranged ticket an Admin marks *ID needed* (e.g. Tatkal, or an airline that asks).
  Ordinary train and flight bookings need only **Passenger Details** (name as on ID, gender, birth date or age, berth or seat preference); the Guest carries their own original ID on the journey. The upload asks for a **masked Aadhaar** (first 8 digits hidden) or another ID by default, and the Aadhaar number itself is never typed into or stored by the app. When the booking is cancelled or the Guest moves to a Hotel that needs no ID, the request is withdrawn and any upload deleted.
- **Decision:** Store uploads in a **private** Amazon S3 bucket in Mumbai (`ap-south-1`) using short-lived (5-minute) presigned `PUT` URLs. Viewing requires the **View ID Proofs** Permission, which no Role carries except Super Admin. An Admin grants it to individuals, scoped to chosen hotel Places (seeing only Guests with a Lodging Allocation there) or to all hotels.
  - **Viewing** happens in the app through 5-minute signed `GET` URLs, watermarked with the purpose and date (e.g. "For Hotel A check-in, <date>").
  - **Downloading** is a separate, deliberate action.
  - **ID pack:** a hotel's front desk gets a single PDF for that hotel and check-in date, generated on demand, instead of images forwarded one by one.
  - **Logging:** every grant, view, download and ID pack is recorded (who, whose, when), and the Super Admin can read the log. The Super Admin permanently purges all `id-proofs/` objects (every version) as a deliberate action, suggested 15 days after the final Ceremony; the Planning Digest reminds them until it is done (ADR-016).

**Amendment, 2026-12-20 (uploads by anyone answering for the Household, ADR-022).** Tickets and ID Proofs can be uploaded for any Guest of the Household from the Household Link, from any adult Guest's Guest Link, and by staff holding Enter RSVPs on the Guest's behalf. The ID Proof consent is shown to and accepted by whoever uploads. Who can *view* an ID Proof is unchanged: only View ID Proofs holders, scoped by hotel. The uploader cannot open it again; a wrong upload is replaced, not viewed.

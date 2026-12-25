# ADR-034: Wedding Photos: Guest Uploads and Face-Matched Sharing

- **Status:** Decided by the builder (2026-12-25), from the grilling on [#391](https://github.com/jaishankarh/dj-wedding-planner-hub/issues/391). Not built yet. Reverses "Guest photo and video sharing" on the Not Building list. Makes exceptions to [ADR-012](012-india-data-residency-and-swappable-providers.md) (data in India), [ADR-016](016-manual-wind-down.md) (deletion after the wedding), [ADR-018](018-headcount-proposals-rules-plus-india-ai.md) and [ADR-025](025-bill-reading-by-ai-inside-india-only.md) (what goes to a model), [ADR-024](024-privacy-notice-recorded-consent-and-security-baseline.md) (consent first, no cross-Household data) and [ADR-033](033-ceremony-assets-upload-through-the-api.md) (every browser upload through the API, 4 MB).
- **Context:** Guests take many photos and videos that the families would otherwise never see, and families want the pictures they are in. The builder also wants to learn how face matching works. A ceremony cannot be repeated, so collecting files must not depend on the matching being finished.
- **Decision:**
  1. **Collect first.** A public upload page, reached by a QR code printed around the venues, works on its own before the first Ceremony. It stays open until staff close it.
  2. **Who may upload.** Someone who confirms a One-Time Code sent to an email on the guest list is a **Listed Uploader**: their files are approved at once. Anyone else gives a name, and their files are **held** until an Admin approves them. Staff can disapprove any file afterwards. No one has to be on duty during a Ceremony.
  3. **Files.** Photos and videos, with no limit a normal phone file would reach (a high safety cap stops abuse). The original is kept unless the uploader chooses to compress before sending. Files go straight from the phone to private storage in Mumbai; approved files are then copied to the builder's Google Drive, which is their permanent home. Held files stay only in private storage.
  4. **Matching.** An open-source matcher (such as InsightFace) built as an experiment, with Amazon Rekognition in Mumbai as the fallback, behind one interface. It runs the same way on the builder's computer (test photos of consenting adults only) and on AWS (real photos and face data, always). Photos first, videos later.
  5. **Naming faces.** Every face in every approved photo is fingerprinted. Guests may add a selfie, with consent as ADR-024 requires. Staff may also name a face **without** a separate consent.
  6. **Sharing.** One Google Drive folder per Household, holding whatever any of its members is in, as shortcuts to the originals. Private sharing for Google accounts, an anyone-with-the-link share for the rest. The builder releases folders after checking a sample; later matches are added automatically. "Not me" removes a photo at once.
  7. **Asking not to be exposed.** That person's faceprint and name stay, visible to staff, and no other Household can download photos they are in.
  8. **No automatic deletion** of photos, selfies or face data. The builder decides when.
- **Considered Options:**
  - *A ready-made face-matching service:* cheaper and quicker. Not chosen for now; it stays open at any time, and the Drive originals stay complete so any service can use them.
  - *Only Rekognition:* least work, but teaches little about matching.
  - *Upload straight to Drive:* one copy, but a ceremony upload would then depend on the Drive connection.
  - *A running server instead of Lambda, to lift the 4 MB cap:* not needed, because files go straight to storage.
  - *Only guest-list uploaders:* would turn away friends and vendors whose email the families do not have.
  - *Admin approval for every upload:* no one is free to do it during a Ceremony.
- **Consequences:**
  - **Data leaves India:** photos in Google Drive are stored by Google wherever it chooses. Face matching and face data stay in Mumbai; if Rekognition is used, the AWS AI services opt-out policy must be on first.
  - **Face data is processed without each person's consent**, children included. The Privacy Notice and the public privacy page must say that photos are face-matched, shared with other Households who appear in them, copied to Google Drive, and kept beyond the usual 90 days.
  - **A Household sees other people** who are in the same photos. This is the one place a Guest-facing feature shows another Household's members, and only as pictures.
  - **"Not exposed" is best effort:** a face the matcher misses can still reach another folder, and a downloaded photo cannot be recalled.
  - **Browser uploads of Guest files go direct to the private bucket**, so the Content Security Policy gains that exact bucket host and the bucket gains CORS (the next step ADR-033 named). The 4 MB rule stands for every other upload.
  - **Still to check:** the licence of each open-source model; whether Google needs to review the app for the folder sharing (copying uploads into a folder the app itself made needs only the `drive.file` scope); whether downloading a folder of shortcuts includes the photos (if not, decide then whether to copy, which uses more storage); which videos get matched.

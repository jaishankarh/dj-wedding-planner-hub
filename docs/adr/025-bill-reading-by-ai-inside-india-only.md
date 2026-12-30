# ADR-025: Bills Are Read by AI Inside India Only, as Drafts a Person Confirms

- **Status:** Decided (2026-12-17, grilling session 4, Q5)
- **Context:** Typing every vendor bill into an Expense by hand (base, extras, GST, line items, which rooms or cabs it covers) is slow, and bills arrive as phone photos and forwarded PDFs from Coordinators who hold no cost Permissions. A model can read them well. But ADR-018 says personal data never goes to a model, and a hotel folio or cab bill lists Guests' names, sometimes their phone numbers, with room-by-room charges.
- **Decision:**
  1. **Submitted Bills.** Anyone with a staff login can submit a bill (photo or PDF, the Vendor, a note) without gaining cost access; they see only their own submissions.
  2. **Bill Reading** sends each Submitted Bill to Claude on Amazon Bedrock's **India geographic inference profile** (Mumbai/Hyderabad) only, behind a swappable Bill Reader interface (ADR-012). It extracts the Vendor, invoice number and date, GSTIN, base, extras, tax and total, line items, a suggested Expense Category, and suggested links to the Lodging Allocations and Travel Groups it covers.
  3. **Drafts, never final.** The result is a draft Expense. A holder of record Expenses sees it beside the image, with unsure fields highlighted, and corrects and confirms it. A repeated Vendor and invoice number is flagged as a likely duplicate.
  4. **India only, no fallback.** Bill images may contain personal data, so they never go to any model outside India. (Headcount suggestions, which see only de-identified aggregates, are India-only too since ADR-018's 2026-12-30 amendment.) If the India profile is unavailable, the bill is entered by hand. Extracted text is stored only on the Expense, in the private bucket and database, never in logs (ADR-021).
  5. **The Privacy Notice says so** (ADR-024): bills from hotels and cab agencies may be read by an AI service hosted in India to record costs.
- **Considered Options:**
  - *Manual entry only:* no exception to ADR-018, but slow for hundreds of folio lines.
  - *Amazon Textract AnalyzeExpense in Mumbai:* in India and purpose-built, but weaker on phone photos of Indian GST invoices and multi-page folios, and it cannot suggest which bookings a bill covers. It stays a possible implementation behind the same interface.
  - *Redacting names before reading:* would need its own reader first, for little gain when processing already stays in India.
- **Consequences:** ADR-018's "personal data never goes to a model" now reads "except bill images, to the India profile only (ADR-025)". The Bedrock model used for Headcounts must also accept images. Each bill costs a few rupees to read.

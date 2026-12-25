# ADR-018: Headcount Proposals — Explained Rules, Plus AI Inside India, No Personal Data

- **Status:** Decided (2026-12-17; amended 2026-12-17, session 4: bill images are the one exception to "no personal data to a model", India profile only, ADR-025; amended 2026-12-25, #310: the fallback of item 4 is a Claude **global** inference profile, used only once a person has named it in SSM and the Super Admin has switched it on; the role boundaries allow a model call outside India only through such a profile)
- **Context:** The app proposes a Headcount for every Headcount Item, which an Admin or the Super Admin revises and finalizes. A flat turnout rate for unanswered Guests is often wrong by dozens of plates, because local Households who answered for other Ceremonies nearly always come, and silent out-of-town ones often don't. The families accept AI help with these numbers, and accept numbers leaving India if no useful India-only model exists, but never Aadhaar or other personal information. Claude models are available through Amazon Bedrock's India profile, which processes requests only in Mumbai and Hyderabad.
- **Decision:**
  1. **A rules-based baseline is always computed and shown.** Each unanswered Guest gets a likelihood from:
     - their Household's answers for other Ceremonies;
     - whether they live in the Ceremony's city;
     - turnout so far among answered Households of the same Side and Inviter Circle;
     - an Admin default rate.
     The proposal states its reasoning, e.g. "+74 likely from 130 unanswered: 25 local Households attending other Ceremonies (90%), 15 silent out-of-town Households (35%)".
  2. **An AI suggestion sits next to it**, from a Claude model on **Amazon Bedrock using the India geographic inference profile** (Mumbai/Hyderabad only), with a short explanation. Neither the baseline nor the AI number is used until an Admin or the Super Admin finalizes the Headcount.
  3. **The model only ever sees de-identified aggregates.** That means counts, Diets and Food Needs, Sides, local or out-of-town flags, per-Ceremony answer patterns and deadline dates, keyed by opaque IDs created for the request. It never sees names, Contacts, addresses, Places of homes, ID Proofs, Health Notes (ADR-023), tickets, costs or free-text replies. The prompt is built from an allow-list of fields, so a new field stays out until someone adds it deliberately.
  4. **India first, then anywhere:** the estimator sits behind a provider-neutral interface (ADR-012). If the India profile is unavailable, it can fall back to a model outside India for these de-identified aggregates, as the families allow. If no model is configured, only the baseline is shown.
- **Considered Options:**
  - *A flat turnout rate:* simple, but wrong where it matters.
  - *AI only:* not explainable enough when a caterer's bill depends on it.
  - *Sending full guest records to a model:* rejected, since personal data never goes to a model.
- **Consequences:** A Bedrock model must be enabled in the wedding AWS account (Mumbai). Each proposal costs a few paise in model usage. The allow-list must be reviewed whenever Headcount inputs change.

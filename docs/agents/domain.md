# Domain Docs

How the engineering skills should consume this repo's domain documentation. This is a **single-context** repo.

## Before exploring, read these

- **`docs/GLOSSARY.md`**: the shared language (this repo's equivalent of `CONTEXT.md`). Every term in issues, code, tests and UI copy comes from here.
- **`docs/adr/`**: ADRs numbered `NNN-slug.md` (ADR-001 to ADR-025 so far). Read the ones touching your area; each spec and epic lists them. Many carry dated amendments in their Status line: the latest amendment wins.
- **`docs/REQUIREMENTS.md`** (capabilities, Not Building list, Proposed Stack) and **`docs/BUILD-PLAN.md`** (slices, Timeline, deferred questions).
- **`docs/RUNBOOK.md`** when touching anything operational (deploys, backups, logging, alarms, Hot Periods).

Settled decisions also live in the summary comments of the grilling issues (#1, #2, #3). Don't reopen them without a reason, and say so when you do.

## Use the glossary's vocabulary

When your output names a domain concept (an issue title, a table or class name, a test name, a UI string), use the glossary term exactly and never a word listed under its _Avoid_ (e.g. **Household**, not family or party; **Ceremony**, not function or event; **Lodging Allocation**, not room booking).

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap. Record a real gap with `/domain-modeling` (or `/grill-with-docs`): update `docs/GLOSSARY.md`, and add an ADR (next free number, `docs/adr/NNN-slug.md`) only for a choice that is hard to reverse, surprising and made between real alternatives.

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-022 (only the Super Admin overrides), but worth reopening because…_

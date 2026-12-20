# Seed data

**What it does:** `seed` and `reset-and-seed` produce an invented wedding (the Seed Wedding) that is the same every time: staff in every Role and a cast of invented Households and Guests. Dev and staging only; production refuses. Safe to run twice.

Spec 0.4 (issue #8), ticket #92. Decisions: [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds seed data only, family-mailbox emails), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (the known seed Guest must never appear in a log line).

## How it works

- **Seed steps** (`api/src/wedding_api/seed.py`): `SEED_STEPS` is an ordered list of functions `(connection, SeedContext)`. Each is idempotent, never commits, and sits beside its own tables. A later spec adds its step to the list; nothing else changes. `ops.seed` and `ops.reset_and_seed` call `prepare()` (validates configuration and writes nothing, so a refused `reset-and-seed` drops nothing), then run the steps inside the marker checks ([dev-environment.md](dev-environment.md#ops-entrypoint)).
- **Example grants** (`seed_grants.py`, the second seed step): four invented Permission grants to seeded staff so the People screen has something to show: `admin-2` Manage Setup, `inviter-2` Approve Travel & Stay, `coordinator-2` View Developer Docs (all live) and `inviter-3` Bulk Send (granted, then revoked). Fixed ids, fixed past dates, granted by the Super Admin found by Role; where there is none yet (staging before `ensure-super-admin`) the step writes nothing.
- **Example Invitation Quotas** (`seed_quotas.py`, after the grants, Spec 1.2 #137): invented own Quotas so the Settings screen has exceptions to show: `inviter-1` 40, `inviter-2` 5 and the deactivated Inviter 12 (kept, never counted in the worst case). Set by the Super Admin found by Role (nothing written when there is none yet); only fills a blank, so a change made in the app survives a re-seed. The Default Quotas (20 each) and every other planning setting come from the migrations, not the seed, so production has them too.
- **Ceremonies and a waiting Schedule Change** (`seed_ceremonies.py`, after the Quotas, Spec 3.1 #181/#184): Haldi, Mehendi & Sangeet, Muhurtham (Marriage), Reception, Beach Party (Reception & Party); three dated in Feb 2027 with invented venues (C is 13 Feb), two Date to be announced; one Proposed change (the Haldi's first date, by `admin-1`). Added by `admin-2`; ids `uuid5(SEED_NAMESPACE, "ceremony:<key>")`; inserts only, so a change made in the app survives a re-seed. The two Ceremony Kinds come from the migration, so production has them and no Ceremonies. The Muhurtham also gets an invented Photo Album and Live Stream External Link (`*.seed-wedding.invalid`, set by `admin-1`, Spec 3.2 #180), inserted only if absent.
- **Sample Ceremony Assets** (`seed_ceremonies.assets_step`, last step, Spec 3.2 #178): an invented card (PNG, "Sample card") on the Muhurtham and on the Reception and a one-second video (MP4) on the Muhurtham, uploaded by `admin-1`, from files embedded in `seed_sample_files.py`. They are written through the storage provider (`SeedContext.storage`, built by `prepare` from the same settings as the API), so the fake's disk in dev and staging's public bucket hold them after `seed` or `reset-and-seed`. Ids are `uuid5(SEED_NAMESPACE, "ceremony-asset:<key>")` and their keys are fixed by the id (real uploads get random keys), so a second run adds no row and puts back a file that went missing. Where no storage is configured (for example the ops function before its bucket settings exist) the step is skipped, never failed.
- **Staff roster** (`seed_data.staff_roster()`): the contract for Spec 1.1 (#10), which does not add a Role column (`users.role` exists) and extends this seed with its own steps and people. Each person has a stable `key` and `id = staff_id(key)` (UUIDv5, so later seeds attach grants and Households without lookups). Never rename or reorder keys; extend the list.

  | Key | Name | Role | Active |
  | :-- | :-- | :-- | :-- |
  | `super-admin` | Meera Seedwell | Super Admin | yes (dev only; staging's comes from configuration, #91) |
  | `admin-1`, `admin-2` | Arvind Seedwell, Lakshmi Testrao | Admin | yes |
  | `inviter-1`, `inviter-2`, `inviter-3` | Nikhil Fakename, Shruti Pretendia, Rohan Makebelieve | Inviter | yes |
  | `coordinator-1`, `coordinator-2` | Divya Samplekar, Karthik Mockwal | Coordinator | yes |
  | `inviter-deactivated` | Vikram Formerly | Inviter | **no** (sign-in refused) |

- **Emails** (`seed_email(key, mailbox)`): dev `<key>@seed.invalid` (a reserved never-real domain; the Super Admin and the known Guest keep their fixed addresses). Staging `<local>+<key>@<domain>` of `FAMILY_MAILBOX`, one unique tag per person, so nothing can reach a real relative.
- **Cast** (`seed_data.build_cast(size, mailbox)`): pure and deterministic (fixed random seed). Households with a family name, a Side (groom or bride), a city, and Guests with a Preferred Language (en, kn, ta, hi mix), phone and address, all invented. `standard` = 50 Households, `large` = 400. Households and Guests have no tables until Epic 2, which adds its seed step and writes this data.
- **Known identities**, for tests: `KNOWN_SEED_STAFF` (the dev Super Admin) and `KNOWN_SEED_GUEST` (Priya Testwani, first Guest of the first Household, with fixed email, phone and address). The log-scrubbing test (Spec 0.2) searches log lines for these; cross-Household tests start from the Guest's Household.
- **Staging refusals:** `prepare()` refuses unless `FAMILY_MAILBOX` is a plain address (no `+`) and is on `EMAIL_ALLOW_LIST` (case-insensitive). The refusal message never contains the address.
- **One allow-list.** The same `EMAIL_ALLOW_LIST` also configures staging's email guard ([staging-safety.md](staging-safety.md)); the check uses the same `mailbox_of` comparison, so a list entry written with capitals or a `+tag` still matches.
- **Settings:** `SEED_SIZE` (`standard` or `large`), `FAMILY_MAILBOX`, `EMAIL_ALLOW_LIST`. In staging all come from SSM under the ops function's prefix (human step: enter `family-mailbox` and `email-allow-list` there).

## Permissions and access checks

Ops-only (migrator credential); not reachable through the API. Seeded people sign in only through the normal flow ([staff-sign-in.md](staff-sign-in.md)).

## Tests

- `api/tests/test_seed.py`: roster per Role and the deactivated person; twice is a no-op; `reset-and-seed` reproduces identical names, ids and emails; dev emails on `.invalid`; every seeded person signs in through the real flow and the deactivated one is refused; the cast (size, determinism, mixes, unique ids and emails, known Guest); the large cast has at least 300 Households; staging `+tag` emails; staging refusing without the mailbox or off the allow-list (and `reset-and-seed` dropping nothing then).
- `api/tests/test_ops.py`: production and mismatched-marker refusals.

## Known issues

- The deploy workflows' staging reset needs `family-mailbox` and `email-allow-list` in SSM under the ops function's prefix, or it refuses.

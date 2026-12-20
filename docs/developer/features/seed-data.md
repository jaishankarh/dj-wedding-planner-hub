# Seed data

**What it does:** `seed` and `reset-and-seed` produce an invented wedding (the Seed Wedding) that is the same every time: staff in every Role and a cast of invented Households and Guests. Dev and staging only; production refuses. Safe to run twice.

Spec 0.4 (issue #8), ticket #92. Decisions: [ADR-020](../../adr/020-staging-for-testing-production-holds-all-real-data.md) (staging holds seed data only, family-mailbox emails), [ADR-021](../../adr/021-central-logging-in-cloudwatch-mumbai.md) (the known seed Guest must never appear in a log line).

## How it works

- **Seed steps** (`api/src/wedding_api/seed.py`): `SEED_STEPS` is an ordered list of functions `(connection, SeedContext)`. Each is idempotent, never commits, and sits beside its own tables. A later spec adds its step to the list; nothing else changes. `ops.seed` and `ops.reset_and_seed` call `prepare()` (validates configuration and writes nothing, so a refused `reset-and-seed` drops nothing), then run the steps inside the marker checks ([dev-environment.md](dev-environment.md#ops-entrypoint)).
- **Example grants** (`seed_grants.py`, the second seed step): four invented Permission grants to seeded staff so the People screen has something to show: `admin-2` Manage Setup, `inviter-2` Approve Travel & Stay, `coordinator-2` View Developer Docs (all live) and `inviter-3` Bulk Send (granted, then revoked). Fixed ids, fixed past dates, granted by the Super Admin found by Role; where there is none yet (staging before `ensure-super-admin`) the step writes nothing.
- **Staff roster** (`seed_data.staff_roster()`): the contract for Spec 1.1 (#10), which does not add a Role column (`users.role` exists) and extends this seed with its own steps and people. Each person has a stable `key` and `id = staff_id(key)` (UUIDv5, so later seeds attach grants and Households without lookups). Never rename or reorder keys; extend the list.

  | Key | Name | Role | Active |
  | :-- | :-- | :-- | :-- |
  | `super-admin` | Meera Seedwell | Super Admin | yes (dev only; staging's comes from configuration, #91) |
  | `admin-1`, `admin-2` | Arvind Seedwell, Lakshmi Testrao | Admin | yes |
  | `inviter-1`, `inviter-2`, `inviter-3` | Nikhil Fakename, Shruti Pretendia, Rohan Makebelieve | Inviter | yes |
  | `coordinator-1`, `coordinator-2` | Divya Samplekar, Karthik Mockwal | Coordinator | yes |
  | `inviter-deactivated` | Vikram Formerly | Inviter | **no** (sign-in refused) |

- **Emails** (`seed_email(key, mailbox)`): dev `<key>@seed.invalid` (a reserved never-real domain; the Super Admin and the known Guest keep their fixed addresses). Staging `<local>+<key>@<domain>` of `FAMILY_MAILBOX`, one unique tag per person, so nothing can reach a real relative.
- **Cast** (`seed_data.build_cast(size, mailbox)`): pure and deterministic (fixed random seed). Households with a family name, a Side (groom or bride), a city, and Guests with a Preferred Language (en, kn, ta, hi mix), phone and address, all invented. `standard` = 50 Households, `large` = 400. Never change the cast's random stream: details added later come from `DETAILS_RANDOM_SEED`.
- **The cast in the tables** (`seed_households.py`, the fourth seed step, Spec 2.1 #134): every Household and Guest of `build_cast(SEED_SIZE)` with the same ids, names and Sides, written to `households` and `guests` ([households.md](households.md)). `seed_data.household_details(cast)` adds, from its own random stream so no existing detail moves: the Household's name (`"<family> family, <city>"`), Preferred Language (its Guests') and Preferred Channel (a WhatsApp-heavy mix of all six; the Known Seed Guest's Household is fixed: "Testwani family, Bengaluru", English, Email). Each Household and Guest gets one Household history entry (`household_created` / `guest_added`, how `family_list`) by the Super Admin found by Role (blank in staging before `ensure-super-admin`). Fixed ids (UUIDv5) and a fixed past date, so a second `seed` adds nothing and `reset-and-seed` writes identical rows. Guest details come from #138 (below); Proposers with Spec 2.2's #126.
- **The cast's Contacts** (Spec 2.1 #136): `seed_data.household_contacts(cast)`, from the same `DETAILS_RANDOM_SEED` stream drawn after every Household's details (so no detail moves; later details draw after these). Every Household has its first Guest's phone (E.164; WhatsApp mostly, some Signal or Telegram, always the app its Preferred Channel needs), about 40 % an email and 30 % a postal address (always when the Channel needs one; PIN drawn), and about 8 % lack the Contact their Preferred Channel needs, so the **Can't be reached** warning and filter have examples. The second Household's phone is also linked to the third (the shared Contact). The Known Seed Guest owns their phone `+919000000001` and email; their address (`12 Invented Lane, Nowhere Nagar`, Bengaluru, 560000) is the Household's. Contact ids are UUIDv5 of the kind and value (postal: of the Household), each link and its `contact_added` history entry fixed too.
- **The cast's Guest details** (Spec 2.1 #138): `seed_data.guest_details(cast)` (by Guest id), from the same stream drawn after every Contact (so no Household detail or Contact moves; a fingerprint test in `test_seed.py` pins them; later details draw after these). Each Guest gets a Diet (about a quarter not answered, the rest Veg, Non-veg and some Jain), each Food Need with about 8 % chance, each Access Need about 5 %, and about 6 % a practical Staff Note (e.g. "Travels with a helper"). They go into the `guest_added` history entry, and every seeded Guest's provenance is the Super Admin, `family_list`, at the seed time.
- **Known identities**, for tests: `KNOWN_SEED_STAFF` (the dev Super Admin) and `KNOWN_SEED_GUEST` (Priya Testwani, first Guest of the first Household, with fixed email, phone and address). The log-scrubbing test (Spec 0.2) searches log lines for these; cross-Household tests start from the Guest's Household.
- **Staging refusals:** `prepare()` refuses unless `FAMILY_MAILBOX` is a plain address (no `+`) and is on `EMAIL_ALLOW_LIST` (case-insensitive). The refusal message never contains the address.
- **One allow-list.** The same `EMAIL_ALLOW_LIST` also configures staging's email guard ([staging-safety.md](staging-safety.md)); the check uses the same `mailbox_of` comparison, so a list entry written with capitals or a `+tag` still matches.
- **Settings:** `SEED_SIZE` (`standard` or `large`), `FAMILY_MAILBOX`, `EMAIL_ALLOW_LIST`. In staging all come from SSM under the ops function's prefix (human step: enter `family-mailbox` and `email-allow-list` there).

## Permissions and access checks

Ops-only (migrator credential); not reachable through the API. Seeded people sign in only through the normal flow ([staff-sign-in.md](staff-sign-in.md)).

## Tests

- `api/tests/test_seed.py`: the cast in the tables (ids, names, Sides; the Known Seed Guest unchanged; twice and `reset-and-seed` change nothing; the large cast; the details mix); its Contacts (every kind and app, one shared phone, the Known Seed Guest's, a few unreachable, idempotent); its Guest details (Diet mix incl. not answered, every Food and Access Need, some Staff Notes, idempotent, earlier details pinned by a fingerprint); roster per Role and the deactivated person; twice is a no-op; `reset-and-seed` reproduces identical names, ids and emails; dev emails on `.invalid`; every seeded person signs in through the real flow and the deactivated one is refused; the cast (size, determinism, mixes, unique ids and emails, known Guest); the large cast has at least 300 Households; staging `+tag` emails; staging refusing without the mailbox or off the allow-list (and `reset-and-seed` dropping nothing then).
- `api/tests/test_ops.py`: production and mismatched-marker refusals.

## Known issues

- The deploy workflows' staging reset needs `family-mailbox` and `email-allow-list` in SSM under the ops function's prefix, or it refuses.

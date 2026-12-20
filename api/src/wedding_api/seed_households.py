"""Seed step: the Seed Cast's Households and Guests in the tables (Spec 2.1, #134).

Writes `seed_data.build_cast(ctx.size)` with the ids, names and Sides it already had, plus the
details `seed_data.household_details` draws from its own random stream (name, Preferred Language
and Channel). Each Household gets one Household history entry ("created from the family's list").
Ids and timestamps are fixed, so a second run adds nothing (`ON CONFLICT DO NOTHING`) and
`reset-and-seed` reproduces identical rows. The creator is the Super Admin found by Role (none yet
in staging before `ensure-super-admin`: left blank). Writes the tables directly, like every seed
step, because it must be idempotent with fixed ids; the app's writes go through `households.py`.
Never commits. Each Household is accepted under the seeded staff person `seed_data.household_proposers`
names (Spec 2.2, #126; the Known Seed Guest's under `inviter-1`). Contacts (#136) come from `seed_data.household_contacts`: one `contacts` row per
phone or email value (ids from the value, so the shared phone is one row) and one link each,
with a "contact added" history entry. Postal addresses carry their country (one is abroad);
some Households have a Home location (`seed_data.home_locations`), in their "created" entry. Guest details (#138) come from `seed_data.guest_details`:
Diet, Food and Access Needs and a few Staff Notes, entered from the family's list. The last Household is filled
to the default Size Cap with `seed_data.full_household_guests` (#141), outside the random streams.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, build_cast, household_proposers, staff_id, full_household_guests, guest_ages, guest_details, home_locations, household_contacts, household_details

SEEDED_AT = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)  # fixed and in the past, so real changes sort after it


def households_step(conn: sa.Connection, ctx) -> None:
    cast = build_cast(ctx.size, ctx.mailbox)
    details = household_details(cast)
    extras = guest_details(cast)
    ages = guest_ages(cast)
    pins = home_locations(cast)
    proposers = household_proposers(cast)
    boss = conn.execute(sa.text("SELECT id FROM users WHERE role = 'super_admin' LIMIT 1")).scalar()
    households, guests, history = [], [], []
    for household in cast.households:
        d = details[household.key]
        households.append(
            {
                "id": household.id, "name": d.name, "side": household.side, "language": d.preferred_language,
                "channel": d.preferred_channel, "city": household.city, "by": boss, "at": SEEDED_AT,
                # The roster's Super Admin isn't seeded in staging: the real one (if any yet) stands in.
                "proposer": boss if proposers[household.key] == "super-admin" else staff_id(proposers[household.key]),
                "lat": pins[household.key][0] if household.key in pins else None,
                "lng": pins[household.key][1] if household.key in pins else None,
            }
        )
        changes = {
            "name": d.name, "default_side": household.side, "preferred_language": d.preferred_language,
            "preferred_channel": d.preferred_channel, "home_city": household.city,
        }
        if household.key in pins:
            changes["home_location"] = {"lat": pins[household.key][0], "lng": pins[household.key][1]}
        history.append(
            {
                "id": uuid.uuid5(SEED_NAMESPACE, f"history:{household.key}:created"), "household": household.id,
                "guest": None, "contact": None, "action": "household_created", "by": boss, "at": SEEDED_AT,
                "changes": json.dumps({k: {"old": None, "new": v} for k, v in changes.items()}),
            }
        )
        for guest in household.guests:
            x = extras[guest.id]
            values = {
                "name": guest.name, "side": guest.side, "diet": x.diet, "food_needs": list(x.food_needs),
                "access_needs": list(x.access_needs), "staff_note": x.staff_note,
            }
            age = ages[guest.id]
            guests.append(
                {"id": guest.id, "household": household.id, **values, "birth_date": age.birth_date, "stated_age": age.stated_age,
                 "by": boss, "at": SEEDED_AT}
            )
            if age.birth_date:
                values["birth_date"] = age.birth_date.isoformat()
            if age.stated_age is not None:
                values["stated_age"] = age.stated_age
            history.append(
                {
                    "id": uuid.uuid5(SEED_NAMESPACE, f"history:{guest.key}:added"), "household": household.id,
                    "guest": guest.id, "contact": None, "action": "guest_added", "by": boss, "at": SEEDED_AT,
                    "changes": json.dumps({k: {"old": None, "new": v} for k, v in values.items()}),
                }
            )
    for guest in full_household_guests(cast):  # #141: the last Household filled to the default Size Cap
        values = {"name": guest.name, "side": guest.side, "diet": None, "food_needs": [], "access_needs": [], "staff_note": None}
        guests.append({"id": guest.id, "household": uuid.uuid5(SEED_NAMESPACE, f"household:{guest.household_key}"), **values,
                       "birth_date": None, "stated_age": None, "by": boss, "at": SEEDED_AT})
        history.append(
            {
                "id": uuid.uuid5(SEED_NAMESPACE, f"history:{guest.key}:added"), "household": guests[-1]["household"],
                "guest": guest.id, "contact": None, "action": "guest_added", "by": boss, "at": SEEDED_AT,
                "changes": json.dumps({k: {"old": None, "new": v} for k, v in values.items()}),
            }
        )
    contacts, links = {}, []
    by_household = household_contacts(cast)
    for household in cast.households:
        for c in by_household[household.key]:
            contacts[c.id] = {
                "id": c.id, "kind": c.kind, "value": c.value, "apps": list(c.apps), "lines": c.address_lines,
                "city": c.city, "postal_code": c.postal_code, "country": c.country, "by": boss, "at": SEEDED_AT,
            }
            links.append(
                {
                    "id": uuid.uuid5(SEED_NAMESPACE, f"contact-link:{household.key}:{c.id}"), "household": household.id,
                    "contact": c.id, "owner": c.owner_guest_id, "by": boss, "at": SEEDED_AT,
                }
            )
            shown = {"value": c.value} if c.kind != "postal" else {"address_lines": c.address_lines, "city": c.city, "postal_code": c.postal_code, "country": c.country}
            changes = {"kind": c.kind, **shown, **({"apps": list(c.apps)} if c.kind == "phone" else {}),
                       "owner_guest_id": str(c.owner_guest_id) if c.owner_guest_id else None}
            history.append(
                {
                    "id": uuid.uuid5(SEED_NAMESPACE, f"history:{household.key}:contact:{c.id}"), "household": household.id,
                    "guest": None, "contact": c.id, "action": "contact_added", "by": boss, "at": SEEDED_AT,
                    "changes": json.dumps({k: {"old": None, "new": v} for k, v in changes.items()}),
                }
            )
    conn.execute(
        sa.text(
            "INSERT INTO households (id, name, default_side, preferred_language, preferred_channel, home_city,"
            " home_lat, home_lng, created_by, created_at, updated_at, planning_status, proposer_id, accepted_by, accepted_at)"
            " VALUES (:id, :name, :side, :language, :channel, :city, :lat, :lng, :by, :at, :at,"
            " 'accepted', :proposer, :proposer, :at) ON CONFLICT DO NOTHING"
        ),
        households,
    )
    conn.execute(
        sa.text(
            "INSERT INTO guests (id, household_id, name, side, diet, food_needs, access_needs, staff_note, birth_date, stated_age,"
            " origin, added_by, details_entered_by, details_entered_how, details_entered_at, created_at, updated_at)"
            " VALUES (:id, :household, :name, :side, :diet, :food_needs, :access_needs, :staff_note, :birth_date, :stated_age,"
            " 'staff', :by,"
            " :by, 'family_list', :at, :at, :at) ON CONFLICT DO NOTHING"
        ),
        guests,
    )
    conn.execute(
        sa.text(
            "INSERT INTO contacts (id, kind, value, apps, address_lines, city, postal_code, country, created_by, created_at)"
            " VALUES (:id, :kind, :value, :apps, :lines, :city, :postal_code, :country, :by, :at) ON CONFLICT DO NOTHING"
        ),
        list(contacts.values()),
    )
    conn.execute(
        sa.text(
            "INSERT INTO household_contacts (id, household_id, contact_id, owner_guest_id, created_by, created_at, updated_at)"
            " VALUES (:id, :household, :contact, :owner, :by, :at, :at) ON CONFLICT DO NOTHING"
        ),
        links,
    )
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, guest_id, contact_id, actor_id, how, action, changes, at)"
            " VALUES (:id, :household, :guest, :contact, :by, 'family_list', :action, CAST(:changes AS jsonb), :at)"
            " ON CONFLICT DO NOTHING"
        ),
        history,
    )

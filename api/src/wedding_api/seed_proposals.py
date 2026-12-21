"""Seed step: Proposed Households waiting in each Admin's Acceptance Queue, and one Rejected (Spec 2.2, #127).

Invented families, written as extra Households beside the accepted ones `seed_households.py` writes (so
nothing that counts the accepted Households moves). Each Admin's queue has proposals from their Inviters
and their own: `inviter-1` and `inviter-2` report to `admin-1`, `inviter-3` to `admin-2` (`seed.SEED_REPORTING`).
One proposal is Rejected, with the note its proposer reads. Ids and times are fixed and every insert is
`ON CONFLICT DO NOTHING`, so a second run adds nothing. Never commits. Written straight into the tables
like every seed step: the app's writes go through `planning.py`. Phones are invented (`+91 91000 ...`).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, staff_id

BASE = datetime(2026, 6, 10, 9, 0, tzinfo=UTC)  # after the accepted Households' SEEDED_AT, before any real change

# key, proposer, name, Side, language, channel, phone, email, guests, note, status ("proposed" | "rejected")
PROPOSALS = [
    ("p-iyer", "inviter-1", "Iyer family", "groom", "kn", "whatsapp", "+91 91000 00001", None,
     ("Ramesh Iyer", "Latha Iyer"), "My college friend's family, they live in Pune.", "proposed"),
    ("p-nair", "inviter-2", "Nair family", "bride", "ta", "email", "+91 91000 00002", "nair.family@seed.invalid",
     ("Gopal Nair", "Sita Nair", "Anand Nair"), "Neighbours of my parents for thirty years.", "proposed"),
    ("p-hegde", "inviter-3", "Hegde family", "groom", "kn", "whatsapp", "+91 91000 00003", None,
     ("Prakash Hegde", "Usha Hegde"), "Colleagues of my father.", "proposed"),
    ("p-menon", "admin-1", "Menon family", "bride", "en", "whatsapp", "+91 91000 00004", None,
     ("Vijay Menon", "Radha Menon"), "Our old family doctor.", "proposed"),
    ("p-sharma", "admin-2", "Sharma family", "groom", "hi", "whatsapp", "+91 91000 00005", None,
     ("Anil Sharma", "Kiran Sharma"), "My cousin's in-laws.", "proposed"),
    ("p-bhat", "inviter-1", "Bhat family", "groom", "kn", "whatsapp", "+91 91000 00006", None,
     ("Suresh Bhat", "Geeta Bhat", "Mohan Bhat", "Nandini Bhat"), "Far too many from one family, I know.", "rejected"),
    # Merged below: a second proposer under the other Admin adds an email and a Guest (spec story 61).
    ("p-rao", "inviter-1", "Rao family", "groom", "kn", "whatsapp", "+91 91000 00007", None,
     ("Narayan Rao", "Meera Rao"), "My school friend's family.", "proposed"),
]
MERGED_INTO = {"p-rao": ("inviter-3", "Their cousin's wedding is the same week; I know them too.", "rao.family@seed.invalid", ("Kavya Rao",))}
REJECTION_NOTE = "Let's keep this one for the second list."
REJECTED_BY = "admin-1"


def proposals_step(conn: sa.Connection, ctx) -> None:
    ns = lambda *parts: uuid.uuid5(SEED_NAMESPACE, ":".join(("proposal", *parts)))  # noqa: E731
    for n, (key, proposer_key, name, side, language, channel, phone, email, guests, note, status) in enumerate(PROPOSALS):
        proposer = staff_id(proposer_key)
        hid, at = ns(key), BASE + timedelta(days=n)
        conn.execute(
            sa.text(
                "INSERT INTO households (id, name, default_side, preferred_language, preferred_channel, created_by, created_at,"
                " updated_at, planning_status) VALUES (:id, :name, :side, :language, :channel, :by, :at, :at, :status)"
                " ON CONFLICT DO NOTHING"
            ),
            {"id": hid, "name": name, "side": side, "language": language, "channel": channel, "by": proposer, "at": at, "status": status},
        )
        for g, guest in enumerate(guests):
            conn.execute(
                sa.text(
                    "INSERT INTO guests (id, household_id, name, side, origin, added_by, details_entered_by, details_entered_how,"
                    " details_entered_at, created_at, updated_at, added_by_proposer) VALUES (:id, :h, :name, :side, 'staff',"
                    " :by, :by, 'app', :at, :at, :at, :by) ON CONFLICT DO NOTHING"
                ),
                {"id": ns(key, "guest", str(g)), "h": hid, "name": guest, "side": side, "by": proposer, "at": at},
            )
        for kind, value in (("phone", phone), ("email", email)):
            if value is None:
                continue
            value = "+91" + value[3:].replace(" ", "") if kind == "phone" else value
            cid = uuid.uuid5(SEED_NAMESPACE, f"contact:{kind}:{value}")
            conn.execute(
                sa.text(
                    "INSERT INTO contacts (id, kind, value, apps, created_by, created_at) VALUES (:id, :kind, :value, :apps, :by, :at)"
                    " ON CONFLICT DO NOTHING"
                ),
                {"id": cid, "kind": kind, "value": value, "apps": ["whatsapp"] if kind == "phone" else [], "by": proposer, "at": at},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO household_contacts (id, household_id, contact_id, created_by, created_at, updated_at, added_by_proposer)"
                    " VALUES (:id, :h, :c, :by, :at, :at, :by) ON CONFLICT DO NOTHING"
                ),
                {"id": ns(key, "link", kind), "h": hid, "c": cid, "by": proposer, "at": at},
            )
        conn.execute(
            sa.text(
                "INSERT INTO household_history (id, household_id, actor_id, how, action, changes, at) VALUES"
                " (:id, :h, :by, 'app', 'household_created', CAST(:changes AS jsonb), :at) ON CONFLICT DO NOTHING"
            ),
            {"id": ns(key, "created"), "h": hid, "by": proposer, "at": at, "changes": json.dumps({"name": {"old": None, "new": name}})},
        )
        conn.execute(
            sa.text(
                "INSERT INTO proposals (id, household_id, proposer_id, note, proposed_at, how) VALUES (:id, :h, :by, :note, :at, 'direct')"
                " ON CONFLICT DO NOTHING"
            ),
            {"id": ns(key, "proposal"), "h": hid, "by": proposer, "note": note, "at": at},
        )
        events = [("proposed", proposer, note, at)]
        if status == "rejected":
            events.append(("rejected", staff_id(REJECTED_BY), REJECTION_NOTE, at + timedelta(days=1)))
        for event, actor, text, when in events:
            conn.execute(
                sa.text(
                    "INSERT INTO planning_history (id, household_id, event, actor_id, proposers, note, at)"
                    " VALUES (:id, :h, :event, :actor, ARRAY[CAST(:by AS uuid)], :note, :at) ON CONFLICT DO NOTHING"
                ),
                {"id": ns(key, "history", event), "h": hid, "event": event, "actor": actor, "by": proposer, "note": text, "at": when},
            )
        also = MERGED_INTO.get(key)
        if also:
            _merge_second(conn, ns, key, hid, at + timedelta(hours=3), *also)


def _merge_second(conn, ns, key, hid, at, proposer_key, note, email, guests) -> None:
    """A second proposer on a seeded Proposed Household: they added one email Contact and some Guests, and shared the phone."""
    proposer = staff_id(proposer_key)
    side = conn.execute(sa.text("SELECT default_side FROM households WHERE id = :h"), {"h": hid}).scalar()
    cid = ns(key, "second", "email-contact")
    conn.execute(
        sa.text("INSERT INTO contacts (id, kind, value, apps, created_by, created_at) VALUES (:id, 'email', :v, '{}', :by, :at) ON CONFLICT DO NOTHING"),
        {"id": cid, "v": email, "by": proposer, "at": at},
    )
    conn.execute(
        sa.text(
            "INSERT INTO household_contacts (id, household_id, contact_id, created_by, created_at, updated_at, added_by_proposer)"
            " VALUES (:id, :h, :c, :by, :at, :at, :by) ON CONFLICT DO NOTHING"
        ),
        {"id": ns(key, "second", "link"), "h": hid, "c": cid, "by": proposer, "at": at},
    )
    phone = conn.execute(
        sa.text("SELECT contact_id FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id WHERE hc.household_id = :h AND c.kind = 'phone'"),
        {"h": hid},
    ).scalar()
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, contact_id, actor_id, how, action, changes, at)"
            " VALUES (:id, :h, :c, :by, 'app', 'contact_shared', '{}', :at) ON CONFLICT DO NOTHING"
        ),
        {"id": ns(key, "second", "shared"), "h": hid, "c": phone, "by": proposer, "at": at},
    )
    for g, guest in enumerate(guests):
        conn.execute(
            sa.text(
                "INSERT INTO guests (id, household_id, name, side, origin, added_by, details_entered_by, details_entered_how,"
                " details_entered_at, created_at, updated_at, added_by_proposer) VALUES (:id, :h, :name, :side, 'staff', :by, :by,"
                " 'app', :at, :at, :at, :by) ON CONFLICT DO NOTHING"
            ),
            {"id": ns(key, "second", "guest", str(g)), "h": hid, "name": guest, "side": side, "by": proposer, "at": at},
        )
    conn.execute(
        sa.text("INSERT INTO proposals (id, household_id, proposer_id, note, proposed_at, how) VALUES (:id, :h, :by, :note, :at, 'merged') ON CONFLICT DO NOTHING"),
        {"id": ns(key, "second", "proposal"), "h": hid, "by": proposer, "note": note, "at": at},
    )
    conn.execute(
        sa.text(
            "INSERT INTO planning_history (id, household_id, event, actor_id, proposers, note, at)"
            " VALUES (:id, :h, 'merged', :by, ARRAY[CAST(:by AS uuid)], NULL, :at) ON CONFLICT DO NOTHING"
        ),
        {"id": ns(key, "second", "history"), "h": hid, "by": proposer, "at": at},
    )

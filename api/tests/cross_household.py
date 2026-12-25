"""The cross-Household test catalogue (ADR-024: every endpoint proves another Household's data
can't be read or written through it; Spec 0.2, #155).

One `Entry` per Magic Link route, keyed by (METHOD, path template). An entry says how to aim the
request at a given Household's data (`aim`: path parameters and a JSON body built from a seed
Household and one of its Guests) and what the route answers when the caller's own link is aimed
at another Household's ids (`ids_refusal`; `None` for a route that takes no ids, which then must
simply answer about the caller's own link).

`test_cross_household.py` runs every entry with the caller's own link (it must work: the probe is
live), another Household's link, the caller's link plus another Household's ids, a revoked link
and no link, and checks that no data of the other Household comes back. It also fails when a
Magic Link route (listed in `route_policy.MAGIC_LINK` or taking `link_scope`) has no entry here.

Adding a Magic Link route (Spec 2.1 and later): add it to `route_policy.MAGIC_LINK`, give the
handler `Depends(link_scope)`, and add an entry below.

**Staff routes (Spec 2.2, #126).** `STAFF_CATALOGUE` has one `Entry` per route that asks a
Household-scoped Permission (`route_policy.household_routes`: `require_household`, or a list route on
such a Permission). `test_staff_cross_household.py` runs each as an Inviter holding the Permission
(aimed at a Household in their Circle: the probe is live; aimed at the Known Seed Guest's Household,
accepted under another Inviter: `ids_refusal`, and none of its data either way), a Coordinator (403)
and nobody signed in (401). A Household-scoped route with no entry fails the build. A later spec
adding one (sending, RSVPs, Circles) adds its entry here with `ids_refusal=OUTSIDE_REACH`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from wedding_api.health_notes import WORDING_VERSION
from wedding_api.magic_links import NOT_FOUND_BODY
from wedding_api.route_policy import MAGIC_LINK, household_routes, magic_link_routes
from wedding_api.route_policy import NOT_FOUND_BODY as HOUSEHOLD_NOT_FOUND_BODY
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_dispatches import dispatch_id
from wedding_api.seed_data import SeedContact, SeedGuest, SeedHousehold


@dataclass(frozen=True)
class Target:
    """The Household (and one of its Guests) a request is aimed at."""

    household: SeedHousehold
    guest: SeedGuest
    contact: SeedContact | None = None  # one of its phone Contacts (staff routes about a Contact)


@dataclass(frozen=True)
class Probe:
    path_params: dict = field(default_factory=dict)
    json: dict | None = None


@dataclass(frozen=True)
class Entry:
    method: str
    path: str
    aim: Callable[[Target], Probe] = lambda target: Probe()
    ok_status: int = 200  # the caller's own link, aimed at its own data
    ids_refusal: tuple[int, dict] | None = None  # the caller's link aimed at another Household's ids

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.path)


LINK_REFUSAL = (404, NOT_FOUND_BODY)  # missing, unknown and revoked links, for every route

CATALOGUE: dict[tuple[str, str], Entry] = {
    entry.key: entry
    for entry in [
        # Takes no ids: it can only ever answer about the caller's own link.
        Entry("GET", "/api/link"),
        Entry("GET", "/api/link/home"),
        Entry("GET", "/api/link/rsvp"),
        # Every seed Household is invited to the Reception. Another Household's Guest is exactly like an unknown link.
        Entry(
            "PUT", "/api/link/rsvp/attendance",
            lambda t: Probe(json={"answers": [{"guest_id": str(t.guest.id), "ceremony_id": str(ceremony_id("reception")), "answer": "attending"}]}),
            ids_refusal=(404, NOT_FOUND_BODY),
        ),
        # The probing Household hasn't said it is coming, so its own link gets 409 stay_not_open: past the
        # check, about its own Guest (the probe is live).
        Entry(
            "PUT", "/api/link/rsvp/guests/{guest_id}/stay",
            lambda t: Probe({"guest_id": t.guest.id}, {"need": "host_arranged"}),
            ok_status=409, ids_refusal=(404, NOT_FOUND_BODY),
        ),
        # The same for a journey (#201): its own link gets 409 travel_not_open.
        Entry(
            "PUT", "/api/link/rsvp/guests/{guest_id}/travel",
            lambda t: Probe(
                {"guest_id": t.guest.id},
                {"legs": [{"direction": "return", "from": "Puducherry", "to": "Bengaluru", "need": "host_arranged"}]},
            ),
            ok_status=409, ids_refusal=(404, NOT_FOUND_BODY),
        ),
        # And for a ride (#202): its own link gets 409 transfer_not_open.
        Entry(
            "PUT", "/api/link/rsvp/guests/{guest_id}/transfers",
            lambda t: Probe(
                {"guest_id": t.guest.id},
                {"transfers": [{"ceremony_id": str(ceremony_id("reception")), "kind": "arrival", "need": "not_needed"}]},
            ),
            ok_status=409, ids_refusal=(404, NOT_FOUND_BODY),
        ),
    ]
}


OUTSIDE_REACH = (404, HOUSEHOLD_NOT_FOUND_BODY)  # a Household outside the caller's reach, exactly like a missing one


def _h(t: Target) -> dict:
    return {"household_id": t.household.id}


def _hg(t: Target) -> dict:
    return {"household_id": t.household.id, "guest_id": t.guest.id}


def _hcer(t: Target, ceremony: str) -> dict:
    return {"household_id": t.household.id, "ceremony_id": str(ceremony_id(ceremony))}


def _hc(t: Target) -> dict:
    return {"household_id": t.household.id, "contact_id": t.contact.id}


STAFF_CATALOGUE: dict[tuple[str, str], Entry] = {
    entry.key: entry
    for entry in [
        # Takes no Household id: a list must hold only reachable Households; create makes the caller's own.
        Entry("GET", "/api/households", lambda t: Probe(), ok_status=200),
        Entry("POST", "/api/households", lambda t: Probe(json={"name": "Probe family", "default_side": "bride"}), ok_status=201),
        Entry("GET", "/api/households/{household_id}", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry("PATCH", "/api/households/{household_id}", lambda t: Probe(_h(t), {"home_city": "Pune"}), ids_refusal=OUTSIDE_REACH),
        Entry("POST", "/api/households/{household_id}/remove", lambda t: Probe(_h(t), {}), ids_refusal=OUTSIDE_REACH),
        Entry("GET", "/api/households/{household_id}/history", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry(
            "POST", "/api/households/{household_id}/contacts",
            lambda t: Probe(_h(t), {"kind": "email", "value": "probe@seed.invalid"}), ok_status=201, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "PATCH", "/api/households/{household_id}/contacts/{contact_id}",
            lambda t: Probe(_hc(t), {"apps": ["signal"]}), ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "POST", "/api/households/{household_id}/contacts/{contact_id}/remove",
            lambda t: Probe(_hc(t), {}), ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "POST", "/api/households/{household_id}/guests",
            lambda t: Probe(_h(t), {"name": "Probe Guest"}), ok_status=201, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "PATCH", "/api/households/{household_id}/guests/{guest_id}",
            lambda t: Probe(_hg(t), {"staff_note": "probe"}), ids_refusal=OUTSIDE_REACH,
        ),
        Entry("POST", "/api/households/{household_id}/guests/{guest_id}/remove", lambda t: Probe(_hg(t), {}), ids_refusal=OUTSIDE_REACH),
        # My Circle and Contact correction (Spec 2.2, #130): Fix Contacts; the list joins the same reach.
        Entry("GET", "/api/circle", lambda t: Probe(), ok_status=200),
        Entry("GET", "/api/circle/{household_id}", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry(
            "POST", "/api/circle/{household_id}/contacts",
            lambda t: Probe(_h(t), {"kind": "email", "value": "circle-probe@seed.invalid"}), ok_status=201, ids_refusal=OUTSIDE_REACH,
        ),
        Entry("PATCH", "/api/circle/{household_id}/contacts/{contact_id}", lambda t: Probe(_hc(t), {"apps": ["signal"]}), ids_refusal=OUTSIDE_REACH),
        Entry("POST", "/api/circle/{household_id}/contacts/{contact_id}/remove", lambda t: Probe(_hc(t), {}), ids_refusal=OUTSIDE_REACH),
        Entry("GET", "/api/households/{household_id}/contact-corrections", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        # Link management (Spec 4.3, #205). No seed Household has a live link, so revoke answers 409 about it.
        Entry("GET", "/api/households/{household_id}/links", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry("POST", "/api/households/{household_id}/links", lambda t: Probe(_h(t), {}), ok_status=201, ids_refusal=OUTSIDE_REACH),
        Entry("POST", "/api/households/{household_id}/links/reissue", lambda t: Probe(_h(t), {}), ids_refusal=OUTSIDE_REACH),
        Entry("POST", "/api/households/{household_id}/links/revoke", lambda t: Probe(_h(t), {}), ok_status=409, ids_refusal=OUTSIDE_REACH),
        # RSVP status and attendance on behalf (Spec 4.3, #199): Record Attendance or Enter RSVPs.
        Entry("GET", "/api/households/{household_id}/rsvp", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry(
            "PUT", "/api/households/{household_id}/rsvp/attendance",
            lambda t: Probe(_h(t), {"how": "phone", "answers": [{"guest_id": str(t.guest.id), "ceremony_id": str(ceremony_id("reception")), "answer": "attending"}]}),
            ids_refusal=OUTSIDE_REACH,
        ),
        Entry("GET", "/api/rsvp/summary"),
        # Health Notes (Spec 2.4) on Enter RSVPs, Household-scoped since #199: the Guest, not a Household, is in the path.
        Entry("GET", "/api/health-notes/consent-wording"),
        Entry(
            "PUT", "/api/guests/{guest_id}/health-note",
            lambda t: Probe({"guest_id": t.guest.id}, {
                "conditions": ["diabetic"], "note": "",
                "consent": {"given_by_guest_id": str(t.guest.id), "as": "self", "wording_version": WORDING_VERSION},
            }),
            ok_status=204, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "DELETE", "/api/guests/{guest_id}/health-note",
            lambda t: Probe({"guest_id": t.guest.id}), ok_status=204, ids_refusal=OUTSIDE_REACH,
        ),
        # Invitations (Spec 3.3): Manage Invitations. Every seed Household is invited to the Reception, none to the Haldi.
        Entry("GET", "/api/households/{household_id}/invitations", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry(
            "POST", "/api/households/{household_id}/invitations",
            lambda t: Probe(_h(t), {"ceremony_id": str(ceremony_id("haldi"))}), ok_status=201, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "POST", "/api/households/{household_id}/invitations/{ceremony_id}/end",
            lambda t: Probe(_hcer(t, "reception"), {}), ids_refusal=OUTSIDE_REACH,
        ),
        # The probing Inviter's Household has one Guest, so these answer 409 (all_excluded, not_excluded,
        # not_flagged): past the reach check, about that Household (the probe is live).
        Entry(
            "POST", "/api/households/{household_id}/invitations/{ceremony_id}/exclusions",
            lambda t: Probe(_hcer(t, "reception"), {"guest_id": str(t.guest.id)}), ok_status=409, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "POST", "/api/households/{household_id}/invitations/{ceremony_id}/exclusions/{guest_id}/end",
            lambda t: Probe({**_hcer(t, "reception"), "guest_id": t.guest.id}, {}), ok_status=409, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "POST", "/api/households/{household_id}/guests/{guest_id}/invitation-review",
            lambda t: Probe(_hg(t), {"ceremony_id": str(ceremony_id("reception"))}), ok_status=409, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "POST", "/api/households/{household_id}/guests/{guest_id}/individual-invitations",
            lambda t: Probe(_hg(t), {"ceremony_id": str(ceremony_id("haldi"))}), ok_status=201, ids_refusal=OUTSIDE_REACH,
        ),
        Entry(
            "POST", "/api/households/{household_id}/guests/{guest_id}/individual-invitations/{ceremony_id}/end",
            lambda t: Probe({**_hg(t), "ceremony_id": str(ceremony_id("haldi"))}, {}), ok_status=409, ids_refusal=OUTSIDE_REACH,
        ),
        # Personal sends and the Dispatch log (Spec 4.4, #214): Send to Circle. The seed sent this Inviter's
        # Household and the Known Seed Guest's, so "Not sent" has a Dispatch to aim at either way.
        Entry("GET", "/api/households/{household_id}/invitation/compose", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry("POST", "/api/households/{household_id}/invitation/compose", lambda t: Probe(_h(t), {}), ids_refusal=OUTSIDE_REACH),
        Entry(
            "POST", "/api/households/{household_id}/dispatches",
            lambda t: Probe(_h(t), {
                "client_id": str(uuid.uuid5(t.household.id, "probe")), "channel": "telegram", "language": "en",
                "message_version": "0123456789ab", "ceremony_ids": [str(ceremony_id("reception"))],
            }),
            ok_status=201, ids_refusal=OUTSIDE_REACH,
        ),
        Entry("GET", "/api/households/{household_id}/dispatches", lambda t: Probe(_h(t)), ids_refusal=OUTSIDE_REACH),
        Entry(
            "POST", "/api/dispatches/{dispatch_id}/not-sent",
            lambda t: Probe({"dispatch_id": str(dispatch_id(t.household.key))}), ids_refusal=OUTSIDE_REACH,
        ),
        # A Ceremony's Invited screen and bulk (#173): no Household in the path; counts, lists and sets join reach.
        Entry("GET", "/api/ceremonies/{ceremony_id}/invited", lambda t: Probe({"ceremony_id": str(ceremony_id("reception"))})),
        Entry(
            "POST", "/api/ceremonies/{ceremony_id}/invited/preview",
            lambda t: Probe({"ceremony_id": str(ceremony_id("haldi"))}, {"action": "invite", "household_ids": [str(t.household.id)]}),
        ),
        # A made-up token is unknown (404); a real one is tested in test_invitations_bulk.py.
        Entry(
            "POST", "/api/ceremonies/{ceremony_id}/invited/apply",
            lambda t: Probe({"ceremony_id": str(ceremony_id("haldi"))}, {"preview_token": "6f0c0b9e-0000-4000-8000-000000000000"}), ok_status=404,
        ),
        # Default Invitation (#174): "invite existing" answers a preview of reachable Households only.
        Entry(
            "PUT", "/api/ceremonies/{ceremony_id}/default-invitation",
            lambda t: Probe({"ceremony_id": str(ceremony_id("beach-party"))}, {"on": True, "invite_existing": True}),
        ),
        # Ceremony Assets and External Links (Spec 3.2): Ceremony-level, no Household in the path or the
        # answer. A made-up asset id is unknown (404); the real behaviour is tested in test_ceremony_assets.py.
        Entry("GET", "/api/ceremonies/{ceremony_id}/assets", lambda t: Probe({"ceremony_id": str(ceremony_id("reception"))})),
        Entry("POST", "/api/ceremonies/{ceremony_id}/assets", lambda t: Probe({"ceremony_id": str(ceremony_id("reception"))}), ok_status=422),
        Entry("PUT", "/api/ceremonies/{ceremony_id}/assets/order", lambda t: Probe({"ceremony_id": str(ceremony_id("reception"))}, {"order": []}), ok_status=422),
        Entry("DELETE", "/api/ceremonies/{ceremony_id}/assets/{asset_id}", lambda t: Probe({"ceremony_id": str(ceremony_id("reception")), "asset_id": "6f0c0b9e-0000-4000-8000-000000000000"}), ok_status=404),
        Entry("PATCH", "/api/ceremonies/{ceremony_id}/assets/{asset_id}", lambda t: Probe({"ceremony_id": str(ceremony_id("reception")), "asset_id": "6f0c0b9e-0000-4000-8000-000000000000"}, {}), ok_status=422),
        Entry("POST", "/api/ceremonies/{ceremony_id}/assets/{asset_id}/shared-by-default", lambda t: Probe({"ceremony_id": str(ceremony_id("reception")), "asset_id": "6f0c0b9e-0000-4000-8000-000000000000"}, {}), ok_status=404),
        Entry("DELETE", "/api/ceremonies/{ceremony_id}/assets/{asset_id}/shared-by-default", lambda t: Probe({"ceremony_id": str(ceremony_id("reception")), "asset_id": "6f0c0b9e-0000-4000-8000-000000000000"}), ok_status=404),
        Entry("POST", "/api/ceremonies/{ceremony_id}/assets/{asset_id}/retire", lambda t: Probe({"ceremony_id": str(ceremony_id("reception")), "asset_id": "6f0c0b9e-0000-4000-8000-000000000000"}, {}), ok_status=404),
        Entry("POST", "/api/ceremonies/{ceremony_id}/assets/{asset_id}/restore", lambda t: Probe({"ceremony_id": str(ceremony_id("reception")), "asset_id": "6f0c0b9e-0000-4000-8000-000000000000"}, {}), ok_status=404),
        Entry("GET", "/api/ceremonies/{ceremony_id}/external-links", lambda t: Probe({"ceremony_id": str(ceremony_id("reception"))})),
        Entry(
            "PUT", "/api/ceremonies/{ceremony_id}/external-links/{kind}",
            lambda t: Probe({**{"ceremony_id": str(ceremony_id("reception"))}, "kind": "photo_album"}, {"url": "https://example.org/probe"}),
        ),
        Entry("DELETE", "/api/ceremonies/{ceremony_id}/external-links/{kind}", lambda t: Probe({**{"ceremony_id": str(ceremony_id("reception"))}, "kind": "photo_album"})),
        # Bulk send (#191): no Household in any path; the lists, counts and runs join reach. A made-up token or
        # run id is unknown (404); real runs are tried as a Circle holder in test_bulk_runs.py.
        Entry("GET", "/api/bulk-runs/options"),
        Entry("POST", "/api/bulk-runs/preview", lambda t: Probe({}, {"send_again": True})),
        Entry("POST", "/api/bulk-runs", lambda t: Probe({}, {"preview_token": "6f0c0b9e-0000-4000-8000-000000000000"}), ok_status=404),
        Entry("GET", "/api/bulk-runs"),
        Entry("GET", "/api/bulk-runs/{run_id}", lambda t: Probe({"run_id": "6f0c0b9e-0000-4000-8000-000000000000"}), ok_status=404),
        Entry("POST", "/api/bulk-runs/{run_id}/cancel", lambda t: Probe({"run_id": "6f0c0b9e-0000-4000-8000-000000000000"}), ok_status=404),
        # The Email Queue's counts, which `bulk_send` may read and nudge: no Household data at all.
        Entry("GET", "/api/email-queue/summary"),
        Entry("POST", "/api/email-queue/run"),
    ]
}


def uncovered_staff_routes(app, catalogue: dict = STAFF_CATALOGUE) -> list[str]:
    """Routes asking a Household-scoped Permission with no staff catalogue entry, as "METHOD path"."""
    return sorted(f"{m} {p}" for m, p in household_routes(app) if (m, p) not in catalogue)


def uncovered_routes(app, catalogue: dict = CATALOGUE) -> list[str]:
    """Magic Link routes (listed or taking `link_scope`) with no catalogue entry, as "METHOD path"."""
    routes = set(MAGIC_LINK) | set(magic_link_routes(app))
    return sorted(f"{method} {path}" for method, path in routes if (method, path) not in catalogue)


def markers(target: Target) -> list[str]:
    """What would show that a response carries this Household's data: its ids and its people's details."""
    found = [str(target.household.id), target.household.family_name]
    for guest in target.household.guests:
        found += [str(guest.id), guest.name, guest.email, guest.phone]
    return found

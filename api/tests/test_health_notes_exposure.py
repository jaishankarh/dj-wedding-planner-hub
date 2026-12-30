"""The Health Notes exposure guard (Spec 2.4, #153; ADR-023): a Health Note's text never leaves through
any route but the Health Notes routes, and never reaches a log line.

It records a note with a unique marker on the Known Seed Guest, then calls every GET route in the live
route inventory as the Super Admin (who holds every Permission, so sees the most), with seed ids
filled into the path, and fails if the marker appears in any response outside the Health Notes routes
or in any log line written meanwhile. Routes added later (Headcounts, exports, AI, Vendor screens) are
walked automatically: keep it green by never reading Health Notes outside `health_notes.py`.
"""

import json
import re

from staff_harness import accept_notice, client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.health_notes import WORDING_VERSION
from wedding_api.route_policy import _flat_routes
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_headcounts import item_id
from wedding_api.seed_vendors import vendor_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, staff_id

MARKER = "zz-exposure-marker-9d2e"
CAST = build_cast()
KNOWN = CAST.households[0]
GUEST = next(g for g in KNOWN.guests if g.key == KNOWN_SEED_GUEST["key"])
HEALTH_NOTE_ROUTES = re.compile(r"^/api/(health-notes|guests/\{guest_id\}/health-note)")
SAMPLE = {  # a value for each path parameter, aimed at the Known Seed Guest's data where it can be
    "household_id": str(KNOWN.id),
    "guest_id": str(GUEST.id),
    "person_id": str(staff_id("admin-1")),
    "ceremony_id": str(ceremony_id("reception")),  # the Known Seed Guest is invited to it
    "item_id": str(item_id("reception-dinner")),
    "language": "kn",
    "vendor_id": str(vendor_id("tiffin-caterers")),
}


def get_routes(app) -> list[str]:
    return sorted(
        {r.path for r in _flat_routes(app.routes) if "GET" in getattr(r, "methods", set()) and r.path.startswith("/api/")}
    )


def fill(path: str) -> str:
    path = path.replace("/sheet", f"/sheet?ceremony={ceremony_id('reception')}") if path.endswith("/sheet") else path
    return re.sub(r"\{(\w+)(?::path)?\}", lambda m: SAMPLE.get(m.group(1), "00000000-0000-0000-0000-000000000000"), path)


def test_a_health_note_never_appears_outside_the_health_notes_routes_or_in_a_log_line(client):
    sign_in_as(client, "super-admin")
    entered = client.put(
        f"/api/guests/{GUEST.id}/health-note",
        json={"conditions": ["high_bp", "other"], "note": MARKER,
              "consent": {"given_by_guest_id": str(GUEST.id), "as": "self", "wording_version": WORDING_VERSION}},
    )
    assert entered.status_code == 204, entered.text
    routes = get_routes(client.app)
    lines, leaks, walked = [], [], []

    with logs.watch(lines.append):
        for path in routes:
            response = client.get(fill(path), follow_redirects=False)
            if HEALTH_NOTE_ROUTES.match(path):
                continue
            walked.append(path)
            if MARKER in response.text:
                leaks.append(path)
        shown = client.get(f"/api/guests/{GUEST.id}/health-note")  # the probe is live: the note is there

    assert MARKER in shown.text
    assert len(walked) > 40  # the inventory was really walked
    assert "/api/households/{household_id}" in walked
    assert "/api/headcount-items/{item_id}/proposal" in walked  # Headcounts never read Health Notes (Spec 6c.1)
    assert client.get(fill("/api/headcount-items/{item_id}/proposal")).status_code == 200
    assert client.get(fill("/api/vendors/{vendor_id}/sheet")).json()["items"]  # the Vendor sheet was walked with rows
    assert leaks == []
    logged = json.dumps(lines)
    assert MARKER not in logged and "high_bp" not in logged
    assert KNOWN_SEED_GUEST["name"] not in logged


def test_a_note_added_on_a_link_never_appears_in_any_links_answer_or_in_a_log_line(client):
    """The link routes too (Spec 4.1, #210): every GET route a Household Link can call, with its token."""
    token = client.app.state.links.reissue(household=KNOWN.id)
    accept_notice(client, token)
    lines, leaks, walked = [], [], []

    with logs.watch(lines.append):
        added = client.put(
            f"/api/link/guests/{GUEST.id}/health-note", headers={"X-Link-Token": token},
            json={"conditions": ["high_bp", "other"], "note": MARKER,
                  "consent": {"wording_version": WORDING_VERSION, "language": "en"}},
        )
        for path in get_routes(client.app):
            if not path.startswith("/api/link"):
                continue
            url = fill(path).replace("/consent-wording/00000000-0000-0000-0000-000000000000", "/consent-wording/health_note")
            url += f"?guest={GUEST.id}" if "consent-wording" in path else ""
            response = client.get(url, headers={"X-Link-Token": token})
            walked.append((path, response.status_code))
            if MARKER in response.text or "high_bp" in response.text:
                leaks.append(path)

    assert added.status_code == 204
    assert ("/api/link/consents", 200) in walked and ("/api/link/consent-wording/{kind}", 200) in walked
    assert ("/api/link/home", 200) in walked
    assert leaks == []
    logged = json.dumps(lines)
    assert MARKER not in logged and "high_bp" not in logged and KNOWN_SEED_GUEST["name"] not in logged


def test_the_guard_would_catch_a_route_that_leaks_the_note(client):
    """The checker itself: a response carrying the marker is a leak."""
    assert MARKER in json.dumps({"note": MARKER})
    assert not HEALTH_NOTE_ROUTES.match("/api/households/{household_id}")
    assert HEALTH_NOTE_ROUTES.match("/api/guests/{guest_id}/health-note")
    assert fill("/api/households/{household_id}/history") == f"/api/households/{KNOWN.id}/history"

"""Keeping Ceremony Assets right (Spec 3.2, #179): edit, reorder, Shared by default, retire, restore, delete file,
the schedule-change flag and the read interface, through the HTTP API against a real PostgreSQL with the fake storage.
admin-1 and the Super Admin hold Manage Invitations; only the Super Admin holds Delete Ceremony Asset Files."""

import dataclasses
import logging
from datetime import UTC, datetime, timedelta

import pytest

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from test_ceremony_assets import (  # noqa: F401
    FORBIDDEN, HALDI, MEHENDI, MP4, MUHURTHAM, PNG, RECEPTION, admin, boss, confirm, coordinator, inviter, listing,
    send_file, signed_in, start, stored, upload_ready,
)
from wedding_api import permissions
from wedding_api.ceremony_assets import ready_assets
from wedding_api.seed_data import staff_id

BASE = f"/api/ceremonies/{MEHENDI}/assets"


def card(person, label="Card", ceremony=MEHENDI, **change):
    return upload_ready(person, ceremony, label=label, **change)


def patch(person, asset_id, ceremony=MEHENDI, **body):
    return person.patch(f"/api/ceremonies/{ceremony}/assets/{asset_id}", json=body)


def act(person, asset_id, action, ceremony=MEHENDI, method="post"):
    return getattr(person, method)(f"/api/ceremonies/{ceremony}/assets/{asset_id}/{action}")


def by_id(person, asset_id, ceremony=MEHENDI):
    return next(a for a in listing(person, ceremony).json()["assets"] if a["id"] == asset_id)


# ---- Edit ----------------------------------------------------------------------------------------


def test_an_admin_edits_label_kind_and_language(admin):
    asset = card(admin)
    assert asset["language"] is None and asset["retired"] is False and asset["shared_by_default"] is False

    edited = patch(admin, asset["id"], label="Wedding card, Tamil", kind="image", language="ta")

    assert edited.status_code == 200
    body = edited.json()
    assert (body["label"], body["kind"], body["language"]) == ("Wedding card, Tamil", "image", "ta")
    assert by_id(admin, asset["id"])["language"] == "ta"
    cleared = patch(admin, asset["id"], language=None)
    assert cleared.json()["language"] is None


@pytest.mark.parametrize(
    "body",
    [{"language": "fr"}, {"language": "EN"}, {"kind": "poster"}, {"label": " "}, {"label": "x" * 81}, {}, {"size": 3}, {"kind": "video"}],
)
def test_a_bad_edit_is_refused_and_changes_nothing(admin, body):
    asset = card(admin)

    refused = patch(admin, asset["id"], **body)

    assert refused.status_code == 422
    assert by_id(admin, asset["id"])["label"] == "Card" and by_id(admin, asset["id"])["kind"] == "card"


def test_a_video_cannot_become_a_card_and_a_card_cannot_become_a_video(admin):
    clip = upload_ready(admin, data=MP4, content_type="video/mp4", kind="video", file_name="c.mp4")

    assert patch(admin, clip["id"], kind="card").status_code == 422
    assert patch(admin, clip["id"], kind="video", label="Clip").status_code == 200


# ---- Reorder -------------------------------------------------------------------------------------


def test_reordering_changes_the_list_order(admin):
    a, b, c = (card(admin, label=n)["id"] for n in "ABC")
    assert [x["id"] for x in listing(admin).json()["assets"]] == [a, b, c]

    done = admin.put(f"{BASE}/order", json={"order": [c, a, b]})

    assert done.status_code == 200
    assert [x["id"] for x in listing(admin).json()["assets"]] == [c, a, b]
    assert [x["id"] for x in done.json()["assets"]] == [c, a, b]


@pytest.mark.parametrize("bad", ["x", [], [1], ["not-a-uuid"], ["00000000-0000-4000-8000-000000000000"]])
def test_a_bad_order_is_refused(admin, bad):
    a = card(admin)["id"]

    assert admin.put(f"{BASE}/order", json={"order": bad}).status_code == 422
    assert admin.put(f"{BASE}/order", json={"order": [a, a]}).status_code == 422


def test_an_order_naming_another_ceremonys_asset_is_refused(admin):
    mine = card(admin)["id"]
    other = card(admin, ceremony=RECEPTION)["id"]

    assert admin.put(f"{BASE}/order", json={"order": [mine, other]}).status_code == 422
    assert by_id(admin, other, RECEPTION)["id"] == other


# ---- Shared by default ---------------------------------------------------------------------------


def test_setting_shared_by_default_clears_the_previous_one_for_that_language_only(admin):
    kn1 = card(admin, label="kn1", language="kn")["id"]
    kn2 = card(admin, label="kn2", language="kn")["id"]
    en = card(admin, label="en", language="en")["id"]
    anyl = card(admin, label="any")["id"]

    for asset_id in (kn1, en, anyl):
        assert act(admin, asset_id, "shared-by-default").status_code == 200
    assert act(admin, kn2, "shared-by-default").json()["shared_by_default"] is True

    flags = {a["label"]: a["shared_by_default"] for a in listing(admin).json()["assets"]}
    assert flags == {"kn1": False, "kn2": True, "en": True, "any": True}


def test_shared_by_default_can_be_cleared(admin):
    asset = card(admin, language="hi")["id"]
    act(admin, asset, "shared-by-default")

    cleared = act(admin, asset, "shared-by-default", method="delete")

    assert cleared.status_code == 200 and cleared.json()["shared_by_default"] is False


def test_changing_a_shared_assets_language_cannot_clash_and_moves_the_flag_with_it(admin):
    kn = card(admin, language="kn")["id"]
    en = card(admin, language="en")["id"]
    act(admin, kn, "shared-by-default")
    act(admin, en, "shared-by-default")

    moved = patch(admin, en, language="kn")

    assert moved.status_code == 200
    flags = {a["id"]: a["shared_by_default"] for a in listing(admin).json()["assets"]}
    assert flags == {kn: True, en: False}  # one per language: the mover gives up the flag


def test_only_a_ready_unretired_asset_can_be_shared_by_default(admin):
    pending = start(admin).json()["asset"]["id"]
    retired = card(admin)["id"]
    act(admin, retired, "retire")

    assert act(admin, pending, "shared-by-default").status_code == 409
    assert act(admin, retired, "shared-by-default").status_code == 409


def test_the_database_itself_allows_one_shared_by_default_per_ceremony_and_language(admin, dev_db):
    from conftest import query
    import sqlalchemy as sa
    from sqlalchemy import create_engine

    first = card(admin, language="kn")["id"]
    second = card(admin, language="kn")["id"]
    third = card(admin)["id"]
    fourth = card(admin)["id"]
    engine = create_engine(dev_db)
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE ceremony_assets SET shared_by_default = true WHERE id IN (:a, :b)"), {"a": first, "b": third})
    for pair in ((first, second), (third, fourth)):
        with pytest.raises(sa.exc.IntegrityError):
            with engine.begin() as conn:
                conn.execute(sa.text("UPDATE ceremony_assets SET shared_by_default = true WHERE id = :a"), {"a": pair[1]})
    engine.dispose()
    assert query(dev_db, "SELECT count(*) FROM ceremony_assets WHERE shared_by_default") == [(2,)]


# ---- Retire and restore --------------------------------------------------------------------------


def test_a_retired_asset_still_serves_stays_listed_and_is_gone_from_the_read_interface(admin, dev_db):
    asset = card(admin, language="kn")
    act(admin, asset["id"], "shared-by-default")

    retired = act(admin, asset["id"], "retire")

    assert retired.status_code == 200
    body = retired.json()
    assert body["retired"] is True and body["shared_by_default"] is False and body["address"] == asset["address"]
    assert admin.get(asset["address"]).content == PNG
    assert by_id(admin, asset["id"])["retired"] is True
    assert _read(dev_db, admin, MEHENDI) == []


def test_restoring_brings_it_back_into_the_read_interface(admin, dev_db):
    asset = card(admin)
    act(admin, asset["id"], "retire")

    restored = act(admin, asset["id"], "restore")

    assert restored.status_code == 200 and restored.json()["retired"] is False
    assert [a["id"] for a in _read(dev_db, admin, MEHENDI)] == [asset["id"]]


def test_retire_and_restore_are_idempotent_and_an_unfinished_upload_cannot_be_retired(admin):
    asset = card(admin)["id"]
    pending = start(admin).json()["asset"]["id"]

    assert act(admin, asset, "restore").status_code == 200
    assert act(admin, asset, "retire").status_code == 200 and act(admin, asset, "retire").status_code == 200
    assert act(admin, pending, "retire").status_code == 409


def test_a_retired_asset_cannot_be_removed_as_an_unfinished_upload(admin):
    asset = card(admin)["id"]
    act(admin, asset, "retire")

    assert admin.delete(f"{BASE}/{asset}").status_code == 409


# ---- Delete file ---------------------------------------------------------------------------------


def test_the_super_admin_deletes_a_file_for_good_and_it_is_no_longer_served_or_restorable(boss, admin, dev_db):
    asset = card(admin, language="en")
    act(admin, asset["id"], "shared-by-default")

    deleted = act(boss, asset["id"], "delete-file")

    assert deleted.status_code == 200
    body = deleted.json()
    assert (body["deleted"], body["address"], body["retired"], body["shared_by_default"]) == (True, None, True, False)
    assert admin.get(asset["address"]).status_code == 404
    assert stored(admin) == []
    assert act(admin, asset["id"], "restore").status_code == 409
    assert act(boss, asset["id"], "restore").json() == {"error": "asset_deleted"}
    assert act(boss, asset["id"], "shared-by-default").status_code == 409
    assert patch(boss, asset["id"], label="Again").status_code == 409
    assert _read(dev_db, admin, MEHENDI) == []
    assert by_id(admin, asset["id"])["deleted"] is True


def test_an_asset_can_be_deleted_while_retired_and_deleting_twice_is_harmless(boss, admin):
    asset = card(admin)
    act(admin, asset["id"], "retire")

    assert act(boss, asset["id"], "delete-file").status_code == 200
    assert act(boss, asset["id"], "delete-file").status_code == 200


def test_an_unfinished_upload_has_no_file_to_delete_this_way(boss, admin):
    pending = start(admin).json()["asset"]["id"]

    assert act(boss, pending, "delete-file").status_code == 409


def test_the_new_permission_is_registered_with_no_granter_and_cannot_be_granted(boss):
    perm = permissions.REGISTRY["delete_ceremony_asset_files"]
    assert (perm.group, perm.grantable_by, perm.default_roles) == ("Setup", (), frozenset())
    assert perm.description.startswith("Delete Ceremony Asset Files")
    admin_id = staff_id("admin-1")
    made = boss.post(f"/api/access/people/{admin_id}/grants", json={"permission": "delete_ceremony_asset_files"})
    assert made.status_code == 400 and made.json() == {"error": "not_grantable"}


# ---- The schedule-change flag --------------------------------------------------------------------


def _confirmed_change(boss, admin, ceremony):
    proposed = admin.post(f"/api/ceremonies/{ceremony}/schedule-changes", json={"date": "2027-03-01", "reason": "Moved"})
    assert proposed.status_code == 201, proposed.text
    change_id = proposed.json()["id"]
    reach = boss.get(f"/api/schedule-changes/{change_id}/preview").json()["reach"]
    assert boss.post(f"/api/schedule-changes/{change_id}/confirm", json={"reach_seen": reach}).status_code == 200


def test_assets_uploaded_before_the_latest_confirmed_change_carry_the_advisory_flag_and_block_nothing(boss, admin, clock):
    clock.now = datetime.now(UTC) - timedelta(days=1)
    early = card(admin, label="Early")["id"]
    clock.now = datetime.now(UTC) + timedelta(days=1)
    pending_change = admin.post(f"/api/ceremonies/{MEHENDI}/schedule-changes", json={"date": "2027-03-01", "reason": "Moved"})
    assert pending_change.status_code == 201
    assert by_id(admin, early)["before_schedule_change"] is False  # proposed, not confirmed

    reach = boss.get(f"/api/schedule-changes/{pending_change.json()['id']}/preview").json()["reach"]
    boss.post(f"/api/schedule-changes/{pending_change.json()['id']}/confirm", json={"reach_seen": reach})
    clock.now = datetime.now(UTC) + timedelta(days=2)

    assert by_id(admin, early)["before_schedule_change"] is True
    late = card(admin, label="Late")["id"]  # uploaded in real time, before the clock's "confirmed" time: still advice only
    assert act(admin, early, "shared-by-default").status_code == 200 and act(admin, early, "retire").status_code == 200
    assert by_id(admin, late)["status"] == "ready"
    assert listing(admin, RECEPTION).json()["assets"][0]["before_schedule_change"] is False  # another Ceremony: untouched


def test_an_asset_uploaded_after_the_confirmed_change_is_not_flagged(boss, admin, clock):
    clock.now = datetime.now(UTC) - timedelta(days=1)
    _confirmed_change(boss, admin, MEHENDI)

    fresh = card(admin)["id"]

    assert by_id(admin, fresh)["before_schedule_change"] is False


# ---- The read interface --------------------------------------------------------------------------


def _read(dev_db, person, *ceremonies, language=None):
    """Call the read interface the way Spec 4.4 will: a connection, the storage and the ceremonies."""
    from sqlalchemy import create_engine

    engine = create_engine(dev_db)
    try:
        with engine.connect() as conn:
            result = ready_assets(conn, person.app.state.providers.storage, [__import__("uuid").UUID(c) for c in ceremonies], language)
    finally:
        engine.dispose()
    return result[__import__("uuid").UUID(ceremonies[0])] if len(ceremonies) == 1 else result


def test_the_read_interface_orders_shared_for_the_language_first_then_any_language_then_the_rest(admin, dev_db):
    rest_en = card(admin, label="rest-en", language="en")["id"]
    anyl = card(admin, label="any")["id"]
    kn_plain = card(admin, label="kn-plain", language="kn")["id"]
    kn_shared = card(admin, label="kn-shared", language="kn")["id"]
    ta = card(admin, label="ta", language="ta")["id"]
    act(admin, kn_shared, "shared-by-default")

    kannada = _read(dev_db, admin, MEHENDI, language="kn")
    unspecified = _read(dev_db, admin, MEHENDI)

    assert [a["id"] for a in kannada] == [kn_shared, anyl, rest_en, kn_plain, ta]
    assert [a["id"] for a in unspecified] == [anyl, rest_en, kn_plain, kn_shared, ta]
    first = kannada[0]
    assert set(first) == {"id", "ceremony_id", "kind", "language", "content_type", "size", "address"}
    assert (first["kind"], first["language"], first["content_type"], first["size"]) == ("card", "kn", "image/png", len(PNG))
    assert admin.get(first["address"]).content == PNG


def test_the_read_interface_orders_by_position_within_a_group_and_a_shared_any_language_asset_leads_without_a_language(admin, dev_db):
    a, b = card(admin, label="a")["id"], card(admin, label="b")["id"]
    admin.put(f"{BASE}/order", json={"order": [b, a]})
    assert [x["id"] for x in _read(dev_db, admin, MEHENDI)] == [b, a]

    act(admin, a, "shared-by-default")

    assert [x["id"] for x in _read(dev_db, admin, MEHENDI)] == [a, b]


def test_the_read_interface_covers_several_ceremonies_and_never_returns_uploading_failed_retired_or_deleted(admin, boss, dev_db):
    ready = card(admin, label="ok")["id"]
    other = card(admin, ceremony=RECEPTION, label="other")["id"]
    retired = card(admin, label="retired")["id"]
    act(admin, retired, "retire")
    deleted = card(admin, label="deleted")["id"]
    act(boss, deleted, "delete-file")
    start(admin)  # uploading
    bad = start(admin, content_type="image/jpeg", size=5)
    send_file(admin, bad, b"<html>", "image/jpeg")
    confirm(admin, bad.json()["asset"]["id"])  # failed

    result = _read(dev_db, admin, MEHENDI, RECEPTION, HALDI)

    seeded = [a["id"] for a in listing(admin, RECEPTION).json()["assets"] if a["id"] != other]
    assert len(seeded) == 1  # the seed's own card comes first (position 0), then the new one
    assert {str(k): [a["id"] for a in v] for k, v in result.items()} == {MEHENDI: [ready], RECEPTION: [*seeded, other], HALDI: []}


def test_the_read_interface_returns_codes_not_display_text(admin, dev_db):
    card(admin, label="Wedding card, Kannada", language="kn")

    only = _read(dev_db, admin, MEHENDI)[0]

    assert only["kind"] == "card" and only["language"] == "kn"
    assert "Wedding" not in str(only) and "label" not in only


def test_the_read_interface_for_no_ceremonies_is_empty(admin, dev_db):
    from sqlalchemy import create_engine

    engine = create_engine(dev_db)
    with engine.connect() as conn:
        assert ready_assets(conn, admin.app.state.providers.storage, []) == {}
    engine.dispose()


# ---- Access --------------------------------------------------------------------------------------


def _each_new_endpoint(person, asset_id, ceremony=MEHENDI):
    base = f"/api/ceremonies/{ceremony}/assets"
    return [
        person.patch(f"{base}/{asset_id}", json={"label": "New"}),
        person.put(f"{base}/order", json={"order": [asset_id]}),
        person.post(f"{base}/{asset_id}/shared-by-default"),
        person.delete(f"{base}/{asset_id}/shared-by-default"),
        person.post(f"{base}/{asset_id}/retire"),
        person.post(f"{base}/{asset_id}/restore"),
        person.post(f"{base}/{asset_id}/delete-file"),
    ]


def test_inviters_and_coordinators_are_refused_everywhere_and_nothing_changes(admin, inviter, coordinator):
    asset = card(admin, label="Kept")

    for person in (inviter, coordinator):
        for response in _each_new_endpoint(person, asset["id"]):
            assert (response.status_code, response.json()) == (403, FORBIDDEN)
    after = by_id(admin, asset["id"])
    assert (after["label"], after["retired"], after["deleted"], after["shared_by_default"]) == ("Kept", False, False, False)
    assert admin.get(asset["address"]).status_code == 200


def test_an_admin_cannot_delete_a_file(admin):
    asset = card(admin)

    refused = act(admin, asset["id"], "delete-file")

    assert (refused.status_code, refused.json()) == (403, FORBIDDEN)
    assert admin.get(asset["address"]).status_code == 200


def test_signed_out_callers_are_refused_everywhere_with_no_data(admin, client):
    asset = card(admin, label="Secret label")

    for response in _each_new_endpoint(client, asset["id"]):
        assert response.status_code == 401
        assert "Secret" not in response.text and asset["id"] not in response.text


def test_an_asset_id_cannot_be_changed_through_another_ceremonys_path(admin, boss):
    asset = card(admin)["id"]

    for response in (
        patch(admin, asset, RECEPTION, label="x"),
        act(admin, asset, "shared-by-default", RECEPTION),
        act(admin, asset, "shared-by-default", RECEPTION, method="delete"),
        act(admin, asset, "retire", RECEPTION),
        act(admin, asset, "restore", RECEPTION),
        act(boss, asset, "delete-file", RECEPTION),
        act(admin, asset, "retire", "not-a-uuid"),
        patch(admin, "not-a-uuid", label="x"),
    ):
        assert response.status_code == 404
    after = by_id(admin, asset)
    assert (after["label"], after["retired"], after["deleted"]) == ("Card", False, False)
    assert admin.get(after["address"]).status_code == 200


# ---- Logs ----------------------------------------------------------------------------------------


def test_logs_for_every_new_endpoint_carry_ids_kind_and_outcome_only(admin, boss, caplog):
    caplog.set_level(logging.DEBUG)
    label, name = "Zyxwv hush label", "Zyxwv-secret-name.png"
    one = card(admin, label=label, file_name=name, language="kn")
    two = card(admin, label=label, file_name=name)
    patch(admin, one["id"], label="Qrstu renamed secret", language="ta")
    patch(admin, one["id"], label="")
    admin.put(f"{BASE}/order", json={"order": [two["id"], one["id"]]})
    act(admin, one["id"], "shared-by-default")
    act(admin, one["id"], "shared-by-default", method="delete")
    act(admin, one["id"], "retire")
    act(admin, one["id"], "restore")
    act(admin, two["id"], "retire", RECEPTION)
    act(boss, two["id"], "delete-file")
    act(boss, two["id"], "restore")

    lines = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("wedding_api"))

    for action in ("edited", "reordered", "shared by default", "retired", "restored", "file deleted"):
        assert f"ceremony asset {action}" in lines, action
    for secret in ("Zyxwv", "hush", "secret-name", "Qrstu", "Wedding card", one["address"], two["address"]):
        assert secret not in lines, secret


def test_the_new_endpoints_are_wedding_level_and_take_no_household_id():
    from wedding_api.ceremony_assets import ceremony_assets_router
    from wedding_api.providers.registry import Providers

    router = ceremony_assets_router(None, Providers(**{f.name: None for f in dataclasses.fields(Providers)}))
    paths = {route.path for route in router.routes}

    assert {p.removeprefix("/api/ceremonies/{ceremony_id}/assets") for p in paths} >= {
        "/order", "/{asset_id}", "/{asset_id}/shared-by-default", "/{asset_id}/retire", "/{asset_id}/restore", "/{asset_id}/delete-file",
    }
    assert not any("household" in p.lower() for p in paths)


def test_the_read_interface_takes_ceremony_ids_as_text_or_uuid_and_answers_with_the_same_keys(admin, dev_db):
    """Later specs may hold Ceremony ids as text (the API returns them so); the answer is keyed as asked."""
    import uuid as uuid_module

    from sqlalchemy import create_engine

    asset_id = card(admin, label="any-text")["id"]
    engine = create_engine(dev_db)
    try:
        with engine.connect() as conn:
            storage = admin.app.state.providers.storage
            as_text = ready_assets(conn, storage, [MEHENDI])
            as_uuid = ready_assets(conn, storage, [uuid_module.UUID(MEHENDI)])
    finally:
        engine.dispose()
    assert asset_id in [a["id"] for a in as_text[MEHENDI]]
    assert [a["id"] for a in as_text[MEHENDI]] == [a["id"] for a in as_uuid[uuid_module.UUID(MEHENDI)]]

"""The registry contract for Super Admin Override (Spec 1.2, #139): every write route a registered
kind lists must refuse anyone but the Super Admin with `409 overridden` while the value is overridden.

    failures = contract_failures(app, kind)   # [] when the kind keeps its promise

Used by `test_overrides.py` over every kind in `overrides.REGISTRY`, so a later slice gets the test by
registering. It drives the real HTTP API: the Super Admin overrides the kind's contract target with
each route's `when` value, then the kind's `contract_actor` (someone who may normally write it) calls
the route, and the override is lifted again. A route with `link_household` is called with that
Household's Magic Link instead.
"""

from fastapi.testclient import TestClient

from staff_harness import sign_in_as


def contract_failures(app, kind) -> list[str]:
    boss = TestClient(app, base_url="https://testserver")
    actor = TestClient(app, base_url="https://testserver")
    sign_in_as(boss, "super-admin")
    sign_in_as(actor, kind.contract_actor)
    engine = app.state.engine
    with engine.connect() as conn:
        target = kind.contract_target(conn)
    lift = f"/api/overrides/{kind.name}/{target}/lift"
    failures = []
    for route in kind.write_routes:
        boss.post(lift, json={})  # start from no override, whatever an earlier route left
        made = boss.post("/api/overrides", json={"kind": kind.name, "target": target, "value": route.when})
        if made.status_code != 201:
            failures.append(f"{kind.name}: couldn't override {target} with {route.when!r} (HTTP {made.status_code})")
            continue
        with engine.connect() as conn:
            path, body = route.call(conn, target)
        if route.link_household:  # a Magic Link route: the Household's own link calls it, not a signed-in person
            with engine.connect() as conn:
                household = route.link_household(conn, target)
            headers = {"X-Link-Token": app.state.links.reissue(household=household)}
            answer = TestClient(app, base_url="https://testserver").request(route.method, path, json=body, headers=headers)
        else:
            answer = actor.request(route.method, path, json=body)
        if answer.status_code != 409 or answer.json().get("error") != "overridden":
            failures.append(f"{kind.name}: {route.method} {route.path} answered HTTP {answer.status_code}, not 409 overridden")
        boss.post(lift, json={})
    for client in (boss, actor):
        client.close()
    return failures

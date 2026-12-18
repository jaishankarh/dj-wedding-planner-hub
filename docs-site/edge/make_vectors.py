"""Writes `vectors.json`: Docs Passes signed by the Python signer, with what the edge
function must answer for each. `edge.test.mjs` replays them in Node, so both sides
are proven to agree. `api/tests/test_docs_pass_vectors.py` fails if the committed
file is stale. Regenerate with:

    uv run --project api python docs-site/edge/make_vectors.py
"""

import json
from pathlib import Path
from urllib.parse import quote

from wedding_api import docs_pass

NOW = 1_798_000_000
DOCS = "https://docs.example.org"
APP = "https://app.example.org"
ENV = "production"
CURRENT = "current-key-current-key-current-key-0001"
PREVIOUS = "previous-key-previous-key-previous-key-02"
RETIRED = "retired-key-retired-key-retired-key-0003"
USER = "7a3f0c2e-1b5d-4f6a-9c8e-2d4b6a8c0e1f"


def signed(area="manuals", expires=NOW + 600, key=CURRENT, env=ENV):
    return docs_pass.sign(USER, area, expires, key, env)


def tampered():
    head, payload, mac = signed("manuals").split(".")
    forged = docs_pass._b64(json.dumps({"u": USER, "a": "all", "e": NOW + 600, "n": ENV}, separators=(",", ":")).encode())
    return f"{head}.{forged}.{mac}"


def to_app(path):
    return f"{APP}/api/auth/docs-pass?next={quote(DOCS + path, safe='')}"


def case(name, pass_value, uri, expect, query=None, cookie_name=docs_pass.cookie_name(ENV)):
    request = {"uri": uri, "querystring": {k: {"value": v} for k, v in (query or {}).items()}, "cookies": {}}
    if pass_value is not None:
        request["cookies"][cookie_name] = {"value": pass_value}
    return {"name": name, "request": request, "expect": expect}


ALLOW = {"allow": True}
FRIENDLY = {"status": 403, "body_contains": "View Developer Docs"}


def go(location):
    return {"status": 302, "location": location}


def build():
    cases = [
        case("valid manuals pass reads a manual", signed("manuals"), "/manuals/admin/", ALLOW),
        case("valid manuals pass reads the manuals index", signed("manuals"), "/manuals/", ALLOW),
        case("valid manuals pass reads the manuals' assets", signed("manuals"), "/manuals/assets/stylesheets/main.css", ALLOW),
        case("manuals pass outside the manuals path gets the friendly page", signed("manuals"), "/runbook/", FRIENDLY),
        case("manuals pass cannot reach the developer docs", signed("manuals"), "/developer/architecture/", FRIENDLY),
        case("manuals pass cannot climb out with dot segments", signed("manuals"), "/manuals/../runbook/", FRIENDLY),
        case("manuals pass cannot climb out with an escaped dot segment", signed("manuals"), "/manuals/%2e%2e/runbook/", FRIENDLY),
        case("manuals pass cannot use a backslash", signed("manuals"), "/manuals/..\\runbook/", FRIENDLY),
        case("manuals pass cannot use a double slash", signed("manuals"), "//manuals/x", FRIENDLY),
        case("a prefix that only looks like manuals is refused", signed("manuals"), "/manuals-secret/", FRIENDLY),
        case("manuals pass on the bare root goes to the manuals", signed("manuals"), "/", go(DOCS + "/manuals/")),
        case("manuals pass on /manuals without a slash goes to the manuals", signed("manuals"), "/manuals", go(DOCS + "/manuals/")),
        case("all pass reads the root", signed("all"), "/", ALLOW),
        case("all pass reads the developer docs", signed("all"), "/developer/architecture/", ALLOW),
        case("all pass reads the runbook", signed("all"), "/RUNBOOK/", ALLOW),
        case("all pass reads the manuals too", signed("all"), "/manuals/admin/", ALLOW),
        case("no pass goes to the Docs Pass endpoint", None, "/manuals/admin/", go(to_app("/manuals/admin/"))),
        case("the wanted page keeps its query", None, "/search/", go(to_app("/search/?q=rsvp&page=2")), query={"q": "rsvp", "page": "2"}),
        case("an expired pass goes to the Docs Pass endpoint", signed("manuals", expires=NOW - 1), "/manuals/admin/", go(to_app("/manuals/admin/"))),
        case("a pass expiring this very second is expired", signed("manuals", expires=NOW), "/manuals/", go(to_app("/manuals/"))),
        case("a pass one second from expiry still works", signed("manuals", expires=NOW + 1), "/manuals/", ALLOW),
        case("a tampered pass (area raised to all) is refused", tampered(), "/runbook/", go(to_app("/runbook/"))),
        case("a pass signed with a wrong key is refused", signed("all", key=RETIRED), "/runbook/", go(to_app("/runbook/"))),
        case("a pass signed for staging is refused in production", signed("all", env="staging"), "/runbook/", go(to_app("/runbook/"))),
        case(
            "a staging pass under the production cookie name is refused",
            signed("all", env="staging"),
            "/runbook/",
            go(to_app("/runbook/")),
        ),
        case(
            "a pass under another environment's cookie name is not looked at",
            signed("all", env="staging"),
            "/runbook/",
            go(to_app("/runbook/")),
            cookie_name=docs_pass.cookie_name("staging"),
        ),
        case("a pass signed with the previous key is accepted during rotation", signed("all", key=PREVIOUS), "/runbook/", ALLOW),
        case("garbage in the cookie is refused", "not-a-pass", "/manuals/", go(to_app("/manuals/"))),
        case("an empty cookie is refused", "", "/manuals/", go(to_app("/manuals/"))),
        case("a pass with a missing signature is refused", ".".join(signed("all").split(".")[:2]) + ".", "/", go(to_app("/"))),
        case("a pass with a different version tag is refused", signed("all").replace("v1.", "v2.", 1), "/", go(to_app("/"))),
        case("an open-redirect path becomes the docs root", None, "//evil.example/x", go(to_app("/"))),
        case("a backslash path becomes the docs root", None, "/\\evil.example", go(to_app("/"))),
        case("a dot-segment path becomes the docs root", None, "/manuals/../../evil", go(to_app("/"))),
        case(
            "a next parameter in the query never decides where it goes",
            None,
            "/manuals/",
            go(to_app("/manuals/?next=https://evil.example/")),
            query={"next": "https://evil.example/"},
        ),
        case("an unsigned pass naming an area is refused", "v1." + docs_pass._b64(b'{"u":"x","a":"all","e":9999999999,"n":"production"}') + ".AAAA", "/", go(to_app("/"))),
    ]
    return {
        "now": NOW,
        "config": {"environment": ENV, "keys": [CURRENT, PREVIOUS], "docsOrigin": DOCS, "appOrigin": APP},
        "cases": cases,
    }


if __name__ == "__main__":
    out = Path(__file__).with_name("vectors.json")
    out.write_text(json.dumps(build(), indent=2) + "\n")
    print(f"wrote {out}")

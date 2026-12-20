"""Staff sign-in through the HTTP API (seam 1): real PostgreSQL, the fake email
provider and an injectable clock. The code is read from the fake outbox."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from wedding_api import ops
from wedding_api.app import create_app
from wedding_api.seed_data import KNOWN_SEED_STAFF

from conftest import roles_env

EMAIL = KNOWN_SEED_STAFF["email"]
NAME = KNOWN_SEED_STAFF["name"]
COOKIE = "__Host-session"


class Clock:
    def __init__(self):
        self.now = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def dev_db(empty_db, app_env, tmp_path):
    app_env(app_env="dev", **roles_env(empty_db), fake_provider_dir=str(tmp_path / "fakes"))
    assert ops.main(["migrate"]) == 0
    assert ops.main(["seed"]) == 0
    return empty_db


@pytest.fixture
def make_client(dev_db, clock):
    clients = []

    def make():
        client = TestClient(create_app(clock=clock), base_url="https://testserver")
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()


@pytest.fixture
def client(make_client):
    return make_client()


def last_code(client, to=EMAIL):
    """The most recent code mailed to `to`, read from the fake outbox."""
    messages = [m for m in client.get("/api/dev/outbox.json").json()["messages"] if m["to"] == [to]]
    digits = [w for w in messages[-1]["text"].split() if len(w) == 6 and w.isdigit()]
    return digits[0]


def request_code(client, email=EMAIL):
    return client.post("/api/auth/code", json={"email": email})


def sign_in(client, email=EMAIL):
    assert request_code(client, email).status_code == 200
    return client.post("/api/auth/verify", json={"email": email, "code": last_code(client, email)})


def test_a_seeded_super_admin_signs_in_with_a_code_from_the_outbox_and_signs_out(client):
    assert client.get("/api/auth/me").status_code == 401

    response = sign_in(client)

    assert response.status_code == 200
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["name"] == NAME
    assert me.json()["email"] == EMAIL
    assert me.json()["role"] == "super_admin"

    assert client.post("/api/auth/sign-out").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def verify(client, code, email=EMAIL):
    return client.post("/api/auth/verify", json={"email": email, "code": code})


def wrong_code(real):
    return "000000" if real != "000000" else "111111"


def test_a_wrong_code_is_refused_and_no_session_starts(client):
    request_code(client)

    response = verify(client, wrong_code(last_code(client)))

    assert response.status_code == 400
    assert response.json() == {"error": "wrong"}
    assert client.get("/api/auth/me").status_code == 401


def test_a_code_expires_after_ten_minutes(client, clock):
    request_code(client)
    code = last_code(client)

    clock.advance(minutes=10)

    assert verify(client, code).json() == {"error": "expired"}


def test_a_code_works_just_before_ten_minutes(client, clock):
    request_code(client)
    code = last_code(client)

    clock.advance(minutes=9, seconds=59)

    assert verify(client, code).status_code == 200


def test_a_code_works_only_once(client):
    sign_in(client)
    code = last_code(client)
    client.post("/api/auth/sign-out")

    response = verify(client, code)

    assert response.json() == {"error": "used"}
    assert client.get("/api/auth/me").status_code == 401


def test_a_new_request_voids_the_earlier_code(client):
    request_code(client)
    first = last_code(client)
    request_code(client)
    second = last_code(client)

    if first != second:  # one time in a million they collide
        assert verify(client, first).json() == {"error": "replaced"}
    assert verify(client, second).status_code == 200


def test_the_fifth_wrong_try_kills_the_code_even_for_the_right_digits(client):
    request_code(client)
    code = last_code(client)

    for _ in range(5):
        assert verify(client, wrong_code(code)).json() == {"error": "wrong"}

    assert verify(client, code).json() == {"error": "locked"}
    # asking again gives a working code
    request_code(client)
    assert verify(client, last_code(client)).status_code == 200


def test_four_wrong_tries_leave_the_code_alive(client):
    request_code(client)
    code = last_code(client)
    for _ in range(4):
        verify(client, wrong_code(code))

    assert verify(client, code).status_code == 200


def test_case_and_stray_spaces_in_the_email_do_not_matter(client):
    messy = f"  {EMAIL.upper()} "
    assert request_code(client, messy).status_code == 200

    response = verify(client, last_code(client), email=messy)

    assert response.status_code == 200
    assert client.get("/api/auth/me").json()["email"] == EMAIL


def test_the_code_email_says_what_it_is_has_no_link_and_goes_on_the_codes_stream(client):
    request_code(client)

    message = client.get("/api/dev/outbox.json").json()["messages"][-1]

    assert message["stream"] == "codes"
    assert message["to"] == [EMAIL]
    assert last_code(client) in message["text"]
    assert "10 minutes" in message["text"]
    assert "ignore" in message["text"].lower()
    assert "http" not in message["text"].lower()
    assert message["html"] is None


def deactivate(db_url, email=EMAIL):
    from conftest import query

    query(db_url, f"UPDATE users SET active = false WHERE email = '{email}'")


def test_the_code_request_answer_is_identical_for_active_deactivated_and_unknown_addresses(
    make_client, dev_db
):
    from conftest import query

    query(
        dev_db,
        "INSERT INTO users (id, name, email, role, active) VALUES"
        " (gen_random_uuid(), 'Gone Person', 'gone@seed.invalid', 'inviter', false)",
    )
    client = make_client()

    answers = [request_code(client, e) for e in (EMAIL, "gone@seed.invalid", "nobody@seed.invalid")]

    assert len({(r.status_code, r.content, r.headers["content-type"], r.headers["content-length"]) for r in answers}) == 1
    mailed = [m["to"] for m in client.get("/api/dev/outbox.json").json()["messages"]]
    assert mailed == [[EMAIL]]


def test_a_deactivated_person_cannot_sign_in_even_with_a_code_issued_earlier(client, dev_db):
    request_code(client)
    code = last_code(client)
    deactivate(dev_db)

    assert verify(client, code).json() == {"error": "wrong"}


def test_a_deactivated_persons_live_session_stops_on_the_next_request(client, dev_db):
    sign_in(client)
    assert client.get("/api/auth/me").status_code == 200

    deactivate(dev_db)

    assert client.get("/api/auth/me").status_code == 401


def test_requests_per_address_are_limited_to_five_an_hour_without_saying_more(client, clock):
    for _ in range(5):
        assert request_code(client).status_code == 200

    refused = request_code(client)
    assert refused.status_code == 429
    assert refused.json() == {"error": "rate_limited"}
    # the same refusal for an address that doesn't exist
    for _ in range(5):
        request_code(client, "nobody@seed.invalid")
    assert request_code(client, "nobody@seed.invalid").json() == refused.json()

    clock.advance(hours=1, seconds=1)
    assert request_code(client).status_code == 200


def test_requests_per_client_address_are_limited_to_thirty_an_hour(client):
    headers = {"CloudFront-Viewer-Address": "203.0.113.9:4431"}
    for i in range(30):
        r = client.post("/api/auth/code", json={"email": f"p{i}@seed.invalid"}, headers=headers)
        assert r.status_code == 200
    assert client.post("/api/auth/code", json={"email": "p31@seed.invalid"}, headers=headers).status_code == 429
    other = {"CloudFront-Viewer-Address": "203.0.113.10:4431"}
    assert client.post("/api/auth/code", json={"email": "p31@seed.invalid"}, headers=other).status_code == 200


def test_a_session_lasts_exactly_thirty_days_and_is_never_extended(client, clock):
    sign_in(client)

    clock.advance(days=29, hours=23, minutes=59)
    assert client.get("/api/auth/me").status_code == 200  # using it does not extend it

    clock.advance(minutes=1)
    assert client.get("/api/auth/me").status_code == 401


def test_signing_out_ends_the_session_even_for_a_copy_of_the_cookie(client, make_client):
    sign_in(client)
    stolen = client.cookies.get(COOKIE)
    other = make_client()
    other.cookies.set(COOKIE, stolen)
    assert other.get("/api/auth/me").status_code == 200

    client.post("/api/auth/sign-out")

    assert other.get("/api/auth/me").status_code == 401


def test_an_unknown_or_tampered_token_is_a_bare_401(client):
    sign_in(client)
    token = client.cookies.get(COOKIE)
    client.cookies.clear()
    client.cookies.set(COOKIE, token[:-1] + ("A" if token[-1] != "A" else "B"))

    response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.content == b""


def test_the_session_cookie_is_host_prefixed_secure_httponly_lax_and_has_no_domain(client):
    response = sign_in(client)

    cookie = response.headers["set-cookie"].lower()
    assert cookie.startswith(f"{COOKIE.lower()}=")
    for attribute in ("secure", "httponly", "samesite=lax", "path=/"):
        assert attribute in cookie
    assert "domain" not in cookie


def test_auth_responses_are_never_cached(client):
    assert client.get("/api/auth/me").headers["cache-control"] == "no-store"
    assert request_code(client).headers["cache-control"] == "no-store"


def test_a_state_changing_request_from_another_origin_is_refused(client):
    sign_in(client)

    foreign = client.post("/api/auth/sign-out", headers={"Origin": "https://evil.example"})

    assert foreign.status_code == 403
    assert client.get("/api/auth/me").status_code == 200  # nothing happened
    assert request_code_from(client, "https://evil.example").status_code == 403
    assert client.post("/api/auth/sign-out", headers={"Origin": "https://testserver"}).status_code == 200


def request_code_from(client, origin):
    return client.post("/api/auth/code", json={"email": EMAIL}, headers={"Origin": origin})


def test_no_code_or_token_is_stored_in_clear_in_any_table(client, dev_db):
    from conftest import query

    sign_in(client)
    code = last_code(client)
    token = client.cookies.get(COOKIE)

    tables = [r[0] for r in query(dev_db, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
    for table in tables:
        values = [str(v) for row in query(dev_db, f'SELECT * FROM "{table}"') for v in row]
        assert all(token not in v for v in values), table
        assert code not in values, table


def test_logs_and_error_bodies_never_carry_the_email_a_code_or_a_token(client):
    import json

    from wedding_api import logs

    bodies = []
    with logs.capture() as lines:
        r = request_code(client)
        bodies.append(r.text)
        code = last_code(client)
        bodies.append(verify(client, wrong_code(code)).text)
        ok = verify(client, code)
        bodies.append(client.post("/api/auth/code", json={"email": 5}).text)  # invalid body
        bodies.append(client.post("/api/auth/code", content=f'{{"email": "{EMAIL}"', headers={"content-type": "application/json"}).text)
        token = client.cookies.get(COOKIE)
        client.post("/api/auth/sign-out")
        bodies.append(client.get("/api/auth/me").text)

    watched = [EMAIL, EMAIL.split("@")[0], token]
    log_text = json.dumps(lines)
    for secret in watched:
        assert secret not in log_text
        assert all(secret not in body for body in bodies), secret
    assert not re.search(rf"\b{code}\b", log_text)
    assert all(code not in body for body in bodies)
    # the success body is the only place the person's own details appear
    assert EMAIL in ok.text
    events = {line["event"] for line in lines}
    assert {"sign-in code sent", "signed in", "signed out"} <= events  # ids and event names are logged
    assert all(line.get("user") for line in lines if line["event"] == "signed in")

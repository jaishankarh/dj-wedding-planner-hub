"""The one logging module (ADR-021, ticket #148): its output lines are its behaviour.

`logs.capture()` collects every line the module writes, exactly as written, parsed.
"""

import json
import logging
import secrets
import uuid

import pytest

from wedding_api import logs

MASK = logs.MASK
FAKE_LINK = "A1" + secrets.token_urlsafe(24)  # made at run time: no credential-shaped literal in the repo
USER = uuid.UUID("0b5c9a1e-3c52-4b7e-9a57-0d2f6c8e1a40")


@pytest.fixture
def lines():
    logs.configure(component="api", environment="staging", release="abc1234")
    with logs.capture() as written:
        yield written
    logs.configure(component="api", environment="dev", release="test")


def test_an_event_is_one_json_line_with_the_context(lines):
    with logs.request_context("3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"):
        logs.event("signed in", user=USER)

    [line] = lines
    assert line["event"] == "signed in"
    assert line["level"] == "info"
    assert (line["environment"], line["component"], line["release"]) == ("staging", "api", "abc1234")
    assert line["request_id"] == "3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"
    assert line["user"] == str(USER)
    assert line["time"].endswith("Z")


def test_the_written_text_is_json_on_one_line(capsys):
    logs.configure(component="ops", environment="dev", release="local")
    try:
        logs.event("ops command", level="warning", command="migrate", result="refused")
        written = capsys.readouterr().err.strip().splitlines()
    finally:
        logs.configure(component="api", environment="dev", release="test")
    line = json.loads(written[-1])
    assert (line["level"], line["component"], line["command"], line["result"]) == ("warning", "ops", "migrate", "refused")


def test_a_line_outside_a_request_has_no_request_id(lines):
    logs.event("signed in", user=USER)
    assert lines[0]["request_id"] is None


def test_safe_field_kinds_are_written_as_given(lines):
    logs.event(
        "request",
        method="POST",
        route="/api/access/grants/{grant_id}/revoke",
        status=403,
        duration_ms=12.5,
        count=3,
        welcome_sent=True,
        permission="manage_people",
        stream="codes",
        role="inviter",
    )
    line = lines[0]
    assert line["method"] == "POST"
    assert line["route"] == "/api/access/grants/{grant_id}/revoke"
    assert (line["status"], line["duration_ms"], line["count"]) == (403, 12.5, 3)
    assert line["welcome_sent"] is True
    assert (line["permission"], line["stream"], line["role"]) == ("manage_people", "codes", "inviter")


def test_unknown_fields_are_masked(lines):
    logs.event("person added", name="Meera Seedwell", note="anything at all", user=USER)
    line = lines[0]
    assert line["name"] == MASK and line["note"] == MASK
    assert "Meera" not in json.dumps(line)


@pytest.mark.parametrize(
    "field, value",
    [
        ("user", "Meera Seedwell"),  # an id field must be an id
        ("count", "three"),
        ("count", True),
        ("status", 99),
        ("route", "/api/people?email=a@b.example"),
        ("permission", "not_a_permission"),
        ("stream", "marketing"),
        ("role", "Meera Seedwell"),
        ("welcome_sent", "yes"),
        ("duration_ms", -1),
    ],
)
def test_a_known_field_with_a_value_of_the_wrong_shape_is_masked(lines, field, value):
    logs.event("x", **{field: value})
    assert lines[0][field] == MASK


@pytest.mark.parametrize(
    "secret",
    [
        "meera.seedwell@seed.invalid",
        "+91 90000 00001",
        "9876543210",
        "123412341234",  # an Aadhaar-shaped run
        "Ab3dEf6hIj9kLm2nOp5qRs",  # a 22-character link token
    ],
)
def test_the_pattern_net_masks_personal_data_in_any_field(lines, secret):
    logs.event("x", route=f"/api/{secret}", logger=f"lib.{secret}")
    text = json.dumps(lines[0])
    assert secret not in text


def test_uuids_pass_the_net(lines):
    ids = uuid.UUID("12345678-1234-4234-8234-123456789012")
    logs.event("x", user=ids, by=str(ids))
    assert lines[0]["user"] == str(ids) and lines[0]["by"] == str(ids)


def test_event_names_and_field_names_are_fixed(lines):
    with pytest.raises(ValueError):
        logs.event("sent to meera.seedwell@seed.invalid")
    with pytest.raises(ValueError):
        logs.event("x", event="y")  # a reserved key


def test_exception_messages_are_masked_types_and_frames_kept(lines):
    def fail():
        raise ValueError('Key (email)=(meera.seedwell@seed.invalid) already exists; Meera Seedwell')

    try:
        fail()
    except ValueError as error:
        logs.event("sign-in code not sent", level="warning", exc=error, user=USER)

    line = lines[0]
    assert "Meera" not in json.dumps(line) and "seed.invalid" not in json.dumps(line)
    assert line["exception"]["type"] == "ValueError"
    frames = line["exception"]["frames"]
    assert any(f["function"] == "fail" and f["file"].endswith("test_logging.py") and f["line"] > 0 for f in frames)
    assert all("/home/" not in f["file"] for f in frames)


def test_standard_library_and_library_lines_are_scrubbed_the_same_way(lines):
    logging.getLogger("sqlalchemy.engine").warning("connecting as %s", "meera.seedwell@seed.invalid")
    logging.getLogger("uvicorn.error").error("Hello Meera Seedwell")
    try:
        raise RuntimeError("password=hunter2 for Meera")
    except RuntimeError:
        logging.getLogger("botocore").exception("call failed for Meera")

    assert len(lines) == 3
    text = "\n".join(json.dumps(line) for line in lines)
    for secret in ("Meera", "seed.invalid", "hunter2"):
        assert secret not in text
    first, second, third = lines
    assert (first["event"], first["logger"], first["level"]) == ("library log", "sqlalchemy.engine", "warning")
    assert second["level"] == "error" and second["environment"] == "staging"
    assert third["exception"]["type"] == "RuntimeError"


def test_library_loggers_configured_before_the_module_are_routed_through_it(lines):
    stray = logging.getLogger("uvicorn.custom")
    stray.addHandler(logging.StreamHandler())
    stray.propagate = False
    logs.configure(component="api", environment="staging", release="abc1234")

    stray.warning("Meera")
    assert stray.handlers == [] and stray.propagate
    assert lines[-1]["logger"] == "uvicorn.custom"


def test_the_web_servers_access_log_is_off(lines):
    logging.getLogger("uvicorn.access").info('127.0.0.1 - "GET /api/people/abc HTTP/1.1" 200')
    assert lines == []


def test_a_release_outside_the_safe_shape_is_masked():
    logs.configure(component="api", environment="dev", release="meera.seedwell@seed.invalid")
    try:
        with logs.capture() as written:
            logs.event("x")
    finally:
        logs.configure(component="api", environment="dev", release="test")
    assert written[0]["release"] == MASK


@pytest.mark.parametrize(
    "given, kept",
    [
        ("3F2B8F0E-6C1D-4D7A-9C3E-1A2B3C4D5E6F", "3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"),
        ("not-a-uuid", None),
        ("", None),
        (None, None),
        ("meera.seedwell@seed.invalid", None),
    ],
)
def test_a_request_id_is_kept_only_when_it_is_a_uuid(given, kept):
    made = logs.request_id_from(given)
    if kept:
        assert made == kept
    else:
        assert str(uuid.UUID(made)) == made


# --- The suite-wide check (conftest.py) ---------------------------------------------------


@pytest.mark.parametrize(
    "leak",
    ["Priya Testwani", "priya.testwani@seed.invalid", "+91 90000 00001", "9000000001", "12 Invented Lane", "Rohan Makebelieve", "admin-2@seed.invalid", "MEERA SEEDWELL"],
)
def test_the_suite_wide_check_recognises_every_seed_persons_details(leak):
    from conftest import seed_details_in

    assert seed_details_in(json.dumps({"event": "x", "note": f"about {leak} today"}))


def test_the_suite_wide_check_passes_ids_and_masks():
    from conftest import seed_details_in

    assert seed_details_in(json.dumps({"event": "signed in", "user": str(USER), "name": MASK})) == []


def test_the_suite_wide_check_is_watching_this_run():
    from conftest import SUITE_LOG

    logs.event("signed in", user=USER)
    assert SUITE_LOG["lines"] > 0


# --- Lines reported by another component (client errors, ticket #149) --------------------


def test_a_reported_line_carries_the_reporting_components_context(lines):
    with logs.request_context("3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"):
        with logs.reported_context(component="web", release="dev-1a2b3c4"):
            logs.event("signed in", user=USER)
        logs.event("signed out", user=USER)

    reported, own = lines
    assert (reported["component"], reported["release"], reported["environment"]) == ("web", "dev-1a2b3c4", "staging")
    assert reported["request_id"] == "3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"
    assert (own["component"], own["release"]) == ("api", "abc1234")


def test_a_reported_line_masks_a_component_or_release_of_the_wrong_shape(lines):
    with logs.reported_context(component="Priya Testwani", release="priya.testwani@seed.invalid"):
        logs.event("signed in", user=USER)

    [line] = lines
    assert (line["component"], line["release"]) == (MASK, MASK)


def test_a_reported_error_keeps_its_frames_with_queries_fragments_and_personal_data_cut(lines):
    error = logs.ReportedError(
        type="TypeError",
        frames=[
            {"file": "assets/index-B3kZ9aQx.js", "line": 1, "column": 2345, "function": "RsvpForm"},
            {"file": "https://cdn.example/lib.js?v=3#x", "line": 88, "column": 12},
            {"file": f"src/r/{FAKE_LINK}.tsx#t={FAKE_LINK}", "line": 3, "column": 4},
            {"file": "src/x.tsx", "line": "9000000001", "column": -1, "function": "send to priya.testwani@seed.invalid"},
        ],
    )
    logs.event("signed in", level="error", exc=error, user=USER)

    [line] = lines
    assert line["exception"] == {
        "type": "TypeError",
        "frames": [
            {"file": "assets/index-B3kZ9aQx.js", "line": 1, "column": 2345, "function": "RsvpForm"},
            {"file": "https://cdn.example/lib.js", "line": 88, "column": 12},
            {"file": f"src/r/{MASK}.tsx", "line": 3, "column": 4},
            {"file": "src/x.tsx", "line": MASK, "column": MASK, "function": f"send to {MASK}"},
        ],
    }


def test_reported_text_kinds_net_first_then_cap(lines):
    logs.register_field("test_reported_message", "reported_message")
    logs.register_field("test_reported_path", "reported_path")
    message = "Cannot read priya.testwani@seed.invalid " + "x" * 2000
    logs.event("signed in", test_reported_message=message, test_reported_path=f"/r/abc?q=Priya#{FAKE_LINK}")

    [line] = lines
    assert line["test_reported_message"].startswith(f"Cannot read {MASK} xxx")
    assert len(line["test_reported_message"]) == 1000
    assert line["test_reported_path"] == "/r/abc"
    for name in ("test_reported_message", "test_reported_path"):
        logs.FIELDS.pop(name)


@pytest.mark.parametrize("given", ["Priya Testwani", "priya.testwani@seed.invalid", "+91 90000 00001", "Type Error"])
def test_a_reported_error_type_of_the_wrong_shape_is_masked(lines, given):
    logs.event("signed in", exc=logs.ReportedError(type=given, frames=[]), user=USER)

    assert lines[0]["exception"] == {"type": MASK, "frames": []}


def test_a_reported_error_keeps_at_most_fifty_frames(lines):
    frames = [{"file": "src/App.tsx", "line": n, "column": 1} for n in range(80)]
    logs.event("signed in", exc=logs.ReportedError(type="Error", frames=frames), user=USER)

    assert [f["line"] for f in lines[0]["exception"]["frames"]] == list(range(50))


def test_an_override_target_of_two_ids_is_logged_but_not_one_with_anything_else_in_it(lines):
    pair = f"{USER}:{USER}"
    for target in (pair, f"{USER}:Meera", f"{pair}:x"):
        logs.event("x", target=target)
    assert [line["target"] for line in lines] == [pair, MASK, MASK]

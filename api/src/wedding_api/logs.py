"""The one logging module (ADR-021, ticket #148). Every log line of the API, the ops
function and later jobs is written here, scrubbed at the source.

    from . import logs
    logs.event("permission refused", level="warning", user=user.id, permission=name, route=template)

Each line is one JSON object on standard error (CloudWatch in Lambda):

    {"time": "2026-12-20T10:00:00.123Z", "level": "warning", "environment": "staging",
     "component": "api", "release": "<commit>", "request_id": "<uuid or null>",
     "event": "permission refused", "user": "<uuid>", "permission": "manage_people", ...}

`level` and `event` are always top-level keys (the alarms' metric filters match them).

Scrubbing, in this order:
1. **Event names are fixed strings** (lowercase words, spaces, hyphens); nothing is
   interpolated into them, so a name that isn't that shape raises `ValueError`.
2. **Fields by kind.** Each field name has a kind in `FIELDS` (id, enum, count, boolean,
   duration, route template, HTTP status, Permission, Release, Email Stream, logger). A
   value of the right shape is written as given; a value of the wrong shape, or a field
   the registry doesn't know, is written as `MASK`.
3. **The pattern net** then masks, inside any string value, anything shaped like an email,
   a phone number or long digit run (8 or more digits), or a token (20 or more base64url
   characters with a digit or capital). UUIDs pass it. Release values are checked by
   their own strict shape instead (a commit hash would look like a token).
4. **Exceptions** keep only their type and code frames (file, line, function); the
   message is never written.
5. **Standard library and third-party loggers** go through the same handler: their lines
   become a `library log` event with the logger's name and level; their message and
   arguments are never written (free text), only an exception's type and frames.

The request ID is a context value: `request_context(id)` sets it for a block (the API
middleware, the ops function); every line in the block carries it. `configure()` is
called once at API, ops and job start-up (again is harmless: it updates the context).
Tests read the output with `capture()`.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import re
import sys
import traceback
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime

MASK = "[masked]"
LIBRARY_EVENT = "library log"
RESERVED = frozenset({"time", "level", "environment", "component", "release", "request_id", "event", "exception"})
MAX_FRAMES = 20

_EVENT_NAME = re.compile(r"^[a-z]([a-z -]{0,62}[a-z])?$")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_UUID_PAIR = re.compile(f"{_UUID.pattern}:{_UUID.pattern}")  # e.g. an Override's "<guest>:<ceremony>"
_EMAIL = re.compile(r"[^\s@\"]+@[^\s@\"]+")
_PHONE_OR_DIGITS = re.compile(r"\+?\(?\d[\d\s().-]{6,}\d")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,}")
_MIN_DIGITS = 8

_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
_reported: contextvars.ContextVar[dict] = contextvars.ContextVar("reported", default={})
_context = {"environment": "dev", "component": "api", "release": "local"}
_sinks: list[Callable[[dict], None]] = []


# --- Field kinds ------------------------------------------------------------------------

HTTP_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
_ENUM = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,63}$")
_ROUTE = re.compile(r"^/[A-Za-z0-9_.{}/-]{0,199}$")
_RELEASE = re.compile(r"^([0-9a-f]{7,40}|[a-z][a-z0-9._-]{0,39})$")
_LOGGER = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,99}$")
# A reported error's type (a JavaScript constructor name, a CSP directive).
_ERROR_TYPE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$-]{0,63}$")
# Reported text (client error reports only, ADR-021 amendment 2026-12-20): free text another
# component sent, after the pattern net, then cut to these lengths.
REPORTED_MESSAGE_CHARS = 1000
REPORTED_PATH_CHARS = 300
REPORTED_LABEL_CHARS = 100
REPORTED_MAX_FRAMES = 50


def _id(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    if isinstance(value, str) and (_UUID.fullmatch(value) or _UUID_PAIR.fullmatch(value)):
        return value.lower()
    return MASK


def _enum(value):
    return value if isinstance(value, str) and _ENUM.fullmatch(value) else MASK


def _method(value):
    return value if value in HTTP_METHODS else MASK


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else MASK


def _boolean(value):
    return value if isinstance(value, bool) else MASK


def _duration(value):
    ok = isinstance(value, int | float) and not isinstance(value, bool) and value >= 0
    return round(value, 3) if ok else MASK


def _route(value):
    ok = isinstance(value, str) and (_ROUTE.fullmatch(value) or value == "unmatched")
    return value if ok else MASK


def _http_status(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and 100 <= value <= 599 else MASK


def _permission(value):
    from .permissions import REGISTRY

    # `super_admin_only` is not a Permission (Super Admin Override, ADR-022) but names the refusal.
    return value if isinstance(value, str) and (value in REGISTRY or value == "super_admin_only") else MASK


def _release(value):
    return value if isinstance(value, str) and _RELEASE.fullmatch(value) else MASK


def _email_stream(value):
    from .providers import STREAMS

    return value if value in STREAMS else MASK


def _logger(value):
    return value if isinstance(value, str) and _LOGGER.fullmatch(value) else MASK


def _reported_message(value):
    """An error message a browser reported: the pattern net first (emails, phones, digit runs,
    tokens), then at most 1,000 characters. Names can't be recognised, so they stay: the one
    kind that may hold free text, used only for client error reports (ADR-021, 2026-12-20)."""
    return net(value)[:REPORTED_MESSAGE_CHARS] if isinstance(value, str) else MASK


def _reported_path(value):
    """A path or address a browser reported: everything from the first `?` or `#` cut (queries
    and fragments hold Magic Link tokens and search text), then the net, then 300 characters."""
    return net(re.split(r"[?#]", value, maxsplit=1)[0])[:REPORTED_PATH_CHARS] if isinstance(value, str) else MASK


def _reported_label(value):
    """A short label a browser reported (browser, operating system, a stack frame's function)."""
    return net(value)[:REPORTED_LABEL_CHARS] if isinstance(value, str) else MASK


KINDS: dict[str, Callable] = {
    "id": _id,
    "enum": _enum,
    "http_method": _method,
    "count": _count,
    "boolean": _boolean,
    "duration": _duration,
    "route": _route,
    "http_status": _http_status,
    "permission": _permission,
    "release": _release,
    "email_stream": _email_stream,
    "logger": _logger,
    "reported_message": _reported_message,
    "reported_path": _reported_path,
    "reported_label": _reported_label,
}
_ALREADY_NETTED = frozenset({"release", "reported_message", "reported_path", "reported_label"})

# Field name -> kind. A field not listed here is always masked. Add a field here (and to
# docs/developer/features/logging-and-alarms.md) before logging it; never add a free-text one.
FIELDS: dict[str, str] = {
    "user": "id",  # the signed-in User the line is about
    "by": "id",  # the User who did it
    "person": "id",  # the User it was done to
    "id": "id",  # the row the event made or changed
    "rsvp_request": "id",
    "household": "id",  # the Household a refusal or planning event is about (Spec 2.2)
    "guest": "id",  # the Guest a Health Note event or refusal is about (Spec 2.4); never their name
    "kind": "enum",  # an Override kind
    "target": "id",  # the person (or item) an Override is about
    "role": "enum",
    "outcome": "enum",
    "command": "enum",
    "result": "enum",
    "method": "http_method",
    "route": "route",
    "status": "http_status",
    "duration_ms": "duration",
    "count": "count",
    "sessions_ended": "count",
    "role_changed": "boolean",
    "welcome_sent": "boolean",
    "permission": "permission",
    "stream": "email_stream",
    "logger": "logger",
    "reply": "id",  # a Reply in the Triage Inbox (Spec 5.3)
    "match": "enum",  # a Reply's match: matched, unmatched_none, unmatched_several
    "state": "enum",  # a Reply's state: unread, read, resolved, not_a_reply
    "stored": "count",  # a Reply's attachments kept in the private bucket (Spec 5.3, #293)
    "listed": "count",  # a Reply's attachments listed by name and type only
    # Bill Reading (Spec 7.2, #256): never what was read, only how the reading went.
    "provider": "enum",
    "error_kind": "enum",
    "files": "count",
    "pages": "count",
    "input_tokens": "count",
    "output_tokens": "count",
}


def register_field(name: str, kind: str) -> None:
    """Add a field of a known kind (for later modules); refuses reserved names and clashes."""
    if kind not in KINDS:
        raise ValueError(f"unknown field kind {kind!r}")
    if name in RESERVED or FIELDS.get(name, kind) != kind:
        raise ValueError(f"field {name!r} is reserved or already has another kind")
    FIELDS[name] = kind


# --- The pattern net --------------------------------------------------------------------


def net(text: str) -> str:
    """Mask emails, phone numbers and long digit runs, and token-shaped runs; keep UUIDs."""
    kept: list[str] = []

    def keep(match: re.Match) -> str:
        kept.append(match.group(0))
        return f"\x00{len(kept) - 1}\x00"

    text = _UUID.sub(keep, text)
    text = _EMAIL.sub(MASK, text)
    text = _PHONE_OR_DIGITS.sub(lambda m: MASK if sum(c.isdigit() for c in m.group(0)) >= _MIN_DIGITS else m.group(0), text)
    text = _TOKEN.sub(lambda m: MASK if re.search(r"[0-9A-Z]", m.group(0)) else m.group(0), text)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], text)


def scrub_fields(fields: dict) -> dict:
    clean = {}
    for name, value in fields.items():
        if name in RESERVED:
            raise ValueError(f"{name!r} is a reserved log key")
        kind = FIELDS.get(name)
        value = KINDS[kind](value) if kind else MASK
        if isinstance(value, str) and kind not in _ALREADY_NETTED:
            value = net(value)
        clean[name] = value
    return clean


# --- Request IDs ------------------------------------------------------------------------


def request_id_from(value) -> str:
    """The given request ID when it is a UUID (lower-cased), otherwise a fresh one."""
    if isinstance(value, str) and _UUID.fullmatch(value.strip()):
        return str(uuid.UUID(value.strip()))
    return str(uuid.uuid4())


def current_request_id() -> str | None:
    return _request_id.get()


@contextlib.contextmanager
def reported_context(*, component: str, release: str) -> Iterator[None]:
    """Lines written inside the block are another component's, reported to the API (a browser's
    client error): they carry that component and its Release, both checked by shape."""
    token = _reported.set(
        {"component": component if isinstance(component, str) and _ENUM.fullmatch(component) else MASK, "release": _release(release)}
    )
    try:
        yield
    finally:
        _reported.reset(token)


@contextlib.contextmanager
def request_context(request_id: str) -> Iterator[str]:
    """Every line written inside the block carries this request ID (made safe first)."""
    rid = request_id_from(request_id)
    token = _request_id.set(rid)
    try:
        yield rid
    finally:
        _request_id.reset(token)


# --- Writing ----------------------------------------------------------------------------


@dataclass(frozen=True)
class ReportedError:
    """An error another component reported (the web app): a type and stack frames of file,
    line, column and function. Pass it as `exc=`; it is scrubbed like everything else: the
    type by shape, each frame's file as a reported path (query and fragment cut, the net),
    its function as a reported label, at most 50 frames. Its message is a separate field."""

    type: object
    frames: list = field(default_factory=list)


def _reported_exception(error: ReportedError) -> dict:
    kind = error.type if isinstance(error.type, str) and _ERROR_TYPE.fullmatch(error.type) else MASK
    frames = []
    for frame in list(error.frames or [])[:REPORTED_MAX_FRAMES]:
        frame = frame if isinstance(frame, dict) else {}
        written = {"file": _reported_path(frame.get("file")), "line": _count(frame.get("line")), "column": _count(frame.get("column"))}
        if frame.get("function") is not None:
            written["function"] = _reported_label(frame.get("function"))
        frames.append(written)
    return {"type": net(kind), "frames": frames}


_logger_for_events = logging.getLogger("wedding")


def event(name: str, /, *, level: str = "info", exc: BaseException | ReportedError | None = None, **fields) -> None:
    """Write one event line. `name` is a fixed string; fields are checked by kind."""
    if not isinstance(name, str) or not _EVENT_NAME.fullmatch(name):
        raise ValueError("an event name is a fixed lowercase phrase, with nothing interpolated into it")
    clean = scrub_fields(fields)
    extra = {"wedding_event": name, "wedding_fields": clean}
    exc_info = None
    if isinstance(exc, ReportedError):
        extra["wedding_exception"] = _reported_exception(exc)
    elif exc is not None:
        exc_info = (type(exc), exc, exc.__traceback__)
    _logger_for_events.log(logging.getLevelNamesMapping()[level.upper()], name, exc_info=exc_info, extra=extra)


def _frame_file(path: str) -> str:
    for marker in ("site-packages/", "/wedding_api/"):
        if marker in path:
            rest = path.split(marker, 1)[1]
            return ("wedding_api/" + rest) if marker == "/wedding_api/" else rest
    return "/".join(path.replace("\\", "/").split("/")[-2:])


def _exception(exc_info) -> dict:
    kind, _, tb = exc_info
    frames = traceback.extract_tb(tb)[-MAX_FRAMES:]
    return {
        "type": kind.__name__ if kind else "unknown",
        "frames": [{"file": _frame_file(f.filename), "line": f.lineno or 0, "function": f.name} for f in frames],
    }


def format_line(record: logging.LogRecord) -> dict:
    line = {
        "time": datetime.fromtimestamp(record.created, UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{int(record.msecs):03d}Z",
        "level": record.levelname.lower(),
        **_context,
        **_reported.get(),
        "request_id": _request_id.get(),
    }
    name = getattr(record, "wedding_event", None)
    if name is not None:
        line["event"] = name
        line.update(record.wedding_fields)
    else:  # the standard library or a third-party logger: never its message or arguments
        line["event"] = LIBRARY_EVENT
        line.update(scrub_fields({"logger": record.name}))
    if record.exc_info and record.exc_info[0] is not None:
        line["exception"] = _exception(record.exc_info)
    elif getattr(record, "wedding_exception", None) is not None:
        line["exception"] = record.wedding_exception
    return line


class JsonLineHandler(logging.Handler):
    """The one handler on the root logger. Writes to the current `sys.stderr`."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = json.dumps(format_line(record), default=str, separators=(",", ":"))
            sys.stderr.write(text + "\n")
            sys.stderr.flush()
            for sink in list(_sinks):
                sink(json.loads(text))
        except Exception:  # noqa: BLE001 - logging must never break a request
            self.handleError(record)


def configure(component: str, environment: str, release: str) -> None:
    """Set the context every line carries and route every logger through the one handler."""
    _context.update(
        environment=environment if _ENUM.fullmatch(environment or "") else MASK,
        component=component if _ENUM.fullmatch(component or "") else MASK,
        release=_release(release),
    )
    root = logging.getLogger()
    for handler in list(root.handlers):
        if not isinstance(handler, JsonLineHandler) and type(handler).__module__.split(".")[0] not in ("_pytest", "pytest"):
            root.removeHandler(handler)
    if not any(isinstance(h, JsonLineHandler) for h in root.handlers):
        root.addHandler(JsonLineHandler())
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    for other in list(logging.root.manager.loggerDict.values()):
        if isinstance(other, logging.Logger):
            other.handlers.clear()
            other.propagate = True
    # The web server's access log would carry raw paths (ids, link tokens): the API writes
    # its own `request` line instead.
    logging.getLogger("uvicorn.access").disabled = True


@contextlib.contextmanager
def capture() -> Iterator[list[dict]]:
    """Every line written inside the block, parsed from the exact text written."""
    written: list[dict] = []
    _sinks.append(written.append)
    try:
        yield written
    finally:
        _sinks.remove(written.append)


@contextlib.contextmanager
def watch(sink: Callable[[dict], None]) -> Iterator[None]:
    """Call `sink` with every line written inside the block (the suite-wide log check)."""
    _sinks.append(sink)
    try:
        yield
    finally:
        _sinks.remove(sink)

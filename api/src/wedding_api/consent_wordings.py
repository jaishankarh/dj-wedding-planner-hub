"""The versioned wordings of every kind of Consent (Spec 4.1, #207): which Catalogue keys each
version is made of. The text itself is in the Catalogue (`catalogue/en.json`, `legal: true`).

The version is the **English** wording's: a translation edit never changes it. A released version
is never edited; a change of meaning is a new version that lists its keys (reusing the unchanged
ones, so their translations and corrections carry on) and a one-line `change`. Every version stays
here, so an old Consent can always be shown (`consents.wording(..., version=n)`). A test pins the
English of each released version. Adding a kind: add its versions here, see
docs/developer/features/privacy-and-consent.md.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Section:
    title: str  # Catalogue key
    text: tuple[str, ...]  # Catalogue keys, a paragraph or list item each


@dataclass(frozen=True)
class Wording:
    summary: tuple[str, ...]  # what is shown first (Catalogue keys)
    more: tuple[Section, ...] = ()  # the Read more page
    change: str | None = None  # what changed since the version before, in one line

    def keys(self) -> tuple[str, ...]:
        more = [key for section in self.more for key in (section.title, *section.text)]
        return (*self.summary, *more, *([self.change] if self.change else []))


def _v1(name: str) -> str:
    return f"consent.privacy_notice.v1.{name}"


def _section(title: str, *names: str) -> Section:
    return Section(_v1(title), tuple(_v1(name) for name in names))


_NOTICE_1 = Wording(
    summary=tuple(map(_v1, ("collect", "see", "india", "keep", "rights", "responsible"))),
    more=(
        _section("who.title", "who.body"),
        _section(
            "collect.title", "collect.people", "collect.answers", "collect.travel", "collect.health", "collect.id",
            "collect.technical", "collect.children",
        ),
        _section("why.title", "why.body"),
        _section("see.title", "see.body", "see.vendors", "see.link"),
        _section("where.title", "where.body"),
        _section("services.title", "services.aws", "services.database", "services.ai", "services.google", "services.messaging"),
        _section("keep.title", "keep.body", "keep.record"),
        _section("rights.title", "rights.body"),
    ),
)

# Version 2 adds Bill Reading (ADR-025). It is the first version shown to real Households: version 1 is
# the earlier draft, kept (and used by the seed) like any other old version.
_V2_AI = "consent.privacy_notice.v2.services.ai"
_NOTICE_2 = Wording(
    summary=(*_NOTICE_1.summary[:3], "consent.privacy_notice.v2.bills", *_NOTICE_1.summary[3:]),
    more=tuple(
        Section(s.title, tuple(_V2_AI if key == _v1("services.ai") else key for key in s.text)) for s in _NOTICE_1.more
    ),
    change="consent.privacy_notice.v2.change",
)

PRIVACY_NOTICE = "privacy_notice"
HEALTH_NOTE = "health_note"
ID_PROOF = "id_proof"
GUARDIAN = "guardian"

# The Health Note consent (Spec 2.4; version 2, Spec 4.1 #210, names the Guest, caterers, vendors and
# AI). Version 1 is the text staff read aloud before #210; old Consents keep it.
_HEALTH_1 = Wording(summary=("consent.health_note.v1.text",))
_HEALTH_2 = Wording(
    summary=tuple(f"consent.health_note.v2.{name}" for name in ("what", "who", "india", "never", "keep", "child")),
)
# The ID Proof consent (ADR-005): the step and wording; Spec 9.1 builds the upload. `{purpose}` and
# `{viewers}` name the Hotel or ticket and who sees it.
_ID_PROOF_1 = Wording(summary=tuple(f"consent.id_proof.v1.{name}" for name in ("what", "who", "keep")))

# Guardian consent before a minor's details (ADR-023, Spec 4.1 #211). `{name}` is the child.
_GUARDIAN_1 = Wording(summary=tuple(f"consent.guardian.v1.{name}" for name in ("what", "who", "back")))

WORDINGS: dict[str, dict[int, Wording]] = {
    PRIVACY_NOTICE: {1: _NOTICE_1, 2: _NOTICE_2},
    HEALTH_NOTE: {1: _HEALTH_1, 2: _HEALTH_2},
    ID_PROOF: {1: _ID_PROOF_1},
    GUARDIAN: {1: _GUARDIAN_1},
}


def current_version(kind: str) -> int:
    return max(WORDINGS[kind])

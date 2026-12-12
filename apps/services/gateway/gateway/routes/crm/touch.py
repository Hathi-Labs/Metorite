"""CRM · where a lead and a deal came from (CRX rung 2a, task 6055).

Spec: ``project-docs/specs/crm_complete.md`` §5, "2a. First and latest touch on
the lead". No route. This module is the ONE builder and the ONE reader of
``crm_leads.first_touch``, ``crm_leads.latest_touch`` and
``crm_deals.first_touch``.

**A touch** is what a web form saw of one post: ``form_id``, ``tag``, ``utm``,
``page``, ``referrer`` and ``at`` (UTC, ISO 8601). A key with no value is absent.

**Who writes it.**

* A form that makes a lead writes both touches (:func:`of_new_lead`). It fills
  ``lead_source`` from the tag of the form, only when the post gave none.
* A form post of a known lead moves ``latest_touch`` (:func:`move_latest`). The
  first touch is write-once, and no other field of the lead changes.
* A form that makes a deal writes ``first_touch`` and ``lead_source`` of the
  deal (:func:`of_new_deal`).
* A conversion copies ``lead_source`` and ``first_touch`` of the lead to its
  deal (:func:`copied_to_deal`).
* A delete of a lead clears the copy on its deals (:func:`clear_copies`).

**Outside text.** A visitor picks the utm keys, the page and the referrer. The
door already checked each one (``public_form._context``). :func:`of_post` cuts
each one again, and it keeps no query of the page, and no path segment
that holds an email, a phone number or a long random string. :func:`words` makes plain
text: no control or direction character, no scheme and no mark of a link. The
page draws it as text, and a chat answer puts it in a « » fence.

**Dark** behind ``CRM_TOUCH_ORGS`` (:func:`flags.touch_allowed`). Off, no write
names a touch column, and the read of a record is the read of before.

Fences: ``tests/unit/test_crm_touch.py``, ``tests/unit/test_crm_touch_r8.py``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote, urlsplit

from acb_common import get_logger
from gateway.routes.crm import flags
from gateway.routes.crm.core import (
    DEALS,
    LEADS,
    from_jsonb,
    load_row,
    savepoint,
    update_row,
)
from sqlalchemy import text

_log = get_logger("gateway.crm.touch")

#: The utm keys that a touch keeps (``public_form.UTM_KEYS``; a test holds the
#: two equal).
UTM_KEYS: tuple[str, ...] = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content")
#: The most letters of one utm value, and of the page or the referrer.
UTM_MAX = 200
URL_MAX = 500
#: The most letters of one part of the sentence.
PART_MAX = 80

#: The touch columns of each table, for the file of an org off the flag.
COLUMNS: dict[str, frozenset[str]] = {
    LEADS.table: frozenset({"first_touch", "latest_touch"}),
    DEALS.table: frozenset({"first_touch", "lead_source"}),
}

_FORM_NAMES_SQL = (
    "SELECT id, name FROM crm_forms WHERE id = ANY(CAST(:ids AS uuid[]))"
)
#: ``lead_source`` stays: it is the tag of a form, which a member chose.
_CLEAR_SQL = (
    "UPDATE crm_deals SET first_touch = NULL "
    "WHERE first_touch IS NOT NULL AND (lead_id = CAST(:lead AS uuid) "
    "OR id = CAST(:deal AS uuid))"
)

_UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
_UUID_IN = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
#: A turn from a letter to a digit, from a digit to a letter, or from a small
#: letter to a capital. A random string holds many, and a word holds few.
_TURN = re.compile(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])|(?<=[a-z])(?=[A-Z])")
_SCHEME = re.compile(r"\b[a-z][a-z0-9+.\-]*:/+", re.I)
_WWW = re.compile(r"www\.", re.I)
#: The marks of a link, of code and of emphasis in markdown and HTML.
_MARKS = re.compile(r"[\[\]<>()`*|\\!]")


# ── The build ───────────────────────────────────────────────────────────────


def _cut(value: Any, cap: int) -> str | None:
    """*value* with no control, format or surrogate character, cut to *cap*
    letters, or None for no text."""
    if not isinstance(value, str):
        return None
    clean = "".join(c for c in value if unicodedata.category(c) not in ("Cc", "Cf", "Cs"))
    return clean.strip()[:cap].strip() or None


def _address(value: Any) -> str | None:
    """A URL with no query, no fragment and no user, and with each private
    path segment masked, cut to :data:`URL_MAX`. The mask runs before the cut,
    so a cut never leaves half an email."""
    clean = _cut(value, 10 * URL_MAX)
    if not clean:
        return None
    bare = re.split(r"[?#]", clean, maxsplit=1)[0]
    # The FIRST mark: a path can hold a second URL, and the mask must read it.
    scheme, mark, rest = bare.partition("://")
    if not mark:
        scheme, rest = "", bare
    host, slash, path = rest.partition("/") if mark else ("", "", rest)
    host = host.rsplit("@", 1)[-1]
    return _cut(f"{scheme}{mark}{host}{slash}{_masked(path)}", URL_MAX)


def _private(segment: str) -> bool:
    """Whether a path segment can name a person or open a door: an email, a
    phone number, or a long random string. A slug of words is not private."""
    said = unquote(unquote(segment))
    if "@" in said or _UUID_IN.search(said):
        return True
    if re.fullmatch(r"[\d\s().+\-]+", said) and sum(c.isdigit() for c in said) >= 9:
        return True
    for word in re.split(r"[^A-Za-z0-9]+", said):
        digits, turns = sum(c.isdigit() for c in word), len(_TURN.findall(word))
        if len(word) >= 32 or (len(word) >= 12 and digits >= 5) or (
            len(word) >= 8 and turns >= (3 if digits > 2 else 5)
        ):
            return True
    return False


def _masked(path: str) -> str:
    """*path* with each private segment as "…"."""
    return "/".join("…" if _private(s) else s for s in path.split("/"))


def of_post(org: str | None, form_id: str, tag: str | None, seen: Any,
            *, at: datetime | None = None) -> dict[str, Any] | None:
    """The touch of one form post, or None for an org off ``CRM_TOUCH_ORGS``.

    *seen* is ``public_form.Seen``. *at* is the time of the post. None is now,
    and a retry passes the time of its submission row."""
    if not flags.touch_allowed(org):
        return None
    given = getattr(seen, "utm", None)
    given = given if isinstance(given, Mapping) else {}
    utm = {k: v for k in UTM_KEYS if (v := _cut(given.get(k), UTM_MAX))}
    touch = {
        "form_id": form_id,
        "tag": _cut(tag, UTM_MAX),
        "utm": utm,
        "page": _address(getattr(seen, "page_url", None)),
        "referrer": _address(getattr(seen, "referrer", None)),
        "at": (at or datetime.now(UTC)).astimezone(UTC).isoformat(),
    }
    return {k: v for k, v in touch.items() if v}


def of_new_lead(touch: Mapping[str, Any], lead_source: Any) -> dict[str, Any]:
    """The columns of a new lead: both touches, and the source from the tag
    when the post gave no source."""
    values: dict[str, Any] = {"first_touch": dict(touch), "latest_touch": dict(touch)}
    if not str(lead_source or "").strip() and touch.get("tag"):
        values["lead_source"] = touch["tag"]
    return values


def of_new_deal(touch: Mapping[str, Any]) -> dict[str, Any]:
    """The columns of a deal that a form makes."""
    values: dict[str, Any] = {"first_touch": dict(touch)}
    if touch.get("tag"):
        values["lead_source"] = touch["tag"]
    return values


def copied_to_deal(org: str | None, lead: Any) -> dict[str, Any]:
    """What a conversion copies from *lead* to its deal. ``{}`` for an org off
    the flag, so the INSERT is the INSERT of before."""
    if not flags.touch_allowed(org):
        return {}
    copied = {
        "lead_source": getattr(lead, "lead_source", None),
        "first_touch": _stored(getattr(lead, "first_touch", None)),
    }
    return {k: v for k, v in copied.items() if v}


async def move_latest(db: Any, lead_id: str, touch: Mapping[str, Any]) -> None:
    """Set ``latest_touch`` of a known lead. It never raises: without it the
    savepoint of the post would fail, and the post would make a second lead.

    A retry can run after a later post, so an older touch never replaces a
    newer one. ``touch=False`` of ``update_row``: the post changes no field of
    the lead, so ``updated_at`` and the Zoho mark stay."""
    try:
        async with savepoint(db):
            held = _stored(getattr(await load_row(db, LEADS.table, lead_id), "latest_touch", None))
            if _when(held) is None or _when(held) <= _when(touch):
                await update_row(db, LEADS.table, lead_id, {"latest_touch": dict(touch)}, touch=False)
    except Exception as exc:  # the note and the task matter more
        _log.warning("crm.touch.move_failed", lead_id=lead_id, error_class=type(exc).__name__)


async def clear_copies(db: Any, lead: Any) -> None:
    """Clear the touch that the deals of a lead copied, before its delete
    (DPDP). A lead with no touch sends no SQL."""
    if _stored(getattr(lead, "first_touch", None)):
        deal = getattr(lead, "converted_deal_id", None)
        await db.execute(text(_CLEAR_SQL), {
            "lead": str(lead.id), "deal": str(deal) if deal else None})
        # The copies of its deals that are in the Recycle bin (CRX 6d).
        from gateway.routes.crm.recycle import forget_touches

        await forget_touches(db, str(lead.id))


def hidden_columns(org: str | None, table: str) -> frozenset[str]:
    """The touch columns of *table* that the full export leaves out."""
    return frozenset() if flags.touch_allowed(org) else COLUMNS.get(table, frozenset())


# ── The read ────────────────────────────────────────────────────────────────


def _stored(value: Any) -> dict[str, Any] | None:
    found = from_jsonb(value)
    return found if isinstance(found, dict) and found else None


def _when(touch: Mapping[str, Any] | None) -> datetime | None:
    try:
        when = datetime.fromisoformat(str((touch or {}).get("at") or ""))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _plain(value: Any) -> str:
    """One part of the sentence: one line of plain text, with no scheme and no
    mark of a link, cut to :data:`PART_MAX` letters."""
    clean = _MARKS.sub("", _cut(value, URL_MAX) or "")
    before = None
    while clean != before:  # a removed part can make a new one
        before, clean = clean, _WWW.sub("", _SCHEME.sub("", clean))
    # With no colon, no scheme is left. A comma is the mark between two parts.
    clean = " ".join(re.sub(r"[:,]", " ", re.sub(r"/{2,}", "/", clean)).split())
    return clean if len(clean) <= PART_MAX else clean[: PART_MAX - 1].rstrip() + "…"


def _split(url: Any) -> tuple[str, str]:
    """``(host, path)`` of a stored address."""
    try:
        parts = urlsplit(str(url or ""))
        return parts.hostname or "", _masked(parts.path.rstrip("/"))
    except ValueError:
        return "", ""


def words(touch: Mapping[str, Any], form_name: str | None) -> str:
    """A touch in plain words: "Contact us form, google-ads, /printers/pro".

    The form, the tag, the utm source and the campaign, and the page. With no
    utm source, the site that the person came from. No part is said twice."""
    name = _plain(form_name) or ("A web form" if touch.get("form_id") else "")
    if name and not re.search(r"\bform\Z", name, re.I):
        name += " form"
    utm = touch.get("utm")
    utm = utm if isinstance(utm, Mapping) else {}
    host, path = _split(touch.get("page"))
    campaign = _plain(utm.get("utm_campaign"))
    source = _plain(utm.get("utm_source"))
    came_by = _split(touch.get("referrer"))[0]
    parts = [
        name, _plain(touch.get("tag")), source,
        f"campaign {campaign}" if campaign else "",
        _plain(path or host),
        f"from {_plain(came_by)}" if came_by and not source and came_by != host else "",
    ]
    said: list[str] = []
    for part in parts:
        if part and part.lower() not in [p.lower() for p in said]:
            said.append(part)
    return ", ".join(said)


def latest_source_sql(alias: str) -> str:
    """The source that the LATEST touch of a lead gives, as SQL: the tag of its
    last web form, or NULL when that form has no tag, or when it is the form of
    the first touch. Then ``lead_source`` says it (rung 5d). It is the rule of
    :func:`of_new_lead`, which fills ``lead_source`` from the tag."""
    return (f"CASE WHEN {alias}.latest_touch IS DISTINCT FROM {alias}.first_touch "
            f"THEN NULLIF(trim({alias}.latest_touch ->> 'tag'), '') END")


async def first_of(db: Any, org: str | None, row: Any) -> tuple[str, str | None] | None:
    """The first touch of ONE lead or deal as ``(words, at)``, for the journey
    strip (rung 5d). None for an org off the flag, or for no touch. It sends no
    SQL then."""
    touch = _stored(getattr(row, "first_touch", None)) if flags.touch_allowed(org) else None
    if not touch:
        return None
    ids = [i for i in [str(touch.get("form_id") or "")] if _UUID.match(i)]
    found = (await db.execute(text(_FORM_NAMES_SQL), {"ids": ids})).first() if ids else None
    said = words(touch, found.name if found is not None else None)
    return (said, str(touch.get("at") or "")[:40] or None) if said else None


async def attach(db: Any, org: str | None, entity: Any, row: Any, wired: dict[str, Any]) -> None:
    """Put ``touch`` on the read of ONE lead or deal: ``came_from`` and
    ``came_at``, and ``latest`` and ``latest_at`` for a later touch. Each text
    is :func:`words`. No key for an org off the flag, or for no touch."""
    if entity.table not in COLUMNS or not flags.touch_allowed(org):
        return
    first = _stored(getattr(row, "first_touch", None))
    latest = _stored(getattr(row, "latest_touch", None))
    latest = None if latest == first else latest
    ids = sorted({str(t.get("form_id") or "") for t in (first, latest) if t} - {""})
    ids = [i for i in ids if _UUID.match(i)]
    names: dict[str, str] = {}
    if ids:
        rows = (await db.execute(text(_FORM_NAMES_SQL), {"ids": ids})).fetchall()
        names = {str(r.id): r.name for r in rows}
    out: dict[str, Any] = {}
    for said, at, touch in (("came_from", "came_at", first), ("latest", "latest_at", latest)):
        if touch and (sentence := words(touch, names.get(str(touch.get("form_id"))))):
            out[said], out[at] = sentence, str(touch.get("at") or "")[:40] or None
    if entity is DEALS and "came_from" not in out:
        # A deal has no field for its source, so the line says it.
        source = _plain(getattr(row, "lead_source", None))
        if source:
            out["came_from"], out["came_at"] = source, None
    if out:
        wired["touch"] = out


__all__ = [
    "COLUMNS",
    "attach",
    "clear_copies",
    "copied_to_deal",
    "first_of",
    "hidden_columns",
    "latest_source_sql",
    "move_latest",
    "of_new_deal",
    "of_new_lead",
    "of_post",
    "words",
]

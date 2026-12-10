"""CRM · where a web form was seen (CRM-FORMS slice CRM-M10-UX-5, task 5015).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "UX-5 build
notes". Migration 686, the column ``crm_forms.seen_on``.

A person pastes the code of a form in their website. The load of the page
tells them that it works. There is no beacon and no route: the load carries
what is needed. ``public_form.FormSurface.view`` calls :func:`record` as its
last act, for a live form only.

**The sighting** (:func:`sighting_of`). The script code sends ``origin`` and
``page_url`` in its query, and its ``via`` is ``script``. The plain iframe
sends neither, so the ``Referer`` of the browser names the website, and its
``via`` is ``iframe``.

**What counts.** A load in a frame: ``Sec-Fetch-Dest`` says so, or the header
is absent and the query has ``embed=1``. A link that a person opens is no
website, so it never counts. The site is ``https``, with a public host name
and no port. Our own hosts and the hosts of site editors do not count
(:data:`PREVIEW_DOMAINS`, FX-34). A form with a list of allowed sites counts
only those sites.

⚠️ **A preview can count.** Only a preview on a host of the builder is known.
A preview on the host of the website itself looks like the website. One case
is known: the script code sends ``page_url``, so an admin page of WordPress
does not count. The iframe code sends the bare origin, so there it counts.
The Share tab says that a preview can count.

**A claim, for display only** (FX-64). Anybody can send any ``origin``. A
false one only adds a line that a member reads. Nothing trusts it, no code
links to it, and ``frame-ancestors`` stays the one control of the embed.

**What is stored** (:func:`merged`). At most :data:`SEEN_MAX` websites, newest
first: the host, how, and the first and the last time.

🔴 **The host only, never a path, a query or a fragment.** A form can sit in
the footer of each page, and the path of a page can name a visitor or hold a
secret (``/account/reset/<id>/<token>``). Members and the chat read the list.

* A host that was seen in the last :data:`WINDOW` is not written again.
* On a full list, a new host takes the place of the oldest one that was not
  seen in that window. When each host is that new, the new one is left out. So
  a flood of false sites never takes the place of a site that the last minutes
  saw, and it makes at most :data:`SEEN_MAX` writes in each window.

**What a member reads** (:func:`shown`). With a list of allowed sites, only
the websites on the list as it is now. So a site that a member takes off the
list is gone at once.

**It never hurts the page.** :func:`record` runs no statement when there is
nothing to write. Else it takes the form row with ``SKIP LOCKED``, so a save
of the editor never makes a visitor wait. It leaves ``version`` and
``updated_at`` as they are, so an editor gets no conflict. It runs in its own
savepoint, and it swallows each failure with a log line.

**A new link** (``forms.rotate_token``) clears the list, because the old code
stops at once.

**Tenancy (R5).** The org is the org of the door row. Each statement names it,
in the session of the door, where RLS binds it too.

Fences: ``tests/unit/test_crm_form_seen.py`` and
``tests/unit/test_crm_form_seen_r8.py`` (R8).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from acb_common import brand, get_logger, get_settings
from sqlalchemy import text

_log = get_logger("gateway.crm.form_seen")

#: The most websites that a form keeps (the CHECK ``crm_forms_seen_on``).
SEEN_MAX = 10
#: A host that was seen in this time is not written again.
WINDOW = timedelta(minutes=10)
#: The longest address that is read. ``embed.js`` sends at most 500 letters.
URL_MAX = 4096

SCRIPT, IFRAME = "script", "iframe"

#: The ``Sec-Fetch-Dest`` values of a load in a frame.
FRAME_DESTS: frozenset[str] = frozenset({"iframe", "frame", "embed", "object"})

#: A public host name in lower case: two labels or more, and a last label
#: that is a word. So an IP address and ``localhost`` never match.
_HOST_RE = re.compile(
    r"\A(?=.{4,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})\Z")

#: The last labels that no public website has (RFC 2606, 6761 and 6762, and
#: the usual names of a private network).
_PRIVATE_LABELS: frozenset[str] = frozenset({
    "localhost", "local", "localdomain", "internal", "intranet", "lan", "home", "corp",
    "private", "test", "example", "invalid", "onion", "arpa", "alt",
})

#: The editors and the previews of site builders (FX-34): the domain and each
#: name under it. Each is the builder's own. A website that a person publishes
#: on a free name of its builder is under another domain (``wixsite.com``,
#: ``webflow.io``, ``myshopify.com``, ``framer.website``), and it counts.
#: ``translate.goog`` serves a translated copy of a page.
PREVIEW_DOMAINS: tuple[str, ...] = (
    "wix.com", "webflow.com", "shopify.com", "shopifypreview.com", "framer.com",
    "framercanvas.com", "godaddy.com", "translate.goog",
)
#: An editor on a domain that also holds real websites: this host only.
PREVIEW_HOSTS: frozenset[str] = frozenset({"wordpress.com", "carrd.co"})
#: The admin pages of a WordPress site, on its own host. Only the check reads
#: the page, and nothing keeps it.
_PREVIEW_PAGE = re.compile(r"\Ahttps://[^/?#]+/wp-admin(?:[/?#]|\Z)", re.I)

_BLANK = re.compile(r"[\x00-\x20\x7f]")


@dataclass(frozen=True, slots=True)
class Sighting:
    """One load of a form in a website. It holds no page of the website."""

    host: str
    via: str


# ── The sighting ────────────────────────────────────────────────────────────


def site_of(raw: Any) -> str | None:
    """The host of an address on a public https website, or None. The rest of
    the address goes no further than this function."""
    if not isinstance(raw, str) or len(raw) > URL_MAX or not raw.isascii() or _BLANK.search(raw):
        return None
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or ""
    if parts.scheme != "https" or port is not None or "@" in parts.netloc:
        return None
    if not _HOST_RE.match(host) or host.rsplit(".", 1)[-1] in _PRIVATE_LABELS:
        return None
    return host


def own_hosts() -> frozenset[str]:
    """Our own hosts: a load there is never the website of a customer."""
    out = {h for b in brand.BRANDS.values() for h in (b.app_host, b.mcp_host, b.forms_host) if h}
    for base in (brand.forms_base_url(), str(getattr(get_settings(), "public_api_base_url", "") or "")):
        host = urlsplit(base.strip()).hostname
        if host:
            out.add(host)
    return frozenset(out)


def is_preview(host: str, page: Any = None) -> bool:
    """True for an editor or a preview of a site builder (FX-34). *page* is
    the address that the script code sent, if any."""
    if host in PREVIEW_HOSTS or (isinstance(page, str) and _PREVIEW_PAGE.match(page)):
        return True
    return any(host == d or host.endswith(f".{d}") for d in PREVIEW_DOMAINS)


def sighting_of(query: Mapping[str, str], *, referer: str | None = None,
                fetch_dest: str | None = None, allowed: Iterable[str] = ()) -> Sighting | None:
    """The website that loaded the form, or None when the load does not count."""
    dest = (fetch_dest or "").strip().lower()
    in_frame = dest in FRAME_DESTS if dest else query.get("embed") == "1"
    if not in_frame:
        return None
    framed_by = site_of(referer)
    if "origin" in query:
        via, host = SCRIPT, site_of(query["origin"])
        if framed_by is not None and framed_by != host:
            return None
    else:
        via, host = IFRAME, framed_by
    if host is None or not _allowed(host, allowed):
        return None
    if host in own_hosts() or is_preview(host, query.get("page_url")):
        return None
    return Sighting(host, via)


# ── The list ────────────────────────────────────────────────────────────────


def _allowed(host: str, allowed: Iterable[str]) -> bool:
    """True when the form may show on *host*: an empty list is any site."""
    listed = {str(o).strip().rstrip("/").lower() for o in allowed if o}
    return not listed or f"https://{host}" in listed


def _at(value: Any) -> datetime | None:
    try:
        at = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return at if at is not None and at.tzinfo is not None else None


def entries(stored: Any) -> list[dict[str, str]]:
    """The stored list, newest first. An entry that is not valid is left out,
    so a bad row never fails a page or a member read."""
    if isinstance(stored, str | bytes):
        try:
            stored = json.loads(stored)
        except ValueError:
            return []
    out: list[dict[str, str]] = []
    for row in stored if isinstance(stored, list) else []:
        if not isinstance(row, dict):
            continue
        host, via = row.get("host"), row.get("via")
        if not (isinstance(host, str) and _HOST_RE.match(host)
                and via in (SCRIPT, IFRAME) and _at(row.get("first_at")) and _at(row.get("last_at"))):
            continue
        out.append({"host": host, "via": via,
                    "first_at": row["first_at"], "last_at": row["last_at"]})
    out.sort(key=lambda r: _at(r["last_at"]), reverse=True)
    return out[:SEEN_MAX]


def shown(stored: Any, allowed: Iterable[str] | None) -> list[dict[str, str]]:
    """The list that a member reads: the stored websites that are still on the
    list of allowed sites."""
    listed = list(allowed or ())
    return [r for r in entries(stored) if _allowed(r["host"], listed)]


def _fresh(row: Mapping[str, str], now: datetime) -> bool:
    return abs(now - _at(row["last_at"])) < WINDOW


def merged(stored: Any, seen: Sighting, now: datetime) -> list[dict[str, str]] | None:
    """The list with *seen* in it, newest first, or None for nothing to write."""
    rows = entries(stored)
    if any(r["host"] == seen.host and _fresh(r, now) for r in rows):
        return None
    stamp = now.astimezone(UTC).isoformat(timespec="seconds")
    first = min((r["first_at"] for r in rows if r["host"] == seen.host), default=stamp)
    rows = [r for r in rows if r["host"] != seen.host]
    if len(rows) >= SEEN_MAX:
        old = [r for r in rows if not _fresh(r, now)]
        if not old:
            return None
        rows.remove(old[-1])  # newest first, so the last one is the oldest
    return [{"host": seen.host, "via": seen.via, "first_at": first, "last_at": stamp}, *rows]


# ── The write ───────────────────────────────────────────────────────────────

#: The form row, when nobody holds it. ``NO KEY`` lets a submission in.
_LOCK_SQL = (
    "SELECT seen_on FROM crm_forms WHERE id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid) AND door_id = CAST(:door AS uuid) "
    "AND status = 'live' AND deleted_at IS NULL FOR NO KEY UPDATE SKIP LOCKED"
)
#: ``version`` and ``updated_at`` stay, so an editor gets no conflict.
_WRITE_SQL = (
    "UPDATE crm_forms SET seen_on = CAST(:seen AS jsonb) WHERE id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid)"
)


def _now() -> datetime:
    return datetime.now(UTC)


async def record(req: Any, form: Any) -> None:
    """Keep the sighting of one page load of a live form. It never raises.

    *req* is the ``public_door.DoorRequest`` and *form* is the row that the
    page drew. A first look at that row costs no statement."""
    try:
        seen = sighting_of(req.query, referer=req.referer, fetch_dest=req.fetch_dest,
                           allowed=form.allowed_origins or ())
        now = _now()
        if seen is None or merged(getattr(form, "seen_on", None), seen, now) is None:
            return
        ids = {"id": str(form.id), "org": req.door.organization_id}
        async with req.db.begin_nested():
            row = (await req.db.execute(text(_LOCK_SQL), {**ids, "door": req.door.id})).first()
            rows = merged(row.seen_on, seen, now) if row is not None else None
            if rows is None:
                return  # a save holds the row, or another load wrote first
            await req.db.execute(text(_WRITE_SQL), {**ids, "seen": json.dumps(rows)})
        _log.info("crm.form_seen.recorded", form_id=str(form.id), via=seen.via)
    except Exception as exc:  # a visitor gets the page, whatever happens here
        _log.warning("crm.form_seen.failed", form_id=str(getattr(form, "id", "")),
                     error_class=type(exc).__name__)


__all__ = [
    "IFRAME",
    "PREVIEW_DOMAINS",
    "PREVIEW_HOSTS",
    "SCRIPT",
    "SEEN_MAX",
    "WINDOW",
    "Sighting",
    "entries",
    "is_preview",
    "merged",
    "own_hosts",
    "record",
    "shown",
    "sighting_of",
    "site_of",
]

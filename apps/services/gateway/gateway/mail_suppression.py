"""The one suppression gate of mail to an outside person (CRM-FORMS S13a).

Spec: ``project-docs/specs/crm_conversational.md`` "S13 build notes" B5 and
B6, and CRM-M11 items 3 and 4. Task 5348. Migration 633.

**What it is.** One module, outside ``routes/crm``, that every unattended or
bulk send to an outside person asks first. Today that is only the thank-you
queue of S13b and S13c. STU-O9 asks it later. A member's own reply is not
blocked, so a mail that a person writes and sends never calls it.

* :func:`is_suppressed` answers whether the org must not mail the address.
* :func:`suppress` puts the address on the list of the org.
* :func:`mint_optout_link` makes one opt-out link for one mail. The send job
  (S13c) calls it for each mail, and puts the link in the mail.
* :func:`suppress_by_link` is the act of the opt-out door
  (``gateway/mail_optout.py``).

``tests/unit/test_crm_suppression.py`` lists the callers of each function
(a static fence). A new caller joins that list in its own PR.

**The hash (FX-70).** The list keeps the SHA-256 of
``mail-suppression:v1:<org>:<address>``, never the address. The address is
trimmed and in lower case. The org is in the hash, so one address gives a
different hash in each org. An erasure (UX-7) may remove the address from
every other table, and the hash still stops a mail.

**It survives.** No table name starts with ``crm_``, so the CRM start over
never lists them. No column names a member, so the member purge never reads
them. Only the cascade of an org purge removes a row.

**The link.** ``<forms base>/f/<token>?u=<u>``. The token is the standing
``mail_optout`` door of the org (``public_door.standing_door``, with
``ref_id`` the org id). It is the same in each mail, so it is not a secret.
``u`` is 256 random bits for each link, and only its SHA-256 is kept, in
``mail_optout_links`` beside the address hash. S13b and S13c reuse this
table: the queue row keeps the id of its link row, and needs no copy of
``u``.

**The session.** Each function takes the caller's ``tenant_session(org)``
and runs SQL in it, so RLS keeps it in the bound org. Each statement names
the org too. The caller commits. The org is never request input: the door
takes it from the token row, and a send job from its queue row.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from typing import Any

from acb_common.brand import forms_base_url
from sqlalchemy import text

from gateway import public_door

#: The door kind of the opt-out link.
DOOR_KIND = "mail_optout"

#: The shape of ``source``. The column has the same CHECK.
_SOURCE_RE = re.compile(r"\A[a-z][a-z0-9_]{0,39}\Z")

#: The value ``u`` of a link: 256 random bits, 43 URL-safe characters.
U_RE = re.compile(r"\A[A-Za-z0-9_-]{43}\Z")

#: The longest address (RFC 5321).
_MAX_ADDRESS = 254

_IS_SQL = (
    "SELECT 1 FROM mail_suppressions "
    "WHERE organization_id = CAST(:o AS uuid) AND address_hash = :h"
)

_SUPPRESS_SQL = (
    "INSERT INTO mail_suppressions (organization_id, address_hash, source) "
    "VALUES (CAST(:o AS uuid), :h, :s) "
    "ON CONFLICT (organization_id, address_hash) DO NOTHING RETURNING id"
)

_LINK_INSERT_SQL = (
    "INSERT INTO mail_optout_links (organization_id, u_hash, address_hash) "
    "VALUES (CAST(:o AS uuid), :u, :h) RETURNING id"
)

_LINK_READ_SQL = (
    "SELECT address_hash FROM mail_optout_links "
    "WHERE organization_id = CAST(:o AS uuid) AND u_hash = :u"
)


class AddressInvalid(ValueError):
    """The text is not a mail address."""


#: The characters that a bare ``local@domain`` never holds in this product: the
#: ones that a mail header reads as a name, a group, a comment or a list.
_ADDRESS_FORBIDDEN = frozenset('<>",;()[]\\:')


def normalize_address(address: str) -> str:
    """The address, trimmed and in lower case. Raises :class:`AddressInvalid`
    for a text that is not ``local@domain`` or that is too long."""
    norm = str(address or "").strip().lower()
    local, at, domain = norm.partition("@")
    if not at or not local or not domain or "@" in domain or len(norm) > _MAX_ADDRESS:
        raise AddressInvalid("not a mail address")
    if any(c.isspace() for c in norm):
        raise AddressInvalid("not a mail address")
    # A bare addr-spec only. A form field may hold ``<a@b.c>``, ``"a"@b.c`` or
    # ``x,a@b.c``. Each spelling would get its own hash, so an opt-out of
    # ``a@b.c`` would not stop it, and a mail header would read it as another
    # recipient (S13c review, task 5350).
    if any(c in _ADDRESS_FORBIDDEN for c in norm):
        raise AddressInvalid("not a mail address")
    return norm


def _org(organization_id: str) -> str:
    return str(uuid.UUID(str(organization_id)))


def address_hash(organization_id: str, address: str) -> str:
    """The hash that the list keeps for *address* in the org (FX-70)."""
    seed = f"mail-suppression:v1:{_org(organization_id)}:{normalize_address(address)}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _u_hash(u: str) -> str:
    return hashlib.sha256(u.encode("utf-8")).hexdigest()


async def is_suppressed(db: Any, organization_id: str, address: str) -> bool:
    """True when the org must not mail *address*. A text that is not an
    address reads as suppressed, so a caller never mails it."""
    try:
        h = address_hash(organization_id, address)
    except AddressInvalid:
        return True
    row = (await db.execute(text(_IS_SQL), {"o": _org(organization_id), "h": h})).first()
    return row is not None


async def _suppress_hash(db: Any, organization_id: str, h: str, source: str) -> bool:
    if not _SOURCE_RE.match(source):
        raise ValueError("bad suppression source")
    row = (await db.execute(text(_SUPPRESS_SQL), {
        "o": _org(organization_id), "h": h, "s": source})).first()
    return row is not None


async def suppress(db: Any, organization_id: str, address: str, source: str) -> bool:
    """Put *address* on the list of the org. Returns True when this call
    added the row, and False when the address was on the list already."""
    return await _suppress_hash(db, organization_id, address_hash(organization_id, address),
                                source)


async def mint_optout_link(db: Any, organization_id: str, address: str) -> tuple[str, str]:
    """One opt-out link for one mail to *address*, as ``(link_id, url)``.

    It opens the standing door of the org the first time. The url is never
    relative: with no forms host it raises ``RuntimeError``, and nothing is
    written that the caller keeps, because the caller rolls back."""
    org = _org(organization_id)
    h = address_hash(org, address)
    base = forms_base_url()
    if not base:
        raise RuntimeError("forms_host_missing")
    _door_id, token = await public_door.standing_door(db, kind=DOOR_KIND, ref_id=org)
    u = secrets.token_urlsafe(32)
    link_id = (await db.execute(text(_LINK_INSERT_SQL), {
        "o": org, "u": _u_hash(u), "h": h})).scalar_one()
    return str(link_id), f"{base}/f/{token}?u={u}"


async def suppress_by_link(db: Any, organization_id: str, u: Any) -> bool:
    """The act of the opt-out door. Puts the address of link *u* on the list
    of the org. An unknown ``u`` or a bad shape changes nothing. Returns True
    only when *u* names a link of the org. The door shows the done page only
    for True. ``u`` is 256 random bits, so a guesser learns nothing of use."""
    if not isinstance(u, str) or not U_RE.match(u):
        return False
    row = (await db.execute(text(_LINK_READ_SQL), {
        "o": _org(organization_id), "u": _u_hash(u)})).first()
    if row is None:
        return False
    await _suppress_hash(db, organization_id, str(row.address_hash), "unsubscribe")
    return True


__all__ = [
    "DOOR_KIND",
    "U_RE",
    "AddressInvalid",
    "address_hash",
    "is_suppressed",
    "mint_optout_link",
    "normalize_address",
    "suppress",
    "suppress_by_link",
]

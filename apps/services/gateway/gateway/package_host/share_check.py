"""What a share or an unshare of an app does, before it happens (SHARE-3a-3a).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-3.md`` (task 6701). The
route is ``POST /studio/packages/{id}/share/check``. The share route calls the
same :func:`card` under its locks, so the check and the share cannot differ.

**The card.** :func:`card` finds the people that the owner named, runs the
refusals of the share, and gives a ``share_hash`` over all that it shows. The
share sends the hash back. When one fact moved, the hash moves too, and the
share writes nothing.

**A match.** A text with an ``@`` is an address, and it matches exactly. Any
other text is a name. Each word of it must equal a whole word of the display
name (:func:`words`). The match runs in Python, so no text of the request is
ever a pattern in the SQL.

* A word is a run of letters, marks and digits. Each other character splits, so
  ``%`` and ``_`` match nothing special, and a text with no word finds nobody.
* The case and the Latin, Greek and Cyrillic accents do not count: ``josé``
  equals ``JOSE``. The vowel signs of other scripts count. ``ł`` and ``ø`` are
  letters of their own, and no accents. Hidden format characters do not count.
* A display name that holds an address counts as no name, as in the audience.
* The owner is left out of the matches of a name when another person matches.

**The privacy rules.** The share reads the active members of the bound org only.
The unshare reads only the people who have a share from the owner. An entry with
no match has one text, whatever the reason. It costs the same statements, and
the answer never repeats what the caller sent. A person of an unshare whose
account is not active is found by address only, with no name.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session(org)``. No function takes an org, and each statement names the
bound org beside RLS. The owner is the session member.

This module writes nothing and takes no lock, except the locks of a share that
passes ``locked=True``. It writes no log line.

Fences: ``tests/unit/test_studio_share_check.py`` and, on a real database,
``tests/unit/test_studio_share_check_r8.py``.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from acb_auth.access import members_with_feature
from sqlalchemy import text

from gateway.package_host import audience, promotion, resolve
from gateway.package_host.sharing import SHARE_ROW
from gateway.package_host.store import (
    _BOUND_ORG,
    MAX_SUBJECT_BYTES,
    PromotionRefused,
    _member,
    _plain,
    locked_install,
    read_audience,
    read_install_row,
    refuse_unless_kept_private,
)

SHARE = "share"
UNSHARE = "unshare"
ACTS = (SHARE, UNSHARE)
#: The most names and addresses of one check.
MAX_ASKED = 10
#: The most people that one name shows. A count holds the rest. With
#: :data:`MAX_ASKED` it stays inside ``access.MAX_MEMBERS_AT_ONCE``.
MAX_MATCHES = 5
#: The most characters of a display name that the match reads.
MAX_NAME_READ = 200

#: The one text of an entry of a share that finds nobody. It says nothing about
#: a person who is suspended, removed, invited, unknown or of another company.
NO_MEMBER = "No active member of your organization matches."
#: The same for an unshare. It never says if the person exists.
NO_SHARE = "Nobody who has a share of this app from you matches."

#: The active members of the bound org: each one, or the ones of ``:emails``.
_MEMBERS_SQL = (
    "SELECT lower(email) AS email, display_name AS name FROM app_user "
    f"WHERE organization_id = {_BOUND_ORG} AND status = 'active' "
    "AND (CAST(:emails AS text[]) IS NULL OR lower(email) = ANY(CAST(:emails AS text[])))"
)
#: The people who have a share of the private install ``:install``, in any state.
_SHARED_SQL = (
    "SELECT DISTINCT lower(g.subject) AS email FROM package_install "
    f"JOIN app_grants AS g ON g.organization_id = {_BOUND_ORG} AND {SHARE_ROW} "
    f"WHERE package_install.organization_id = {_BOUND_ORG} "
    "AND package_install.id = CAST(:install AS uuid) "
    "AND package_install.scope_kind = 'private'"
)
#: The members of ``:emails`` who hold the role ``guest`` and no other role.
_GUESTS_SQL = (
    "SELECT lower(u.email) AS email FROM app_user AS u "
    "JOIN user_role AS ur ON ur.user_id = u.id "
    f"JOIN org_role AS r ON r.id = ur.role_id AND r.organization_id = {_BOUND_ORG} "
    f"WHERE u.organization_id = {_BOUND_ORG} AND u.status = 'active' "
    "AND lower(u.email) = ANY(CAST(:emails AS text[])) "
    "GROUP BY lower(u.email) HAVING bool_and(r.slug = 'guest')"
)


@dataclass(frozen=True)
class Ask:
    """One entry of the request: an *address*, or the *words* of a name."""

    address: str | None = None
    words: frozenset[str] = frozenset()


def words(name: str) -> frozenset[str]:
    """The folded words of *name*. The module docstring holds the rule."""
    out = []
    for ch in unicodedata.normalize("NFKD", name.casefold()):
        kind = unicodedata.category(ch)
        if "\u0300" <= ch <= "\u036f" or kind == "Cf":
            continue
        out.append(ch if kind[0] in "LMN" else " ")
    return frozenset("".join(out).casefold().split())


def addresses(people: object, owner: str) -> tuple[Ask, ...]:
    """The entries of a share, which takes addresses only, by its own rules."""
    return tuple(Ask(address=e) for e in promotion._people(people, _member(owner)))


def asks(people: object, owner: str) -> tuple[Ask, ...]:
    """The entries of a check, in order, or a :class:`promotion.ShareRefused`."""
    if isinstance(people, str) or not isinstance(people, Sequence):
        raise promotion.ShareRefused("bad_people", "The people must be a list.")
    if not people:
        raise promotion.ShareRefused("no_people", "Name at least one person.")
    if len(people) > MAX_ASKED:
        raise promotion.ShareRefused(
            "too_many_people", f"Name at most {MAX_ASKED} people in one check.")
    out = []
    for raw in people:
        if not _plain(raw, limit=MAX_SUBJECT_BYTES) or not str(raw).strip():
            raise promotion.ShareRefused(
                "bad_people", "Each person must be a name or an email address.")
        value = str(raw).strip()
        if "@" in value or value == "org" or value.startswith(promotion._NOT_A_PERSON):
            out.append(Ask(address=promotion.person_address(value, owner)))
        else:
            out.append(Ask(words=words(value)))
    return tuple(out)


def _matches(ask: Ask, known: dict[str, str | None], folded: dict[str, frozenset[str]],
             owner: str) -> list[str]:
    """The addresses of *known* that *ask* names, in the order of the answer.
    *known* gives the display name of each person who can match, and *folded*
    the words of it."""
    if ask.address is not None:
        return [ask.address] if ask.address in known else []
    if not ask.words:
        return []
    found = [e for e, have in folded.items() if ask.words <= have]
    if found == [owner]:
        raise promotion.ShareRefused("own_address", "The owner sees the install already.")
    return sorted((e for e in found if e != owner),
                  key=lambda e: ((known[e] or "").casefold(), e))


async def _known(db: Any, act: str, install: str, wanted: Sequence[Ask]
                 ) -> dict[str, str | None]:
    """The people who can match, with their names. A share knows the active
    members. An unshare knows the people of a share, and it has no name for a
    person whose account is not active.

    The statements depend on the act and on the KIND of the entries, and never
    on who the entries name. So an unknown person costs no other query."""
    exact = [a.address for a in wanted if a.address is not None]
    rows = (await db.execute(text(_MEMBERS_SQL), {
        "emails": exact if len(exact) == len(wanted) else None})).all()
    # A name with an address in it counts as no name (``audience._name``).
    members = {str(r.email): None if not r.name or "@" in r.name else str(r.name) for r in rows}
    if act == SHARE:
        return members
    shared = (await db.execute(text(_SHARED_SQL), {"install": install})).all()
    return {str(r.email): members.get(str(r.email)) for r in shared}


async def _refuse_other_sharer(db: Any, app: str, people: Sequence[str], owner: str) -> None:
    """The refusal ``shared_by_another_owner`` of the share, with no row lock."""
    met = (await db.execute(text(promotion.MET_ROWS_READ_SQL), {
        "app": app, "people": list(people)})).all()
    promotion.refuse_other_sharer(met, owner)


def _hash(shown: dict[str, Any]) -> str:
    """The hash of all that the card shows. The order of the people is no part."""
    facts = {**shown, "people": sorted(shown["people"], key=lambda p: p["email"])}
    raw = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def _once(found: Iterable[Sequence[str]]) -> list[str]:
    return list(dict.fromkeys(e for one in found for e in one))


async def _people_out(db: Any, act: str, app: str, owner: str, emails: Sequence[str],
                      known: dict[str, str | None]) -> dict[str, dict[str, Any]]:
    """What the card says of each person of *emails*."""
    if not emails:
        return {}
    studio: Collection[str] = await members_with_feature(db, emails, "studio")
    guests = {str(r.email) for r in (await db.execute(
        text(_GUESTS_SQL), {"emails": list(emails)})).all()}
    # A person with no active account has no name here, and is no guest.
    out: dict[str, dict[str, Any]] = {
        e: {"email": e, "name": audience.person_label(known[e]), "has_studio": e in studio,
            "guest": e in guests} for e in emails}
    if act == UNSHARE:
        rows = await read_audience(db, app_id=app, owner=owner, only=emails)
        for e, kept in audience.kept_after_unshare(rows, owner, emails).items():
            out[e]["keeps"] = kept
    return out


async def card(db: Any, *, act: str, app_id: str, live_version: int | None, paused: bool,
               install_id: str, owner: str, wanted: Sequence[Ask], locked: bool = False,
               ) -> dict[str, Any]:
    """What *act* does to the app *app_id* of *owner* for *wanted*, or the
    refusal of the share.

    The caller found *app_id*, *live_version* and *paused* in the row of the
    package, and *install_id* is the private install of *owner* for it. With
    *locked*, the caller holds the ``apps`` row, and this takes the org lock and
    the install row, as the share does. Without it, this takes no lock.

    ``share_hash`` is a text only when each entry names one person. ``people``
    is then the list that the share takes."""
    me = owner.strip().lower()
    row = await (locked_install(db, install_id, "a share") if locked
                 else read_install_row(db, install_id))
    live = await resolve.live_version(db, app_id=app_id)
    if act == SHARE:
        refuse_unless_kept_private(row, allow_draft=True)
        if live is None:
            raise PromotionRefused("not_published", "Publish the app first, then share it.")
    if (None if live is None else live.version) != live_version:
        # Only a check with no lock can see a publish between its statements.
        raise PromotionRefused(
            "version_changed", "The app was published again just now. Check it again.")
    known = await _known(db, act, install_id, wanted)
    folded = ({e: words(name[:MAX_NAME_READ]) for e, name in known.items() if name}
              if any(a.address is None for a in wanted) else {})
    found = [_matches(a, known, folded, me) for a in wanted]
    shown = [one[:MAX_MATCHES] for one in found]
    sure = _once(shown) if all(len(one) == 1 for one in found) else []
    if act == SHARE:
        await _refuse_other_sharer(db, app_id, _once(o for o in found if len(o) == 1), me)
    who = await _people_out(db, act, app_id, me, _once(shown), known)
    manifest = live.manifest if live is not None else None
    name = manifest.get("name") if isinstance(manifest, dict) else None
    out: dict[str, Any] = {
        "package_id": app_id,
        "act": act,
        "app_name": name if isinstance(name, str) else None,
        "version": live_version,
        "installed_version": row[1],
        "kept": row[5] is None,
        "ends_at": None if row[5] is None else row[5].isoformat(),
        "paused": paused,
        "people": [who[e] for e in sure],
    }
    return {
        **out,
        "share_hash": _hash(out) if sure else None,
        "asked": [
            {
                "position": n,
                "result": "none" if not one else "one" if len(one) == 1 else "many",
                "people": [who[e] for e in one[:MAX_MATCHES]],
                "people_more": max(0, len(one) - MAX_MATCHES),
                "message": (NO_MEMBER if act == SHARE else NO_SHARE) if not one else None,
            }
            for n, one in enumerate(found, start=1)
        ],
    }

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

**The hash is no one-time approval.** It says that the facts are the facts that
the owner read. After a share and an unshare the facts are the same again, so the
old hash works again. A caller that needs one approval for one act keeps its own
record.

**The role that comes back.** An unshare takes the entry of the person out of the
role map. ``roles_back`` names the lost roles that the map also gives to everyone
or to a group of the person, so a new share gives them again.

**An account that is not active** (``active`` false, an unshare only) has no name
here and no way to the app. That is no fact about the time after the account is
active again, so a card says neither "loses" nor "keeps".

**A role by name.** ``named_role`` is true when the role map of the private install
names the person. The unshare takes that entry too (``promotion.unshare_person``),
also for an account that is not active, behind a team install and in a pause.
It says nothing about a role that comes in another way, because an install in front can
stop that role. ``roles_back`` stays true with one: only a person whom the share serves
now loses a role, so a new share serves that person again.

**The words of a card.** ``has_studio`` comes first, because ``opens``, ``gets``,
``keeps``, ``can_save`` and ``can_delete`` do not read it. ``opens`` and ``keeps`` with ``other`` say that
the person gets the app in a way that the owner did not give. ``can_save`` and
``can_delete`` are ``viewer.can_do``, so they do not know a refusal that
``can_do`` does not tell. Each one stands alone: a role can save and never delete,
or the reverse. ``gets`` is the way of the person after the share. When its
``through`` is not ``share``, another copy still wins, and the share changes
nothing now.

**What no role changes.** ``core`` of a person is ``viewer.core_app``: the app reads
CRM records, tasks or another app, so no role changes a record for this person. It says
nothing about the next person: an older install of the other app can close the app for one
person only (``viewer.core_app``). It is None in a pause, as each fact of the role. ``reads_apps`` of the card is true when the live version
reads records of another app. A screen with these records opens only for a person who may
open that app too. The card names no other app.

**An archived install.** A share needs an active install, so the check and the
share both answer 409 ``not_active``. An unshare works in each state, and
``keeps`` still names the org install or the team that the person has.

Fences: ``tests/unit/test_studio_share_check.py`` and, on a real database,
``tests/unit/test_studio_share_check_r8.py``.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from acb_auth.access import members_with_feature
from acb_common.studio_manifest import outside_reads
from sqlalchemy import text

from gateway.package_host import audience, promotion, resolve, viewer
from gateway.package_host.sharing import SHARE_ROW
from gateway.package_host.store import (
    _BOUND_ORG,
    AUDIENCE_PLAN_END_SQL,
    MAX_SUBJECT_BYTES,
    PromotionRefused,
    _member,
    _plain,
    locked_install,
    read_audience,
    read_groups_of,
    read_install_row,
    read_role_map,
    refuse_unless_kept_private,
)
from gateway.studio.objects_store import list_objects

SHARE = "share"
UNSHARE = "unshare"
ACTS = (SHARE, UNSHARE)
#: The verbs that make ``can_save`` true, and the one of ``can_delete``.
SAVES = ("create", "update")
DELETES = ("delete",)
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
#: The people who have a share of the private install ``:install``, in any state:
#: each one, or the ones of ``:emails``. ``user_id`` is null for a subject with
#: no member row of the bound org.
_SHARED_SQL = (
    "SELECT DISTINCT lower(g.subject) AS email, CAST(u.id AS text) AS user_id FROM package_install "
    f"JOIN app_grants AS g ON g.organization_id = {_BOUND_ORG} AND {SHARE_ROW} "
    f"LEFT JOIN app_user AS u ON u.organization_id = {_BOUND_ORG} "
    "AND lower(u.email) = lower(g.subject) "
    f"WHERE package_install.organization_id = {_BOUND_ORG} "
    "AND package_install.id = CAST(:install AS uuid) "
    "AND package_install.scope_kind = 'private' "
    "AND (CAST(:emails AS text[]) IS NULL OR lower(g.subject) = ANY(CAST(:emails AS text[])))"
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
#: The version, the manifest and the role map of the installs ``:ids``. The ids
#: are ``text[]``, because asyncpg looks ``uuid[]`` up and then turns ``jit`` off
#: for the pooled connection (``store._AUDIENCE_PLAN_SQL``).
_INSTALLED_SQL = (
    "SELECT CAST(package_install.id AS text) AS id, package_install.version, v.manifest, "
    "package_install.role_map FROM package_install JOIN app_versions AS v "
    "ON v.organization_id = package_install.organization_id "
    "AND v.app_id = package_install.app_id AND v.version = package_install.version "
    f"WHERE package_install.organization_id = {_BOUND_ORG} "
    "AND package_install.id IN (SELECT CAST(i AS uuid) FROM unnest(CAST(:ids AS text[])) AS i)"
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


def asks(people: object, owner: str, read: Callable[[object, str], Ask] | None = None
         ) -> tuple[Ask, ...]:
    """The entries of a check, in order, or a :class:`promotion.ShareRefused`. *read*
    reads one entry. The check of a role takes a team too (``role_check``)."""
    if isinstance(people, str) or not isinstance(people, Sequence):
        raise promotion.ShareRefused("bad_people", "The people must be a list.")
    if not people:
        raise promotion.ShareRefused("no_people", "Name at least one person.")
    if len(people) > MAX_ASKED:
        raise promotion.ShareRefused(
            "too_many_people", f"Name at most {MAX_ASKED} people in one check.")
    return tuple(_placed(n, read or _ask, raw, owner) for n, raw in enumerate(people, start=1))


def _placed(position: int, read: Callable[..., Any], *args: Any) -> Any:
    """``read(*args)``. A refusal of the entry says its *position*, from 1."""
    try:
        return read(*args)
    except promotion.ShareRefused as exc:
        exc.position = position
        raise


def _ask(raw: object, owner: str) -> Ask:
    if not _plain(raw, limit=MAX_SUBJECT_BYTES) or not str(raw).strip():
        raise promotion.ShareRefused(
            "bad_people", "Each person must be a name or an email address.")
    value = str(raw).strip()
    if "@" in value or value == "org" or value.startswith(promotion._NOT_A_PERSON):
        return Ask(address=promotion.person_address(value, owner))
    return Ask(words=words(value))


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
                 ) -> tuple[dict[str, str | None], dict[str, str | None], frozenset[str]]:
    """The people who can match, with their names, the people who have a share
    from the owner, with their ids, and the active members of these. A share knows the active
    members. An unshare knows the people of a share, and it has no name for a
    person whose account is not active.

    The statements depend on the act and on the KIND of the entries, and never
    on who the entries name. So an unknown person costs no other query."""
    exact = [a.address for a in wanted if a.address is not None]
    only = exact if len(exact) == len(wanted) else None
    rows = (await db.execute(text(_MEMBERS_SQL), {"emails": only})).all()
    # A name with an address in it counts as no name (``audience._name``).
    members = {str(r.email): None if not r.name or "@" in r.name else str(r.name) for r in rows}
    shared = {str(r.email): r.user_id for r in (
        await db.execute(text(_SHARED_SQL), {"install": install, "emails": only})).all()}
    if act == SHARE:
        return members, shared, frozenset(members)
    return {e: members.get(e) for e in shared}, shared, frozenset(members)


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


async def _roles(db: Any, app: str, org: str | None, installs: Mapping[str, Iterable[str | None]],
                 groups: Mapping[str, Collection[str]]) -> dict[tuple[str, str], tuple[list[str], bool, bool, frozenset[str], bool]]:
    """The roles of each person at each of their *installs*, if they save, if they
    delete, the roles that the map gives with no entry of the person, and
    ``viewer.core_app``: no role changes a record of the app for this person.

    The key is ``(address, install)``. *groups* is ``store.read_groups_of``. ``resolve.member_roles`` reads the map.
    ``viewer.can_do`` is the answer that the app read gives to that person, so a
    person saves when a create or an update of some object is left there, and deletes
    when a delete is. With ``STUDIO_APP_ROLES_ORGS`` off it reads nothing. A person
    with no role writes nothing, so the objects are then not read. ``core`` is there
    for that person too, because the card then does not say that a role helps."""
    ids = sorted({i for found in installs.values() for i in found if i})
    if not ids or not viewer.app_roles_on(org):
        return {}
    rows = {str(r.id): r for r in (await db.execute(text(_INSTALLED_SQL), {"ids": ids})).all()}
    out: dict[tuple[str, str], tuple[list[str], bool, bool, frozenset[str], bool]] = {}
    # BRAIN-9c: the versions are read once, and the version of another app that a person
    # reads decides for that person. An app with no such read costs no more.
    rules: dict[int, viewer.CopyRule] = {}
    objects = None
    for email, found in installs.items():
        for i in {i for i in found if i in rows}:
            row = rows[str(i)]
            mine = viewer.InstalledApp(
                id=app, version=int(row.version), manifest=viewer._manifest(row.manifest) or {},
                roles=resolve.member_roles(row.role_map, email, groups.get(email, ())))
            who = viewer.row_viewer(email, mine, org)
            verbs: set[str] = set()
            if mine.version not in rules:
                rules[mine.version] = await viewer.copy_rule(db, mine)
            core = await viewer.core_app(db, mine, email, rules[mine.version])
            if who.roles:
                if objects is None:
                    objects = await list_objects(db, app)
                can = viewer.can_do(mine, who, objects, core) or {}
                verbs = {v for one in can.values() for v in one["verbs"]}
            # "@" is no address, so only ``org`` and the groups match here.
            wide = who.roles & resolve.member_roles(row.role_map, "@", groups.get(email, ()))
            out[email, str(i)] = (sorted(who.roles), not verbs.isdisjoint(SAVES),
                                  not verbs.isdisjoint(DELETES), wide, core)
    return out


#: The answer of :func:`_roles` for a person with no install.
_NO_ROLE: tuple[list[str], bool, bool, frozenset[str], bool] = ([], False, False, frozenset(), False)


async def _people_out(db: Any, act: str, app: str, install: str, owner: str, org: str | None,
                      paused: bool, emails: Sequence[str], known: dict[str, str | None],
                      shared: Mapping[str, str | None], active: Collection[str]) -> dict[str, dict[str, Any]]:
    """What the card says of each person of *emails*.

    A paused app shows to nobody, so no install wins, and the role of a person
    after the pause is not known. Each fact of the role is then None."""
    if not emails:
        return {}
    studio: Collection[str] = await members_with_feature(db, emails, "studio")
    guests = {str(r.email) for r in (await db.execute(
        text(_GUESTS_SQL), {"emails": list(emails)})).all()}
    rows = await read_audience(db, app_id=app, owner=owner, only=emails)
    # The groups need the plan of the audience read, and each later statement the normal one.
    groups = await read_groups_of(db, emails) if viewer.app_roles_on(org) else {}
    await db.execute(text(AUDIENCE_PLAN_END_SQL))
    ways = audience.reached(rows, owner, emails, share=install if act == SHARE else None)
    held = await _roles(
        db, app, org, {e: (w.now_id, w.after_id) for e, w in ways.items()}, groups)
    mine = None if act == SHARE else await read_role_map(db, install_id=install)
    by_name = {s for subjects in mine.role_map.values() for s in subjects} if mine else set()
    out: dict[str, dict[str, Any]] = {}
    for e in emails:
        way = ways[e]
        roles, saves, deletes, _wide, core = held.get((e, way.after_id or ""), _NO_ROLE)
        # A person with no active account has no name here, and is no guest.
        out[e] = {"email": e, "name": audience.person_label(known[e]), "has_studio": e in studio,
                  "guest": e in guests, "roles": None if paused else roles,
                  "can_save": None if paused else saves,
                  "can_delete": None if paused else deletes,
                  "core": None if paused else core}
        if act == SHARE:
            out[e] |= {"shared": e in shared, "opens": way.now, "gets": way.after}
        else:
            before, _s, _d, wide, _c = held.get((e, way.now_id or ""), _NO_ROLE)
            lost = set(before) - set(roles)
            # The DELETE of the share takes the id, so no address is in a path.
            out[e] |= {"user_id": shared[e], "active": e in active, "keeps": way.after,
                       "named_role": e in by_name,
                       "roles_lost": None if paused else sorted(lost),
                       "roles_back": None if paused else sorted(lost & wide)}
    return out


async def card(db: Any, *, act: str, app_id: str, live_version: int | None, paused: bool,
               install_id: str, owner: str, wanted: Sequence[Ask], org: str | None = None,
               locked: bool = False) -> dict[str, Any]:
    """What *act* does to the app *app_id* of *owner* for *wanted*, or the
    refusal of the share.

    The caller found *app_id*, *live_version* and *paused* in the row of the
    package, and *install_id* is the private install of *owner* for it. With
    *locked*, the caller holds the ``apps`` row, and this takes the org lock and
    the install row, as the share does. Without it, this takes no lock.

    *org* is the org of the session. Only the flag of the roles reads it.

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
    known, shared, active = await _known(db, act, install_id, wanted)
    folded = ({e: words(name[:MAX_NAME_READ]) for e, name in known.items() if name}
              if any(a.address is None for a in wanted) else {})
    found = [_placed(n, _matches, a, known, folded, me) for n, a in enumerate(wanted, start=1)]
    shown = [one[:MAX_MATCHES] for one in found]
    sure = _once(shown) if all(len(one) == 1 for one in found) else []
    if act == SHARE:
        await _refuse_other_sharer(db, app_id, _once(o for o in found if len(o) == 1), me)
    who = await _people_out(
        db, act, app_id, install_id, me, org, paused, _once(shown), known, shared, active)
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
        "reads_apps": bool(outside_reads(manifest).exports),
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

"""What one change of the roles of an install does, before it happens (SHARE-1c-3a).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1c-3a.md`` (task 6698). The route is
``POST /studio/packages/{id}/install/roles/check``. The chat tool of SHARE-1c-3b draws
its card from the answer of :func:`card`. Then it sends ``role_map`` with the ``PUT``,
and ``map_hash`` as ``based_on``.

**No rule of its own.** This module joins the rules of the other modules:

* ``share_check`` matches a name: whole words, folded, in Python (``words``,
  ``_matches``), with its limits ``MAX_ASKED``, ``MAX_MATCHES`` and ``MAX_NAME_READ``.
* ``store.checked_role_map`` runs each refusal of the save on the whole new map, with
  the limits of 200 subjects and 20 roles.
* ``role_facts.facts`` says what each role opens, and who gets it.
* ``resolve.member_roles`` says which roles a subject has.

**An entry** is a name, an address, ``group:<slug>`` or ``org``. A name also matches the
display name of a team, and a team with no display name by its slug. ``everyone`` and
the words of ``audience.EVERYONE`` name everyone. A give looks at the active members and
the teams of the bound org. A take looks at the subjects of the stored map only, in each
role of it. A person whose account is not active then matches by address only.
Each entry gives ``one``, ``many`` or ``none``. With ``many`` or ``none``, no map is
built and each fact is None.

**The new map.** The server builds the whole map. A role that the installed version does
not have leaves it, because a save that keeps one is refused. ``dropped`` names it with
the count of its subjects.

**The privacy rules.** An entry with no match has one text, whatever the reason, and it
costs the same statements. The answer never repeats the entry. A refusal names no
address. ``place`` of a refusal of the store counts in the new map, and ``position``
counts in the entries. This module writes no log line. ⚠️ A name is text of another
person, and ``app_name`` and a role are text of the app.

**Tenancy (R5).** :func:`card` takes a session that the caller opened with
``tenant_session(org)``, and each statement names the bound org beside RLS. The owner is
the session member. The route owns the check that the member owns the app.

**A read.** It takes no lock and writes nothing. Several statements read, so the save
compares ``based_on`` under its locks and runs each refusal again.

**What** ``roles_hash`` **covers.** Each fact that the card shows, so it moves when one of
them moves:

* the act, the role, the app, its name, the installed ``version`` and ``paused``
* ``scope`` and ``scope_name``
* ``map_hash``, so the stored map, and ``dropped``
* what the ROLE opens: its entry of ``can``, and ``reveals``
* ``core``, ``changed`` and ``reads_apps``
* each row of ``people``, with its ``reach``

It covers no fact of another role or of a subject that the card does not name: the other
entries of ``can`` and of ``reach``. It covers the counts of a team and of everyone, and not
their members, so a member who leaves while another joins can move nothing. It is None unless
each entry names one subject. It is no one-time approval: the same facts give the same hash.

**What no role changes.** The top ``core`` is the rule for a member who holds no version of
the other app. ``core`` of a person is ``viewer.core_app``: an older install of the other app
can close the app for one person only. A team and everyone name no person, so their ``core``
is None. ``reads_apps`` is true when the installed version reads the records of another app.
Only then can one of their members still be refused, and the card says so.

Fence: ``tests/unit/test_studio_role_check_r8.py``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from acb_auth.permissions import normalize_grant_subject
from acb_common.studio_fields import NORMAL
from acb_common.studio_manifest import outside_reads
from sqlalchemy import text

from gateway.package_host import audience, promotion, resolve, role_facts, share_check, viewer
from gateway.package_host.store import (
    _AUDIENCE_PLAN_SQL,
    AUDIENCE_PLAN_END_SQL,
    MAX_SUBJECT_BYTES,
    Install,
    InstallNotFound,
    _plain,
    checked_role_map,
    group_names,
    read_groups_of,
    read_role_map,
    refuse_unknown_roles,
)
from gateway.studio import packages_store
from gateway.studio.objects_store import list_objects

GIVE = "give"
TAKE = "take"
ACTS = (GIVE, TAKE)
#: The one text of an entry of a give that finds nobody. It says nothing about a
#: person who is suspended, removed, invited, unknown or of another company.
NOBODY = "No active member and no team of your organization matches."
#: The same for a take. It never says if the person exists.
NO_ROLE_HERE = "Nobody who has a role in this list matches."
#: The words of a refused entry, by code. The ones of ``share_check`` speak of a share.
_WORDS = {
    "own_address": "The owner has every right in the app, so a role changes nothing.",
    "bad_people": "Each entry must be a name, an email address, a team or everyone.",
}


def _ask(raw: object, owner: str) -> share_check.Ask:
    """One entry. A team and everyone are subjects here. ``share_check`` reads the rest."""
    value = raw.strip() if _plain(raw, limit=MAX_SUBJECT_BYTES) and isinstance(raw, str) else ""
    if value != "org" and not value.startswith("group:"):
        return share_check._ask(raw, owner)
    try:
        return share_check.Ask(address=normalize_grant_subject(value))
    except ValueError:
        raise promotion.ShareRefused("bad_people", _WORDS["bad_people"]) from None


def _found(wanted: Sequence[share_check.Ask], known: dict[str, str | None],
           owner: str) -> list[list[str]]:
    """The subjects of *known* that each entry names, by the rule of ``share_check``."""
    folded = {s: share_check.words(name[:share_check.MAX_NAME_READ])
              for s, name in known.items() if name}
    crowd = folded.pop("org", frozenset())
    out = []
    for n, ask in enumerate(wanted, start=1):
        # "the company" alone is no word for everyone, and it can be a team.
        pool = {**folded, "org": crowd} if crowd and "everyone" in ask.words else folded
        out.append(share_check._placed(n, share_check._matches, ask, known, pool, owner))
    return out


async def _known(db: Any, act: str, stored: Mapping[str, Sequence[str]],
                 wanted: Sequence[share_check.Ask], teams: Mapping[str, str | None],
                 ) -> dict[str, str | None]:
    """The name of each subject that can match. The statements depend on the act and on
    the kind of the entries, and never on who the entries name."""
    held = {s for some in stored.values() for s in some}
    exact = [a.address for a in wanted if a.address is not None]
    only: list[str] | None = exact if len(exact) == len(wanted) else None
    if act == TAKE:
        only = sorted(held)
    rows = (await db.execute(text(share_check._MEMBERS_SQL), {"emails": only})).all()
    # A name with an address in it counts as no name (``audience._name``).
    people = {str(r.email): None if not r.name or "@" in r.name else str(r.name) for r in rows}
    named = {s: name if name and "@" not in name else s.removeprefix("group:")
             for s, name in teams.items()}
    all_names = {**people, **named, "org": audience.EVERYONE}
    return all_names if act == GIVE else {s: all_names.get(s) for s in held}


def _after(act: str, role: str, stored: Mapping[str, Sequence[str]], roles: Sequence[str],
           subjects: Sequence[str]) -> dict[str, list[str]]:
    """The whole map after the act, with no role that the version does not have."""
    out = {r: list(some) for r, some in stored.items() if r in roles}
    has = out.get(role, [])
    out[role] = ([*has, *(s for s in subjects if s not in has)] if act == GIVE
                 else [s for s in has if s not in subjects])
    return {r: some for r, some in out.items() if some}


def _kind(subject: str) -> str:
    return "person" if "@" in subject else "team" if subject != "org" else "everyone"


def _label(subject: str, known: Mapping[str, str | None],
           teams: Mapping[str, str | None]) -> dict[str, Any]:
    """The subject as a choice of a name shows it. The name is the one of ``reach``."""
    kind = _kind(subject)
    raw = known.get(subject) if kind == "person" else teams.get(subject)
    return {"subject": subject, "kind": kind, "name": audience.person_label(raw)}


def _hash(shown: Mapping[str, Any]) -> str:
    """The module docstring says what it covers. The order of the people is no part."""
    facts = {**shown, "people": sorted(shown["people"], key=lambda p: p["subject"])}
    raw = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


async def _reveals(db: Any, app: viewer.InstalledApp, role: str,
                   can: Mapping[str, Mapping[str, Any]]) -> dict[str, list[str]]:
    """The sensitive fields that *role* reads because its grant reveals them, by object.
    A grant can also name a field that is not sensitive, or that it hides. *can* is the
    entry of the role in ``role_facts.facts``."""
    named = {name: set(g.reveal) for name, some in app.access_of().items()
             for g in some or () if g.role == role and g.reveal}
    if not named:
        return {}
    out = {}
    for obj in await list_objects(db, app.id):
        shown = named.get(obj.name, set()) - set(can.get(obj.name, {}).get("unread", ()))
        if keys := sorted(f.key for f in obj.fields if f.level != NORMAL and f.key in shown):
            out[obj.name] = keys
    return out


async def _people(db: Any, subjects: Sequence[str], install: Install, role: str,
                  was: Mapping[str, Sequence[str]], after: Mapping[str, Sequence[str]],
                  reach: Mapping[str, Any], known: Mapping[str, str | None],
                  teams: Mapping[str, str | None], app: viewer.InstalledApp | None,
                  ) -> list[dict[str, Any]]:
    """One row for each subject that the act names. *app* is the app at the version of the
    install, or None when no role counts now: a pause."""
    emails = [s for s in subjects if "@" in s]
    await db.execute(text(_AUDIENCE_PLAN_SQL))
    groups = await read_groups_of(db, emails)
    await db.execute(text(AUDIENCE_PLAN_END_SQL))
    guests = {str(r.email) for r in (await db.execute(
        text(share_check._GUESTS_SQL), {"emails": emails})).all()}
    # The statement gives a row for the private install only.
    shared = {str(r.email) for r in (await db.execute(
        text(share_check._SHARED_SQL), {"install": install.id, "emails": emails})).all()}
    held = {r: list(some) for r, some in after.items()}
    # One read for all, and then one for each person: at most MAX_ASKED of them.
    rule = None if app is None or not emails else await viewer.copy_rule(db, app)
    out = []
    for s in subjects:
        person, active = "@" in s, reach[s].get("studio") is not None
        mine = groups.get(s, frozenset()) if person else frozenset({s})
        in_scope = (s in shared if install.scope_kind == "private"
                    else install.scope_kind == "org" or install.scope_subject in mine)
        out.append({
            **_label(s, known, teams),
            # The owner reads the name of a stored subject in the list already.
            "name": reach[s]["name"],
            "changes": (s in was.get(role, ())) != (s in after.get(role, ())),
            "guest": s in guests if person else None,
            "in_scope": in_scope if person and active else None,
            "core": (await viewer.core_app(db, app, s, rule)
                     if app is not None and person and active else None),
            # "@" is no address, so a team and everyone match by their subject alone.
            "roles": sorted(resolve.member_roles(held, s if person else "@", mine)),
            "roles_wide": [] if s == "org" else sorted(
                resolve.member_roles(held, "@", mine if person else ())),
            "reach": reach[s],
        })
    return out


async def card(db: Any, *, act: str, role: str, people: object, app_id: str, install: Install,
               scope: str, paused: bool, owner: str, org: str | None) -> dict[str, Any]:
    """What *act* of *role* does for *people* on *install*, or the refusal of the save.

    The caller found *install* and *paused* for the app *app_id* of *owner*, and *scope* is
    the scope as the wire names it. *org* is the org of the session. Only the flag of the
    roles reads it.

    ``role_map`` is the whole map after the act, and ``map_hash`` is the hash of the STORED
    map. ``can``, ``core``, ``changed`` and ``reach`` are the facts that the ``PUT`` of that
    map gives. ``reveals`` names the sensitive fields of each object that the role reads.
    ``reads_apps`` says if the installed version reads the records of another app.
    ``changes`` is false when the act changes no entry, so a card has nothing to say.

    Each row of ``people`` says if the act ``changes`` it. ``roles`` are the roles after the
    act, and ``roles_wide`` the part that a team or everyone gives too. ``guest`` is a person
    with the guest role alone. ``in_scope`` is true when the install is for the person: a
    share of the owner, a member of the team, or a member of the company. It is None for a
    person with no active account. ``core`` is true when no role changes a record for the
    person. It is None for a team, for everyone, for a person with no active account and while
    the APP is paused. With only the install paused it has a value, and the reason of ``reach``
    says the pause. ``reach`` says if the role counts now, and why not, also for a subject that
    the act takes out."""
    me = owner.strip().lower()
    try:
        wanted = share_check.asks(people, me, _ask)
        stored = await read_role_map(db, install_id=install.id)
        if stored is None:
            raise InstallNotFound("install_not_found", "No install has this id.")
        refuse_unknown_roles(stored.version, stored.roles, (role,))
        teams = await group_names(db)
        known = await _known(db, act, stored.role_map, wanted, teams)
        found = _found(wanted, known, me)
    except promotion.ShareRefused as exc:
        if exc.position is not None:
            exc.args = (_WORDS.get(exc.code, str(exc)),)
        raise
    sure = share_check._once(found) if all(len(one) == 1 for one in found) else []
    out: dict[str, Any] = {
        "package_id": app_id, "act": act, "role": role, "scope": scope,
        "scope_name": (audience.person_label(teams.get(install.scope_subject))
                       if install.scope_kind == "group" else None),
        "version": stored.version, "roles": list(stored.roles), "paused": paused,
        "map_hash": stored.map_hash,
        "dropped": [{"role": r, "count": len(stored.role_map[r])} for r in stored.gone],
        "asked": [
            {
                "position": n,
                "result": "none" if not one else "one" if len(one) == 1 else "many",
                "subjects": [_label(s, known, teams) for s in one[:share_check.MAX_MATCHES]],
                "subjects_more": max(0, len(one) - share_check.MAX_MATCHES),
                "message": (NOBODY if act == GIVE else NO_ROLE_HERE) if not one else None,
            }
            for n, one in enumerate(found, start=1)
        ],
    }
    if not sure:
        return {**out, "app_name": None, "role_map": None, "reveals": None, "reads_apps": None,
                "changes": False,
                "people": [], "roles_hash": None, **dict.fromkeys(role_facts.KEYS)}
    after = await checked_role_map(
        db, install_id=install.id, based_on=stored.map_hash,
        role_map=_after(act, role, stored.role_map, stored.roles, sure))
    # A taken subject is not in the new map, and the card says how the app reaches it. So
    # the ONE read of the facts names it too, and the answer then leaves it out.
    both = {**after.role_map, role: tuple(sorted({*after.role_map.get(role, ()), *sure}))}
    facts = await role_facts.facts(
        db, app_id=app_id, owner=me, org=org, found=replace(after, role_map=both))
    named = {s for some in after.role_map.values() for s in some}
    version = (None if after.version is None
               else await packages_store.get_version(db, me, app_id, after.version))
    app = None if version is None else viewer.version_app(app_id, version.version, version.manifest)
    out |= {
        "app_name": app.name if app is not None and app.name else None,
        "role_map": {r: list(some) for r, some in after.role_map.items()},
        "reveals": {} if app is None else await _reveals(db, app, role, facts["can"].get(role) or {}),
        "reads_apps": app is not None and bool(outside_reads(app.manifest).exports),
        "people": await _people(db, sure, install, role, stored.role_map, after.role_map,
                                facts["reach"], known, teams, None if paused else app),
    }
    shown = {k: out[k] for k in ("package_id", "act", "role", "scope", "scope_name", "version",
                                 "paused", "map_hash", "dropped", "app_name", "reveals", "reads_apps",
                                 "people")}
    return {**out, **facts,
            "reach": {s: one for s, one in facts["reach"].items() if s in named},
            "changes": any(p["changes"] for p in out["people"]),
            "roles_hash": _hash({**shown, "can": facts["can"].get(role), "core": facts["core"],
                                 "changed": facts["changed"]})}

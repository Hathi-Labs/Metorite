"""``GET /auth/me/assistant-profile/resolve-person`` — a name to a colleague (WS-63 PZ-5).

Spec: ``project-docs/specs/personalization.md`` §5.4. The orchestrator tool
``acb_skills.profile_tools.resolve_person`` calls this route as the run's
member. The route answers data, and the tool writes the text.

**This is not the graph resolver.** ``acb_graph.resolver.resolve_person``
resolves a Person ENTITY of the knowledge graph. ``/projects/assignees``,
``_resolve_assignee_name``, ``names_of`` and ``sources._people`` answer other
questions. PZ-5 replaces none of them, and none of them is reused here.

**Two tiers, in order** (§5.4, repair round 1 of 2026-10-24):

1. ``alias``: the member's own aliases, ``fold(alias) == fold(name)``. The
   member set them on purpose, so a hit here wins outright. Each hit's
   address must still be in the org (:func:`email_in_org`). An alias of a
   person who left drops, and the lookup falls through.
2. ``directory``: ``people`` (``status = 'active'``) and ``app_user``
   (``status = 'active'``) TOGETHER. Every plausible person counts: the
   preferred name, the name, the display name or the local part of the
   email equal to the input, or (for a one-word input) the first word of a
   name. One candidate acts. Two or more ask. "First rule wins" is gone:
   it let ``priya@`` hide Priya Sharma, so the assistant picked one Priya
   by guess (PZ-5 verify, P1).

An input with an ``@`` matches ``lower(email)`` exactly, in both tiers.
Two rows with one address are one person.

**The near tier (HRD-18a, ``chat_failure_modes.md`` F1).** When the
directory tier finds nobody, the same rows are scored with the ONE matcher,
``acb_common.name_match``. A name it calls near ("Sougata Maji" for
"Swagata") comes back with ``near: true``, nearest first. The tool then
asks the member to confirm it, even when it is the only one. An address
never matches nearly, and an alias never does.

**The People gate (owner decision, 2026-10-23).** Tiers 2 and 3 read the
directory, so they run only for a member who holds ``feature:people``. The
check is ``UserContext.has_permission``, the access intersect that
``require_feature`` reads. A member without it gets tier 1 only, and the
answer says ``directory: false``. The route then runs no ``people`` or
``app_user`` SELECT, apart from the address check of each alias hit.

**Folding.** The ladder has no ``unaccent``, so Python folds both sides:
NFKD, no combining mark, ``casefold``, one space. Each tier reads at most
:data:`DIRECTORY_CAP` rows of the bound tenant.

**Tenancy.** The member comes from ``get_current_user`` only. The tenant
comes from the bound session. Each SQL names the bound tenant beside RLS,
as ``people/core.py::has_login`` does, and an unbound GUC matches no row
(R5). The route takes no flag: the tool is the part behind
``ASSISTANT_PROFILE_ENABLED``.

**The name route (WS-FIND FIND-6b).** :func:`saved_names` and
:func:`members_named` give tier 1 and the members of the directory tier to
``GET /search/names``, through ``retrieval/sources.py``. They run the SQL of
this route and its rules, and add no second alias or member read.

Fences: ``tests/unit/test_resolve_person.py`` and
``tests/unit/test_resolve_person_r8.py`` (R8, the one-org read).
``tests/unit/test_resolve_name_tool.py`` and
``tests/unit/test_find_near_visibility_r8.py`` fence the two reads above.
"""

from __future__ import annotations

import asyncio
import logging
import unicodedata
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import name_match
from acb_common.assistant_profile import READ_SQL, stored_profile
from acb_common.db import TenantUnbound, current_tenant
from fastapi import Depends, HTTPException, Query
from gateway.db import tenant_session as _tenant_session
from gateway.routes.admin.me import me_router

logger = logging.getLogger(__name__)

#: The shortest and the longest name, after the white space collapses.
NAME_MIN = 2
NAME_MAX = 80
#: The most rows that one directory tier reads.
DIRECTORY_CAP = 2000
#: The most matches that one answer carries. ``total`` counts them all.
MATCHES_MAX = 5
#: The feature that opens the directory tiers.
PEOPLE_FEATURE = "feature:people"
#: The feature that opens the mail tier (CT-1).
EMAIL_FEATURE = "feature:email"

#: The bound tenant, as ``people/core.py::has_login`` writes it. ``NULLIF``
#: fails closed: an unbound GUC matches no row.
_BOUND = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: Is the address a person or a member of the bound org, who has not left?
#: A person who left is ``alumni``. A member who left is ``suspended`` or
#: ``removed``. One statement, two tables.
EMAIL_IN_ORG_SQL = (
    "SELECT 1 WHERE EXISTS ("
    "SELECT 1 FROM people WHERE lower(email) = :email "
    f"AND organization_id = {_BOUND} "
    "AND COALESCE(status, 'active') <> 'alumni') "
    "OR EXISTS ("
    "SELECT 1 FROM app_user WHERE lower(email) = :email "
    f"AND organization_id = {_BOUND} "
    "AND status IN ('active', 'invited'))"
)

#: Tier 2: the active people of the bound org who have an address.
PEOPLE_SQL = (
    "SELECT name, preferred_name, email FROM people "
    f"WHERE organization_id = {_BOUND} AND status = 'active' "
    "AND email IS NOT NULL AND email <> '' "
    "ORDER BY lower(email) LIMIT :cap"
)

#: Tier 3: the active members of the bound org who have a display name.
MEMBERS_SQL = (
    "SELECT display_name, email FROM app_user "
    f"WHERE organization_id = {_BOUND} AND status = 'active' "
    "ORDER BY lower(email) LIMIT :cap"
)


def fold(value: Any) -> str:
    """*value* for comparison: NFKD, no combining mark, casefold, one space."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.casefold().split())


def _is_email(value: str) -> bool:
    return "@" in value


def _first(value: str) -> str:
    """The folded first word of *value*, or ``""``. People say first names."""
    words = fold(value).split()
    return words[0] if words else ""


async def email_in_org(db: Any, email: str) -> bool:
    """True when *email* is a person or a member of the bound org.

    The one check of an alias address. The alias POST and PATCH call it, and
    tier 1 calls it for each hit. It answers yes or no, and no directory
    data. It needs no feature, because the address comes from the member.
    They typed it, or they approved it on a card that showed it. That card
    can show an address that a colleague lookup gave (WS-63 PZ-32, behind
    ``ASSISTANT_PROFILE_CARD_WRITES_ORGS``), and the lookup reads the
    directory only with ``feature:people``.
    """
    from sqlalchemy import text

    address = (email or "").strip().lower()
    if not address:
        return False
    row = (await db.execute(text(EMAIL_IN_ORG_SQL), {"email": address})).first()
    return row is not None


def _one_each(pairs: list[tuple[str, str]]) -> list[dict[str, str]]:
    """``(name, email)`` pairs, one per lower-case address, in a fixed order."""
    seen: dict[str, dict[str, str]] = {}
    for name, email in pairs:
        key = email.strip().lower()
        if key and key not in seen:
            seen[key] = {"name": name, "email": email.strip()}
    return sorted(seen.values(), key=lambda m: (fold(m["name"]), m["email"].lower()))


async def _alias_tier(db: Any, uid: str, org: str, wanted: str,
                      address: str) -> list[dict[str, str]]:
    from sqlalchemy import text

    row = (await db.execute(text(READ_SQL), {"org": org, "m": uid})).first()
    aliases = stored_profile(row[0] if row is not None else None)["aliases"]
    if address:
        hits = [a for a in aliases if a["email"].strip().lower() == address]
    else:
        hits = [a for a in aliases if fold(a["alias"]) == wanted]
    found = _one_each([(a["alias"], a["email"]) for a in hits])
    # An alias of a person who left drops, so the lookup falls through.
    return [m for m in found if await email_in_org(db, m["email"])]


async def _directory_tier(db: Any, wanted: str,
                          address: str) -> tuple[list[dict[str, str]], str, bool]:
    """Every plausible person of the directory and the member list.

    Returns ``(matches, source, truncated)``. ``source`` is ``people`` when a
    directory row matched, else ``member``. ``truncated`` is true when a
    table held more than :data:`DIRECTORY_CAP` rows, so a person may be
    missing from the answer. The two tables are read together and deduped
    by address, so a person with a login is one person.
    """
    people, members, truncated = await _read_directory(db)
    found, source = _directory_matches(people, members, wanted, address)
    return found, source, truncated


async def _read_directory(
    db: Any,
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str]], bool]:
    """The active people ``(name, preferred_name, email)`` and the active
    members ``(display_name, email)`` of the bound org, and the cut flag."""
    from sqlalchemy import text

    people_rows = (await db.execute(text(PEOPLE_SQL), {"cap": DIRECTORY_CAP})).fetchall()
    member_rows = (await db.execute(text(MEMBERS_SQL), {"cap": DIRECTORY_CAP})).fetchall()
    truncated = DIRECTORY_CAP in (len(people_rows), len(member_rows))
    people = [(str(r.name or ""), str(r.preferred_name or ""), str(r.email)) for r in people_rows]
    members = [(str(r.display_name or ""), str(r.email)) for r in member_rows]
    return people, members, truncated


def _directory_matches(
    people: list[tuple[str, str, str]], members: list[tuple[str, str]],
    wanted: str, address: str,
) -> tuple[list[dict[str, str]], str]:
    """The rows whose name or address equals the input (the exact rule)."""
    one_word = " " not in wanted

    def names_match(*names: str) -> bool:
        if any(n and fold(n) == wanted for n in names):
            return True
        return one_word and wanted in {_first(n) for n in names if n}

    if address:
        from_people = [(p or n or e, e) for n, p, e in people if e.strip().lower() == address]
        from_members = [(d or e, e) for d, e in members if e.strip().lower() == address]
    else:
        from_people = [(p or n or e, e) for n, p, e in people
                       if names_match(p, n) or fold(e.split("@", 1)[0]) == wanted]
        from_members = [(d or e, e) for d, e in members
                        if (d and names_match(d)) or fold(e.split("@", 1)[0]) == wanted]
    found = _one_each(from_people + from_members)
    source = "people" if from_people else "member"
    return found, source


def _near_tier(people: list[tuple[str, str, str]], members: list[tuple[str, str]],
               raw: str) -> tuple[list[dict[str, str]], str]:
    """The names of the directory rows that ``name_match`` calls near *raw*.

    Each row scores by its best name: the preferred name, the name, the
    display name or the local part of the address. Nearest first, then by
    name. One address is one person, at its best score. ``source`` is
    ``people`` when a People row is near, else ``member``.
    """
    best: dict[str, tuple[float, str, str, str]] = {}

    def offer(names: tuple[str, ...], shown: str, email: str, kind: str) -> None:
        score = max(name_match.name_score(raw, n) for n in names if n)
        key = email.strip().lower()
        if score >= name_match.NEAR_SCORE and key and (
                key not in best or score > best[key][0]):
            best[key] = (score, shown, email.strip(), kind)

    for name, preferred, email in people:
        offer((preferred, name, email.split("@", 1)[0]), preferred or name or email,
              email, "people")
    for display, email in members:
        offer((display, email.split("@", 1)[0]), display or email, email, "member")
    ranked = sorted(best.values(), key=lambda b: (-b[0], fold(b[1]), b[2].lower()))
    source = "people" if any(b[3] == "people" for b in ranked) else "member"
    return [{"name": b[1], "email": b[2]} for b in ranked], source


# ── The reads of ``GET /search/names`` (WS-FIND FIND-6b) ────────────────────
# ``gateway/retrieval/sources.py`` calls these two, so ``resolve_name`` reads
# the aliases and the members with the SQL and the rules of this route. Each
# opens its own session in the bound tenant. Spec: ``find_engine.md`` §5.2.


async def saved_names(user: UserContext, name: str) -> list[dict[str, str]]:
    """Tier 1 of this route for *name*: the member's own aliases whose fold
    equals the fold of *name*, ``[{name, email}]``. :func:`_alias_tier` reads
    them, and an alias of a person who left drops (:func:`email_in_org`).
    No feature, as tier 1 needs none. The member and the tenant come from the
    session. An unbound tenant raises, so the caller names the read failed."""
    uid = getattr(user, "email", None) or ""
    org = current_tenant()
    wanted = fold(name)
    if not uid or not org:
        raise HTTPException(status_code=503, detail="unavailable") from TenantUnbound(
            "no tenant bound")
    if not wanted:
        return []
    async with _tenant_session() as db:
        return await _alias_tier(db, uid, org, wanted, "")


async def members_named(user: UserContext, word: str,
                        k: int) -> tuple[list[dict[str, str]], bool]:
    """The active members of the bound org whose display name or local part
    holds *word*: :data:`MEMBERS_SQL`, the read of the directory tier.

    At most *k* ``{name, email}``, and True when more may match: more than
    *k* held the word, or the table gave :data:`DIRECTORY_CAP` rows. Only a
    member who holds ``feature:people`` reads them, as in this route. The
    caller tests the whole name, so this holds one word only."""
    from sqlalchemy import text

    wanted = fold(word)
    if not wanted or not user.has_permission(PEOPLE_FEATURE):
        return [], False
    async with _tenant_session() as db:
        rows = (await db.execute(text(MEMBERS_SQL), {"cap": DIRECTORY_CAP})).fetchall()
    found = [{"name": str(r.display_name or ""), "email": str(r.email)} for r in rows
             if wanted in fold(r.display_name) or wanted in fold(str(r.email).split("@", 1)[0])]
    return found[:k], len(found) > k or len(rows) >= DIRECTORY_CAP


def _name(value: str) -> str:
    """The name, with its white space collapsed. 422 when it is out of range."""
    out = " ".join(str(value or "").split())
    if not NAME_MIN <= len(out) <= NAME_MAX:
        raise HTTPException(status_code=422,
                            detail=f"Give a name of {NAME_MIN} to {NAME_MAX} characters.")
    return out


@me_router.get("/me/assistant-profile/resolve-person",
               summary="Resolve a name to a colleague for the assistant (PZ-5)")
async def resolve_person_for_assistant(
    name: str = Query(default=""),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The first tier with a match, its matches (at most five) and the count.

    ``{"source": "alias"|"people"|"member"|None, "matches": [{name, email}],
    "total": n, "directory": bool, "truncated": bool, "near": bool}``.
    ``directory`` is false when the member lacks ``feature:people``, so only
    the aliases were searched. ``near`` is true when no name equals the input
    and the matches are near spellings (HRD-18a), nearest first. ``mail`` is
    true when the directory found nobody and the matches are people of the
    member's own mail (CT-1): near spellings, who are not members.
    ``mail_searched`` is true when the mail tier ran, so the answer names
    only the places that were searched. Both keys are absent when false.
    """
    uid = getattr(user, "email", None) or ""
    if not uid:
        raise HTTPException(status_code=401, detail="Authentication required")
    raw = _name(name)
    wanted = fold(raw)
    # An address compares in lower case on both sides, never casefolded:
    # casefold turns "Strauß@" into "strauss@" (PZ-5 verify, P3).
    address = raw.strip().lower() if _is_email(raw) else ""
    directory = user.has_permission(PEOPLE_FEATURE)
    org = current_tenant()
    if not org:
        raise HTTPException(status_code=503, detail="unavailable") from TenantUnbound(
            "no tenant bound")
    source: str | None = None
    found: list[dict[str, str]] = []
    truncated = False
    near = False
    mail = False
    mail_searched = False
    try:
        async with _tenant_session() as db:
            found = await _alias_tier(db, uid, org, wanted, address)
            if found:
                source = "alias"
            elif directory:
                people, members, truncated = await _read_directory(db)
                found, tier = _directory_matches(people, members, wanted, address)
                if not found and not address:
                    # HRD-18a: the same rows, scored by the one matcher.
                    # Up to 4,000 names: scored off the event loop.
                    found, tier = await asyncio.to_thread(_near_tier, people, members, raw)
                    near = bool(found)
                source = tier if found else None
            if not found and not address and user.has_permission(EMAIL_FEATURE):
                # CT-1: the directory found nobody. The member's own mail
                # may hold the person: the one reader of the suggest door.
                from gateway.routes.email.transport.contacts import mail_people

                mail_searched = True
                hits = await mail_people(db, uid, raw)
                # A mail hit that is a member or a person is no stranger:
                # it is dropped, because the directory missed its name only.
                found = [{"name": h.name or h.email, "email": h.email} for h in hits
                         if not await email_in_org(db, h.email)]
                if found:
                    source, near, mail = "mail", True, True
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("auth.assistant_profile.resolve_failed",
                       extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    out: dict[str, Any] = {
        "source": source, "matches": found[:MATCHES_MAX], "total": len(found),
        "directory": directory, "truncated": truncated, "near": near}
    if mail:
        out["mail"] = True
    if mail_searched:
        out["mail_searched"] = True
    return out

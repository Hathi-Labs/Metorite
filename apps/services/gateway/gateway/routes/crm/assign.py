"""CRM · who gets a new lead (CRX rung 10b, task 6195).

Spec: ``project-docs/specs/crm_complete.md`` §16 10b. Table:
``crm_lead_assign_rules``, and the column ``crm_leads.owner_reason``
(migration 760).

    GET  /crm/lead-assign?pipeline_id=   the rules of one lead list (a CRM admin)
    PUT  /crm/lead-assign                the rules of one lead list, in order (a CRM admin)

**The gates.** The CRM router, then ``flags.require_crm_lead_assign`` (404 off
``CRM_LEAD_ASSIGN_ORGS``), then ``admin:access:manage`` (403). Each route takes
``get_current_user``, and the org is the bound session, never a key of the
request (R5). FORCE RLS holds the table.

**A Mirror org.** Zoho owns the owner of each record there, and no lead is made
in Metorite. So a save is 409 ``mirror_mode_settings``, and a read still
answers. :func:`pick_owner` never runs for a Mirror org, because
``core.assert_writable`` refuses each new lead first.

**One list for each lead list.** ``pipeline_id`` NULL is the default lead list:
each lead with no pipeline. The rules run in order, and the first rule that fits
the lead and has an active member wins. A rule reads ``lead_source`` (the case
and the spaces do not count) or ``source`` (how the lead came in), or nothing
("the rest"). A rule gives the lead to one member, or to a list in turn.

**The one pick** (:func:`pick_owner`). ``records.create_record`` (a typed lead,
the chat, a mail lead) and the web form (``public_form._Owner``) call it for a
NEW lead only. So the rule never changes the owner of a lead that exists. The
import (``imports._make``) does NOT call it yet: the spec lists it as not built.
It returns None, and the caller keeps the owner of before, when:

* the org is off the flag (no SQL runs),
* the maker of the lead named an owner. The caller does not call it then, so
  the owner that a person set always wins,
* no rule fits, or no member of a rule that fits is active.

**A guest gets no lead.** A member who holds the role ``guest`` and no other
role is not a member of a rule: a save that names one is 422 ``not_a_member``,
and a pick skips one. The round robin of a web form does not check the role,
as before, so an org off the flag sees no change.

**The turn** moves under one lock. :func:`pick_owner` locks the row of the rule
(``FOR UPDATE``) and reads its cursor again before it moves it. Two leads at the
same moment wait for each other, so 9 leads go 3, 3 and 3. The lock holds to the
commit of the lead, and a lead that fails rolls the move back. A save locks the
rows of its list ``FOR UPDATE`` in the order ``(position, id)`` before its
DELETE. A pick locks the rows in that same order, so the two cannot deadlock. A member who is
not active is skipped, and the cursor goes past them. ``next_in_turn`` is the one
step of a turn: the round robin of a web form uses it too.

**Why** (:attr:`Pick.reason`): "Rule 1: source Expo". The pick stores it in
``crm_leads.owner_reason``, and the card and the chat show it beside the owner.
A later change of the owner clears it in ``core.update_row``
(``OWNER_REASON_CLEAR_SQL``), so each path clears it: a patch, the chat, a bulk
edit, an import and a merge.

Fence: ``tests/unit/test_crm_assign_r8.py`` (R8).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from acb_auth import UserContext, get_current_user, require_permission
from fastapi import Depends, HTTPException, Query
from gateway.routes.crm import flags
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import (
    SOURCES,
    _tenant_session,
    actor,
    current_tenant,
    refuse_in_mirror_mode,
    require_lead_pipeline,
    router,
)
from gateway.routes.crm.records import ACTIVE_MEMBER_RULE
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: The most rules of one lead list, and the most members of one turn.
RULES_MAX = 20
MEMBERS_MAX = 20
VALUE_MAX = 200
#: The fields that a rule can read.
FIELDS: tuple[str, ...] = ("lead_source", "source")
#: How a lead came in, in the words of a person (``core.SOURCES``).
SOURCE_WORDS: dict[str, str] = {
    "manual": "typed in", "import": "an import", "email": "mail", "agent": "the chat",
    "form": "a web form",
}

_GUARDS = [Depends(flags.require_crm_lead_assign), require_permission(ADMIN_PERMISSION)]
_MIRROR = "Your CRM shows a copy of Zoho, and Zoho gives each record its owner."

_LIST = ("organization_id = CAST(:org AS uuid) "
         "AND pipeline_id IS NOT DISTINCT FROM CAST(:p AS uuid)")
_RULES_SQL = (
    "SELECT id, position, match_field, match_value, kind, emails, turn "
    f"FROM crm_lead_assign_rules WHERE {_LIST} ORDER BY position, id"
)
#: The row of one turn, held to the commit. The cursor is read again under it.
_HOLD_SQL = (
    "SELECT emails, turn FROM crm_lead_assign_rules "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) FOR UPDATE"
)
_MOVE_SQL = (
    "UPDATE crm_lead_assign_rules SET turn = :t "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
#: A member who holds the role ``guest`` and no other role.
_GUEST_ONLY = (
    "EXISTS (SELECT 1 FROM user_role ur JOIN org_role r ON r.id = ur.role_id "
    "WHERE ur.user_id = u.id AND r.slug = 'guest') AND NOT EXISTS (SELECT 1 FROM "
    "user_role ur JOIN org_role r ON r.id = ur.role_id WHERE ur.user_id = u.id "
    "AND r.slug <> 'guest')"
)
#: The members that a rule may name and give a lead to: active, and no guest.
_ACTIVE_SQL = (
    "SELECT lower(email) AS email FROM app_user u "
    f"WHERE {ACTIVE_MEMBER_RULE} AND organization_id = CAST(:org AS uuid) "
    "AND lower(email) = ANY(CAST(:emails AS text[])) "
    f"AND NOT ({_GUEST_ONLY})"
)
#: A save of one list waits for another save of the same list.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"
#: The rows of one list, locked in the order that a pick locks them.
_SAVE_HOLD_SQL = _RULES_SQL + " FOR UPDATE"
_DELETE_SQL = f"DELETE FROM crm_lead_assign_rules WHERE {_LIST}"
_INSERT_SQL = (
    "INSERT INTO crm_lead_assign_rules (organization_id, id, pipeline_id, position, "
    "match_field, match_value, kind, emails, turn, created_by) VALUES (CAST(:org AS uuid), "
    "CAST(:id AS uuid), CAST(:p AS uuid), :pos, :field, :value, :kind, "
    "CAST(:emails AS text[]), :turn, :who)"
)


# ── The pick ────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Pick:
    """The owner that a rule gave a new lead, and why."""

    email: str
    reason: str


def next_in_turn(emails: Sequence[str], cursor: int, live: set[str]) -> int | None:
    """The index of the next active member of a turn, from *cursor* on, or None
    when no member of it is active. The one step of a round robin."""
    count = len(emails)
    for step in range(count):
        index = (cursor + step) % count
        if emails[index] in live:
            return index
    return None


def _fold(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def _fits(field: str | None, value: str | None, lead: Mapping[str, Any]) -> bool:
    if field is None:
        return True
    if field == "source":
        return str(lead.get("source") or "manual") == value
    return bool(_fold(lead.get(field))) and _fold(lead.get(field)) == _fold(value)


def reason_of(number: int, field: str | None, value: str | None, kind: str) -> str:
    """The words of why: "Rule 1: source Expo", "Rule 3: the rest, in turn"."""
    if field == "lead_source":
        what = f"source {value}"
    elif field == "source":
        what = f"came from {SOURCE_WORDS.get(str(value), str(value))}"
    else:
        what = "the rest"
    turn = ", in turn" if kind == "turn" else ""
    return f"Rule {number}: {what}{turn}"[:VALUE_MAX + 40]


async def _live(db: Any, org: str, emails: Sequence[str]) -> set[str]:
    rows = (await db.execute(text(_ACTIVE_SQL), {"org": org, "emails": list(emails)})).fetchall()
    return {str(r.email) for r in rows}


async def pick_owner(db: Any, org: str | None, *, pipeline_id: str | None,
                     lead: Mapping[str, Any]) -> Pick | None:
    """The owner of a NEW lead by the rules of its lead list, or None. See the
    module docstring. *db* is the session of the write, so the turn moves in its
    transaction. *lead* holds the values of the new lead."""
    if not org or not flags.lead_assign_allowed(org):
        return None
    params = {"org": str(org), "p": str(pipeline_id) if pipeline_id else None}
    rules = (await db.execute(text(_RULES_SQL), params)).fetchall()
    for number, rule in enumerate(rules, start=1):
        if not _fits(rule.match_field, rule.match_value, lead):
            continue
        why = reason_of(number, rule.match_field, rule.match_value, rule.kind)
        if rule.kind == "member":
            email = str(rule.emails[0])
            if email in await _live(db, str(org), [email]):
                return Pick(email, why)
            continue
        held = (await db.execute(text(_HOLD_SQL), {"org": str(org), "id": str(rule.id)})).first()
        if held is None:  # a save replaced the rule since the read
            continue
        emails = [str(e) for e in held.emails]
        index = next_in_turn(emails, int(held.turn) % len(emails), await _live(db, str(org), emails))
        if index is None:
            continue
        await db.execute(text(_MOVE_SQL), {"t": (index + 1) % len(emails), "org": str(org),
                                           "id": str(rule.id)})
        return Pick(emails[index], why)
    return None


# ── The wire ────────────────────────────────────────────────────────────────


class RuleIn(BaseModel):
    """One rule. ``id`` keeps the turn of a rule that stays."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    field: Literal["lead_source", "source"] | None = None
    value: str | None = Field(default=None, max_length=VALUE_MAX)
    kind: Literal["member", "turn"]
    emails: list[str] = Field(min_length=1, max_length=MEMBERS_MAX)


class RulesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: The lead pipeline, or None for the default lead list.
    pipeline_id: str | None = None
    rules: list[RuleIn] = Field(max_length=RULES_MAX)


class RuleOut(BaseModel):
    id: str
    field: str | None
    value: str | None
    kind: str
    emails: list[str]
    #: The member that the next lead of a turn goes to, if they are active.
    next: str | None = None
    #: The words of why, as a lead shows them.
    reason: str


class RulesOut(BaseModel):
    pipeline_id: str | None
    rules: list[RuleOut]


def _refused(code: str, message: str, status: int = 422) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _pipeline(raw: str | None) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return str(uuid.UUID(str(raw)))
    except ValueError:
        raise _refused("pipeline_invalid", "Give the id of a lead pipeline, or none.") from None


async def _read(db: Any, org: str, pipeline_id: str | None) -> RulesOut:
    rows = (await db.execute(text(_RULES_SQL), {"org": org, "p": pipeline_id})).fetchall()
    every = sorted({str(e) for r in rows for e in r.emails})
    live = await _live(db, org, every) if every else set()
    out: list[RuleOut] = []
    for number, r in enumerate(rows, start=1):
        emails = [str(e) for e in r.emails]
        index = next_in_turn(emails, int(r.turn) % len(emails), live)
        out.append(RuleOut(
            id=str(r.id), field=r.match_field, value=r.match_value, kind=r.kind,
            emails=emails, next=emails[index] if index is not None else None,
            reason=reason_of(number, r.match_field, r.match_value, r.kind)))
    return RulesOut(pipeline_id=pipeline_id, rules=out)


def _clean(body: RulesIn) -> list[RuleIn]:
    """The checks of a save that need no SQL."""
    rest = False
    clean: list[RuleIn] = []
    for number, rule in enumerate(body.rules, start=1):
        if rest:
            raise _refused("rule_after_rest", f"Rule {number} comes after a rule for the "
                           "rest, so it never runs. Move it up, or remove it.")
        value = " ".join(str(rule.value or "").split()) or None
        if (rule.field is None) != (value is None):
            raise _refused("rule_match", f"Rule {number} needs a field and a value, or neither.")
        if rule.field == "source" and value not in SOURCES:
            raise _refused("rule_match", f"Rule {number}: '{value}' is no way that a lead "
                           f"comes in. One of: {', '.join(SOURCES)}.")
        emails = [str(e).strip().lower() for e in rule.emails]
        if any(not e for e in emails) or len(set(emails)) != len(emails):
            raise _refused("rule_members", f"Rule {number} names a member twice, or names none.")
        if rule.kind == "member" and len(emails) != 1:
            raise _refused("rule_members", f"Rule {number} gives each lead to one member. "
                           "Name one, or pick 'in turn'.")
        rest = rule.field is None
        clean.append(rule.model_copy(update={"value": value, "emails": emails}))
    return clean


# ── The routes ──────────────────────────────────────────────────────────────


@router.get("/lead-assign", response_model=RulesOut, dependencies=_GUARDS)
async def get_lead_assign(
    pipeline_id: str | None = Query(None, max_length=64),
    user: UserContext = Depends(get_current_user),
) -> RulesOut:
    """The rules of one lead list, in order, with the next member of each turn."""
    org = current_tenant()
    wanted = _pipeline(pipeline_id)
    async with _tenant_session() as db:
        if wanted is not None:
            await require_lead_pipeline(db, wanted)
        return await _read(db, org, wanted)


@router.put("/lead-assign", response_model=RulesOut, dependencies=_GUARDS)
async def put_lead_assign(
    body: RulesIn, user: UserContext = Depends(get_current_user),
) -> RulesOut:
    """Replace the rules of one lead list. A rule that keeps its id, its kind
    and its members keeps its turn. No lead that exists changes."""
    org = current_tenant()
    wanted = _pipeline(body.pipeline_id)
    rules = _clean(body)
    async with _tenant_session() as db:
        await refuse_in_mirror_mode(db, "mirror_mode_settings", _MIRROR)
        if wanted is not None:
            await require_lead_pipeline(db, wanted)
        named = sorted({e for r in rules for e in r.emails})
        live = await _live(db, org, named) if named else set()
        gone = [e for e in named if e not in live]
        if gone:
            raise _refused("not_a_member", f"{', '.join(gone)} is not an active member of "
                           "your company, or is a guest. Pick another member.")
        await db.execute(text(_LOCK_SQL), {"key": f"crm.lead_assign:{org}:{wanted or 'default'}"})
        params = {"org": org, "p": wanted}
        old = {str(r.id): r for r in (await db.execute(text(_SAVE_HOLD_SQL), params)).fetchall()}
        await db.execute(text(_DELETE_SQL), params)
        for position, rule in enumerate(rules):
            kept = old.get(str(rule.id or ""))
            same = (kept is not None and kept.kind == rule.kind
                    and [str(e) for e in kept.emails] == rule.emails)
            await db.execute(text(_INSERT_SQL), {
                **params, "id": str(kept.id) if kept is not None else str(uuid.uuid4()),
                "pos": position, "field": rule.field, "value": rule.value, "kind": rule.kind,
                "emails": rule.emails, "turn": int(kept.turn) if same and kept else 0,
                "who": actor(user)})
        return await _read(db, org, wanted)


__all__ = [
    "FIELDS",
    "Pick",
    "next_in_turn",
    "pick_owner",
    "reason_of",
]

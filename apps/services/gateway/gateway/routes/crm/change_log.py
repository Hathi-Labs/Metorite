"""CRM · change history — the ONE log of a change of the CRM set-up (WS-CRM CRM-M1).

Spec: ``project-docs/specs/crm_conversational.md`` §8 CRM-M1 and §4 (D164).

    GET   /crm/change-history                     the changes, newest first
                                                  (?since, until, area, actor, entity,
                                                  change_set)
    POST  /crm/change-history/{change_id}/undo    undo one change
    POST  /crm/change-history/sets/{set_id}/undo  undo one change set (CRM-SET)

**The one seam.** :func:`log_change` is the ONE writer of ``crm_change_log``
(migration 341). Each logged config route calls it with the session of its
own write, so the row commits or rolls back with the change. It is NOT
``acb_audit.record``: that writes best-effort and outside the transaction,
and an Undo needs a log that holds only changes that happened. A route that
writes a logged area and makes no call here is a defect.
``tests/unit/test_crm_change_history.py`` lists each write route of this
package: logged, pending for PR 2, or out with a reason.

**The row.** Who made the change (the session's member, never the body),
when, through what (:data:`VIAS`), who approved it, the level of the trust
ladder (:data:`LADDER`), the area (:data:`AREAS`), the action, a one-line
summary, the value before and after, the CRM mode at that time, and whether
an Undo can reverse it. ``approved_by`` is the actor in CRM-M1. The approval
card of the ladder is CRM-M2.

**Who reads.** One predicate, :data:`_VISIBLE_SQL`. Row level security binds
the org, and each statement names the org too. An admin
(``admin:access:manage``) reads each row that is not private to another
member. A member who is not an admin reads only the rows of their own
changes. ``private_to`` makes a row private: a change of a private saved
view, or of the business rule of one member. An Undo row has the same
readers as the row it undoes (:func:`log_change`).

**Undo.** ``POST /crm/change-history/{id}/undo`` writes the stored "before"
through the SAME code path as the change. Each feature module registers the
function of its areas with :func:`undoes`, so this module imports none of
them. That function calls the module's own write helper with ``undoes=``,
and the helper logs a new row that names the row it undoes. Then
:func:`log_change` sets ``undone_by`` on the old row, once. The refusals are
409s with a plain reason: a change that cannot be undone, a change that is
undone already, a CRM mode that changed since, a thing that changed again
since, a thing that is gone, a stage that now holds records, and an old
name that another stage or lost reason holds now (``name_taken``). Who may
undo: the permission of the route of the change. An admin area needs an
admin, and a view or a rule keeps its own owner check.

**A change set** (CRM-SET SET-1a, ``crm_conversational.md`` §15.4, migration
783). One apply of a CRM setup (``setup.py``) writes many rows in one
transaction. Inside :func:`change_set`, :func:`log_change` gives each row the
same ``change_set_id``, and the time of each row is the clock of its INSERT, so
the rows of a set keep their order. ``POST /crm/change-history/sets/{id}/undo``
undoes each open row of the set, newest first, in one transaction, through
the Undo function of each area. One refusal undoes nothing, and the answer
names the row. It refuses a set that is undone (409 ``already_undone``), a set
whose first row is older than :data:`SET_UNDO_DAYS` (410 ``expired``), and a
set with a newer open row of one of its things (409 ``changed_since``). It
checks that before it undoes anything, because the Undo of a pipeline create
deletes a new stage that was renamed since. It needs ``CRM_SETUP_CHAT_ORGS``,
``CRM_PIPELINES_ORGS``, ``CRM_STAGE_EDIT_ORGS`` and an admin.

The organization comes from the bound tenant (R5, R11), never from the
request.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user, require_internal_auth, require_permission
from acb_common.brand import branded
from fastapi import Depends, HTTPException, Query, Request
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import (
    MAX_PAGE_SIZE,
    _tenant_session,
    actor,
    checked_uuid,
    current_tenant,
    from_jsonb,
    lock_pipeline_creates,
    router,
    wire,
)
from gateway.routes.crm.flags import require_crm_setup_chat, setup_chat_allowed
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

#: Through what a change came. CRM-M1 writes ``ui``, and the confirm of a
#: business rule writes ``chat`` or ``whatsapp``. The CHECK of migration 341
#: holds the same five words.
VIA_UI = "ui"
VIA_CHAT = "chat"
VIA_WHATSAPP = "whatsapp"
VIAS: tuple[str, ...] = (VIA_UI, VIA_CHAT, VIA_WHATSAPP, "ai_proposal", "system")

#: The actor of a change that our own staff made (task 5900). It is no address,
#: so no member has it. The company reads the name of the product instead.
STAFF_ACTOR = "operator"
#: The key of ``after`` that names the person. It is for us: :func:`_row_out`
#: is the one shape of a row on the wire, and it takes the key out.
STAFF_KEY = "staff"

#: The header in which an in-product agent names itself (``chat:crm-assistant``).
#: The Projects skill sends the same header (``routes/projects/core.ACTOR_VIA``).
ACTOR_VIA_HEADER = "X-Actor-Via"

#: A chat stamp: ``chat:`` and an agent name. An ``mcp:`` stamp is an outside
#: agent (branch 0 of ``acb_auth.deps``), and it never reads as ``chat``.
_CHAT_STAMP = re.compile(r"^chat:[a-z0-9][a-z0-9_.-]{0,58}$")

#: The trust ladder (D164, ``crm_conversational.md`` §4).
OWN = "own"
TEAM = "team"
COMPANY = "company"
ALWAYS_ASK = "always_ask"
LADDER: tuple[str, ...] = (OWN, TEAM, COMPANY, ALWAYS_ASK)

#: The three actions. A create has no before, a delete has no after.
CREATE = "create"
CHANGE = "change"
DELETE = "delete"
ACTIONS: tuple[str, ...] = (CREATE, CHANGE, DELETE)

#: Each area of a change → the name a person reads. CRM-M1 PR 2 adds the
#: field studio, the conversion map and the rest (spec §8 CRM-M1).
AREAS: dict[str, str] = {
    "access": "Access",
    "setup": "CRM setup",
    "record_names": "Record names",
    "deal_stage": "Deal stage",
    "lead_status": "Lead status",
    "lost_reason": "Lost reason",
    "pipeline": "Pipeline",
    "pipeline_stage": "Pipeline stage",
    "view": "Saved view",
    "rule": "Business rule",
    # Task 3971: the approve, dismiss and undo of a field map suggestion, and
    # the re-run of the AI analysis. No Undo of the history reverses them,
    # so their rows say ``reversible: false``. The suggestion has its own
    # undo route, and a started analysis cannot stop.
    "mapping_suggestion": "Field map suggestion",
    "analysis": "AI analysis",
    # CRM-M10-UX-7a (task 5670, FX-55): each write of a web form. A member
    # drafts a form, so the area is not in ADMIN_AREAS. No Undo reverses a
    # form change, so each row says ``reversible: false``. ``entity_id`` is
    # the form id, and ``GET /change-history?area=form&entity=<id>`` reads
    # the history of one form.
    "form": "Web form",
    # CRX-1a (task 2734): a module that the company makes. Only an admin makes
    # one. Nothing deletes a module yet, so no Undo reverses the row, and it
    # says ``reversible: false``. ``entity_id`` is the id of the module.
    "module": "Module",
    # CRX 2b (task 6056): a group of the values of a field. ``entity_id`` is the
    # id of the group. An Undo reverses each write of one.
    "value_group": "Value group",
    # CRX 6a (task 2735): an import of a file. ``entity_id`` is the id of the
    # import. Its Undo takes back the records that it made.
    "import": "Import",
    # CRX 6b (task 6131): a merge of two records. ``entity_id`` is the id of the row
    # in the Recycle bin. Its Undo gives both records back.
    "merge": "Merge",
    # CRX 6c (task 6130): one change of many records. ``entity_id`` is the id of
    # the run. Its Undo puts the old values back.
    "bulk_edit": "Bulk edit",
    # CRX 9c (task 6151): one target of a month or a quarter. ``entity_id`` is the
    # id of the target. Its Undo reverses each write, and only an admin reads it.
    "target": "Target",
    # CRX 6e (task 6132): the rename and the delete of a tag. ``entity_id`` is the
    # id of the tag. The Undo puts an old name back, and a delete has none.
    "tag": "Tag",
    # CRM-SET SET-1c (task 6267): a custom field that the field studio or a CRM
    # setup made. ``entity_id`` is the id of the definition. Its Undo deletes the
    # definition while no record holds a value in it (``field_studio.py``).
    "field": "Field",
    # CRX 10j-4 (task 7564): a quote template. ``entity_id`` is its id. No Undo reverses a
    # write of one, so each row says ``reversible: false``, and no row holds its texts.
    "quote_template": "Quote template",
    # CRX 10k-1 (task 7581): a price list, and each price in it. ``entity_id`` is the id of
    # the list. No Undo reverses a write, because a quote can have the price already.
    "price_list": "Price list",
}

#: The areas whose routes need ``admin:access:manage``. Their Undo needs it too.
ADMIN_AREAS: frozenset[str] = frozenset({
    "access", "setup", "record_names", "deal_stage", "lead_status",
    "lost_reason", "pipeline", "pipeline_stage", "mapping_suggestion", "analysis",
    "module", "value_group", "import", "merge", "bulk_edit", "tag", "target",
    "field", "quote_template", "price_list",
})

#: The longest summary. The CHECK of migration 341 holds the same number.
SUMMARY_MAX = 500

#: The largest ``before`` or ``after`` that :func:`bounded` keeps, in bytes of
#: UTF-8 JSON. The CHECK of migration 341 refuses a value over 65536 bytes,
#: so this leaves room for the spaces of the ``jsonb`` text form.
VALUE_MAX_BYTES = 60 * 1024

#: The days in which one Undo reverses a change set (CRM-SET §15.1). The set
#: Undo answers 410 ``expired`` after them.
SET_UNDO_DAYS = 7

#: The change set of the rows that this context writes, or None (CRM-SET).
#: Only :func:`change_set` sets it, and only :func:`log_change` reads it.
_CHANGE_SET: ContextVar[str | None] = ContextVar("crm_change_set", default=None)


@contextmanager
def change_set() -> Iterator[str]:
    """Each row that :func:`log_change` writes inside this block gets one new
    ``change_set_id``. Yields the id. The block ends the set, also on a raise.

    The server makes the id, and a request never names it (R11)."""
    set_id = str(uuid.uuid4())
    token = _CHANGE_SET.set(set_id)
    try:
        yield set_id
    finally:
        _CHANGE_SET.reset(token)


def undo_clock() -> datetime:
    """Now, for the time limit of a set Undo. A test replaces it, because the
    guard of migration 341 refuses each change of ``at``."""
    return datetime.now(UTC)


def _json_bytes(values: dict[str, Any] | None) -> int:
    if values is None:
        return 0
    return len(json.dumps(plain(values), ensure_ascii=False).encode("utf-8"))


def bounded(
    before: dict[str, Any] | None, after: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """*before* and *after*, or ``{"changed_keys": [...]}`` in place of each
    one that is not None, when either passes :data:`VALUE_MAX_BYTES`.

    A write that calls it never fails on the size CHECK of migration 341
    (CRM-M10-UX-7a). The keys are the keys of both values, in order. Opt
    in: :func:`log_change` does not call it, so an area keeps its values
    unless its route asks."""
    if max(_json_bytes(before), _json_bytes(after)) <= VALUE_MAX_BYTES:
        return before, after
    keys: list[str] = []
    for key in (*(after or {}), *(before or {})):
        if str(key) not in keys:
            keys.append(str(key))
    short = {"changed_keys": keys}
    return (dict(short) if before is not None else None,
            dict(short) if after is not None else None)


@dataclass(frozen=True)
class Change:
    """One change, as a write helper describes it to :func:`log_change`."""

    area: str
    action: str
    summary: str
    ladder: str
    entity_id: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    #: False for a change that no Undo can reverse (a change of the mode).
    reversible: bool = True
    #: The one member who may read the row, or None.
    private_to: str | None = None


@dataclass(frozen=True)
class Logged:
    """One row of ``crm_change_log``, as an Undo function reads it."""

    id: str
    area: str
    action: str
    entity_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    mode: str | None
    actor_email: str
    private_to: str | None


#: What an Undo function returns: None, or work to run after the commit.
AfterCommit = Callable[[], Awaitable[None]]
UndoFn = Callable[[Any, UserContext, Logged], Awaitable[AfterCommit | None]]

_UNDO: dict[str, UndoFn] = {}
#: The areas whose Undo function checks the mode itself.
_ANY_MODE: set[str] = set()


def undoes(*areas: str, any_mode: bool = False) -> Callable[[UndoFn], UndoFn]:
    """Register the Undo function of *areas*. One function for each area. *any_mode*:
    the function checks the CRM mode, so a mode that changed since is no refusal."""
    def register(fn: UndoFn) -> UndoFn:
        for area in areas:
            if area not in AREAS:
                raise ValueError(f"unknown change area {area!r}")
            if area in _UNDO:
                raise ValueError(f"the area {area!r} has an Undo already")
            _UNDO[area] = fn
            if any_mode:
                _ANY_MODE.add(area)
        return fn
    return register


def undo_areas() -> frozenset[str]:
    """The areas with an Undo function. The fence reads it."""
    return frozenset(_UNDO)


#: An area behind a flag → the one check of that flag. Off the flag, the area is
#: unknown to the read and its rows have no Undo, as before the area shipped.
#: ``targets.py`` registers ``target`` (CRX 9c), and ``quote_templates.py`` and
#: ``price_lists.py`` their own areas. The tags, the value groups and
#: the merge do not register yet.
_GATES: dict[str, Callable[[str | None], bool]] = {}


def gated(area: str, allowed: Callable[[str | None], bool]) -> None:
    """Register the flag check of *area*. One check for each area."""
    if area not in AREAS or area in _GATES:
        raise ValueError(f"cannot gate the change area {area!r}")
    _GATES[area] = allowed


def area_on(area: str, org: str | None) -> bool:
    """True when *area* has no flag, or when its flag holds *org*."""
    gate = _GATES.get(area)
    return gate is None or bool(gate(org))


def plain(values: dict[str, Any] | None) -> dict[str, Any] | None:
    """*values* with each value in its JSON form (UUIDs and instants as text)."""
    if values is None:
        return None

    def one(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(k): one(v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [one(v) for v in value]
        return wire(value)

    return {str(k): one(v) for k, v in values.items()}


def diff(
    before: dict[str, Any], after: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The keys whose value differs, as (before, after). Both empty: no change."""
    old, new = plain(before) or {}, plain(after) or {}
    keys = [k for k in new if old.get(k) != new.get(k)]
    return {k: old.get(k) for k in keys}, {k: new.get(k) for k in keys}


def quoted(value: Any, limit: int = 80) -> str:
    """A name inside a summary: one line, cut at *limit* characters."""
    one_line = " ".join(str(value if value is not None else "").split())
    if len(one_line) > limit:
        one_line = one_line[: limit - 1].rstrip() + "…"
    return f'"{one_line}"'


def _email(value: str | None) -> str | None:
    folded = (value or "").strip().lower()
    return folded or None


async def via_of(request: Request | None) -> str:
    """``chat`` when an in-product agent made this request, else ``ui``.

    A direct call of a route function, as a hermetic test makes, passes no
    request, and it logs ``ui`` (task 3971).

    The server decides it, and the body never does (WS-CRM CRM-M3a). Two
    facts must both hold:

    1. The request sends ONE ``X-Actor-Via`` header with a ``chat:`` stamp.
       The CRM assistant sends ``chat:crm-assistant`` on each call.
    2. Its ``Authorization`` is the internal bearer. Only an in-platform
       caller holds it: the agent runtime and the BFF. The BFF builds its
       upstream headers from ``gatewayHeaders()`` alone and forwards no
       header of the browser (``app/api/crm/[...path]/route.ts``). So a
       browser cannot put the stamp on a request that reaches the gateway.

    Each other request is ``ui``: no stamp, two stamps, a stamp of another
    shape, or a stamp with no internal bearer. A box with no internal token
    is a dev box, where ``get_current_user`` trusts a bare ``X-User-Email``
    too, so this check is never weaker than the identity of the row.
    Fence: ``tests/unit/test_crm_pipelines_native.py``.
    """
    if request is None:
        return VIA_UI
    stamps = request.headers.getlist(ACTOR_VIA_HEADER)
    if len(stamps) != 1 or not _CHAT_STAMP.fullmatch(stamps[0].strip().lower()):
        return VIA_UI
    authorization = request.headers.get("authorization") or ""
    if not authorization.startswith("Bearer ") or not authorization[7:].strip():
        return VIA_UI
    try:
        await require_internal_auth(authorization)
    except HTTPException:
        return VIA_UI
    return VIA_CHAT


#: The mode of the bound org. The text of ``core.is_mirror_mode``.
_MODE_SQL = (
    "SELECT mode FROM crm_settings WHERE organization_id = CAST(:organization_id AS uuid)"
)


def _bound_org() -> str | None:
    """The bound tenant. None makes each statement fail closed: no row reads,
    and the INSERT meets the NOT NULL of ``organization_id``."""
    org = current_tenant()
    return str(org) if org else None


async def current_mode(db: Any) -> str | None:
    """The CRM mode of the bound org: ``native``, ``mirror`` or None."""
    row = (await db.execute(
        text(_MODE_SQL), {"organization_id": _bound_org()},
    )).first()
    mode = getattr(row, "mode", None) if row is not None else None
    return mode if mode in ("native", "mirror") else None


#: CRM-SET: a row of a change set takes the clock of its INSERT as its time,
#: and each other row takes the start of its transaction, as before. ``now()``
#: is one value for a whole transaction, so the rows of one set would have one
#: time and no order. ``clock_timestamp()`` keeps the order, and the set Undo
#: goes newest first by it.
_INSERT_SQL = (
    "INSERT INTO crm_change_log (organization_id, at, actor_email, via, approved_by, "
    "ladder_level, area, action, entity_id, summary, before, after, mode, "
    "reversible, private_to, undoes_id, change_set_id) VALUES ("
    "CAST(:organization_id AS uuid), "
    "CASE WHEN CAST(:change_set_id AS uuid) IS NULL THEN now() ELSE clock_timestamp() END, "
    ":actor_email, :via, :approved_by, :ladder_level, :area, :action, :entity_id, "
    ":summary, CAST(:before AS jsonb), CAST(:after AS jsonb), :mode, :reversible, "
    ":private_to, CAST(:undoes_id AS uuid), CAST(:change_set_id AS uuid)) RETURNING id"
)

#: The readers of the row that an Undo undoes. The Undo route holds that row
#: FOR UPDATE already, in the same transaction.
_UNDONE_READERS_SQL = (
    "SELECT private_to FROM crm_change_log "
    "WHERE organization_id = CAST(:organization_id AS uuid) AND id = CAST(:id AS uuid)"
)

#: The old row gets the id of its Undo, once. No row back: undone already.
_MARK_UNDONE_SQL = (
    "UPDATE crm_change_log SET undone_by = CAST(:undone_by AS uuid) "
    "WHERE organization_id = CAST(:organization_id AS uuid) "
    "AND id = CAST(:id AS uuid) AND undone_by IS NULL RETURNING id"
)


async def log_change(
    db: Any, user: Any, change: Change, *, via: str = VIA_UI,
    undoes: str | None = None,
) -> str:
    """Write one row in the transaction of *db*. Returns its id.

    THE writer of ``crm_change_log``. The caller holds the session of the
    change itself, so a change that rolls back takes its row with it. The
    actor is the session's member. ``undoes`` names the row that this
    change undoes: the new row then cannot be undone, and the old row gets
    ``undone_by``. A second Undo of one row is a 409.

    **An Undo row has the same readers as the row it undoes** (fix round
    2). With ``undoes``, the new row takes the ``private_to`` of the undone
    row, and the value of the caller is ignored. So a row and its Undo live
    and die together: the member purge (``crm_private_changes``) deletes
    both or neither, and its count matches the rows that go. A view can
    change between shared and private between the two rows, so the state of
    the thing now is not the rule.
    """
    if change.area not in AREAS:
        raise ValueError(f"unknown change area {change.area!r}")
    if change.action not in ACTIONS or change.ladder not in LADDER or via not in VIAS:
        raise ValueError("unknown change action, ladder level or via")
    summary = " ".join(change.summary.split())
    if len(summary) > SUMMARY_MAX:
        summary = summary[: SUMMARY_MAX - 1].rstrip() + "…"
    who = _email(actor(user)) or "anonymous"
    org = _bound_org()
    before, after = plain(change.before), plain(change.after)
    private_to = _email(change.private_to)
    if undoes is not None:
        undone = (await db.execute(text(_UNDONE_READERS_SQL), {
            "organization_id": org, "id": undoes,
        })).first()
        if undone is None:
            raise _refuse(404, "no_change", "There is no such change.")
        private_to = _email(undone.private_to)
    row = (await db.execute(text(_INSERT_SQL), {
        "organization_id": org,
        "actor_email": who,
        "via": via,
        # CRM-M1: the actor approves their own change. CRM-M2 adds the card.
        "approved_by": who,
        "ladder_level": change.ladder,
        "area": change.area,
        "action": change.action,
        "entity_id": change.entity_id,
        "summary": summary,
        "before": json.dumps(before) if before is not None else None,
        "after": json.dumps(after) if after is not None else None,
        "mode": await current_mode(db),
        "reversible": bool(change.reversible and undoes is None),
        "private_to": private_to,
        "undoes_id": undoes,
        # CRM-SET: the set of this context, or NULL. An Undo row is in no set.
        "change_set_id": _CHANGE_SET.get() if undoes is None else None,
    })).first()
    new_id = str(row.id)
    if undoes is not None:
        marked = (await db.execute(text(_MARK_UNDONE_SQL), {
            "organization_id": org, "undone_by": new_id, "id": undoes,
        })).first()
        if marked is None:
            raise _refuse(409, "already_undone", "This change is undone already.")
    return new_id


#: The newest row of one thing, area and action that no Undo reached yet.
_OPEN_CHANGE_SQL = (
    "SELECT id FROM crm_change_log WHERE organization_id = CAST(:organization_id AS uuid) "
    "AND area = :area AND action = :action AND entity_id = :entity_id "
    "AND undone_by IS NULL AND undoes_id IS NULL ORDER BY at DESC, id DESC LIMIT 1"
)


async def open_change(db: Any, area: str, action: str, entity_id: str) -> str | None:
    """The id of the newest row of *entity_id* in *area* with *action* that
    no Undo reached, or None. A change that removes the thing of that row
    passes it as ``undoes``, so the row offers no Undo of a thing that is
    gone (CRM-M3a: the Undo of a pipeline removes the stages it made)."""
    row = (await db.execute(text(_OPEN_CHANGE_SQL), {
        "organization_id": _bound_org(), "area": area, "action": action,
        "entity_id": entity_id,
    })).first()
    return str(row.id) if row is not None else None


# ── Refusals ────────────────────────────────────────────────────────────────


def _refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def gone(area: str) -> HTTPException:
    """The thing of a change is gone, so no Undo can reach it."""
    noun = AREAS.get(area, "item").lower()
    return _refuse(409, "gone", f"The {noun} is gone, so this change cannot be undone.")


def changed_since() -> HTTPException:
    """The thing changed again after this change."""
    return _refuse(
        409, "changed_since",
        "This changed again after this change. Undo the newer change first.",
    )


def in_use(message: str) -> HTTPException:
    """A thing that the Undo would remove now holds records."""
    return _refuse(409, "in_use", message)


def name_taken(noun: str, name: Any) -> HTTPException:
    """The old name of an Undo is the name of another row now (fix round 2).

    The names of the stages, the lead statuses and the lost reasons are
    unique in an org (migration 241). Without this, the Undo of a rename to
    a name that is taken again is a driver error and a 500."""
    return _refuse(409, "name_taken", (
        f"Another {noun} is named {quoted(name)} now, so the old name cannot "
        f"come back. Rename that {noun} first, and then undo this change."
    ))


def same_values(current: dict[str, Any], expected: dict[str, Any] | None) -> bool:
    """True when each key of *expected* has that value in *current*."""
    now, want = plain(current) or {}, plain(expected) or {}
    return all(now.get(k) == v for k, v in want.items())


# ── The read ────────────────────────────────────────────────────────────────

#: The ONE predicate of who reads a row, inside the org of the session.
_VISIBLE_SQL = (
    "organization_id = CAST(:organization_id AS uuid) "
    "AND (private_to IS NULL OR private_to = :me) "
    "AND (CAST(:admin AS boolean) OR actor_email = :me)"
)

_COLUMNS = (
    "id, at, actor_email, via, approved_by, ladder_level, area, action, entity_id, "
    "summary, before, after, mode, reversible, private_to, undoes_id, undone_by, "
    "change_set_id"
)


class ChangeOut(BaseModel):
    id: str
    at: str
    #: The member who made the change, and their name in the directory.
    actor_email: str
    actor_name: str | None = None
    via: str
    approved_by: str | None = None
    ladder_level: str
    area: str
    #: The name of the area for a person ("Deal stage").
    area_label: str
    action: str
    entity_id: str | None = None
    summary: str
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    mode: str | None = None
    reversible: bool
    undoes_id: str | None = None
    undone_by: str | None = None
    #: CRM-SET: the change set of the row, or None for a row of one change.
    change_set_id: str | None = None
    #: The caller may undo it now: it is reversible, not undone, the mode is
    #: the same, and the caller holds the permission of its area.
    can_undo: bool = False


class ChangesOut(BaseModel):
    """The list shape of the CRM (``core.ListResponse``), with typed rows."""

    rows: list[ChangeOut]
    total: int


class UndoOut(BaseModel):
    #: The row of the Undo itself.
    change: ChangeOut
    #: The id of the row that it undid.
    undid: str


def _me(user: Any) -> str:
    me = _email(getattr(user, "email", None))
    if me is None or "@" not in me:
        raise HTTPException(status_code=403, detail="Forbidden: no member for this call.")
    return me


def _is_admin(user: Any) -> bool:
    return bool(user.has_permission(ADMIN_PERMISSION))


def _organization(user: Any) -> str:
    if not getattr(user, "organization_id", None):
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    return str(user.organization_id)


def _instant(name: str, value: str | None, *, end: bool) -> datetime | None:
    """An ISO date or date-time as an instant. A date is a day in UTC, and
    an ``until`` date takes the whole of that day. A bad value is a 422."""
    if value is None or not value.strip():
        return None
    raw = value.strip()
    try:
        if len(raw) == 10:
            day = date.fromisoformat(raw)
            start = datetime(day.year, day.month, day.day, tzinfo=UTC)
            return start + timedelta(days=1) if end else start
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=422, detail=(
            f"'{name}' is a date (YYYY-MM-DD) or a date and time in ISO 8601."
        )) from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _row_out(row: Any, names: dict[str, str], *, admin: bool, me: str,
             mode: str | None, org: str | None = None) -> ChangeOut:
    area = str(row.area)
    allowed = admin if area in ADMIN_AREAS else (str(row.actor_email) == me or admin)
    allowed = allowed and area_on(area, org)
    undone = row.undone_by is not None
    after = from_jsonb(row.after)
    who, name, approver = str(row.actor_email), names.get(str(row.actor_email)), row.approved_by
    if who == STAFF_ACTOR:
        who = name = approver = branded("Metorite")
        after = {k: v for k, v in (after or {}).items() if k != STAFF_KEY}
    return ChangeOut(
        id=str(row.id),
        at=(
            row.at.astimezone(UTC).isoformat() if isinstance(row.at, datetime)
            else str(row.at)
        ),
        actor_email=who,
        actor_name=name,
        via=str(row.via),
        approved_by=approver,
        ladder_level=str(row.ladder_level),
        area=area,
        area_label=AREAS.get(area, area),
        action=str(row.action),
        entity_id=row.entity_id,
        summary=str(row.summary),
        before=from_jsonb(row.before),
        after=after,
        mode=row.mode,
        reversible=bool(row.reversible),
        undoes_id=str(row.undoes_id) if row.undoes_id else None,
        undone_by=str(row.undone_by) if row.undone_by else None,
        change_set_id=(
            str(row.change_set_id) if getattr(row, "change_set_id", None) else None
        ),
        can_undo=bool(
            row.reversible and not undone
            and (row.mode == mode or row.area in _ANY_MODE)
            and area in _UNDO and allowed
        ),
    )


async def _names(db: Any, rows: list[Any]) -> dict[str, str]:
    from gateway.routes.people.core import names_of

    return await names_of(db, {str(r.actor_email) for r in rows})


@router.get("/change-history", response_model=ChangesOut)
async def list_changes(
    since: str | None = Query(None, description="From this date or instant."),
    until: str | None = Query(None, description="Up to this date or instant."),
    area: str | None = Query(None, description="One area of AREAS."),
    actor_email: str | None = Query(None, alias="actor", description="One member's email."),
    entity: str | None = Query(
        None, max_length=200, description="The id of one thing, as a row names it."),
    change_set: str | None = Query(
        None, max_length=64, description="CRM-SET: the id of one change set."),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
    user: UserContext = Depends(get_current_user),
) -> ChangesOut:
    """The changes of the CRM set-up that the caller may read, newest first.

    CRM-SET: ``change_set`` reads the rows of one change set. A set with no
    row that the caller may read is 404 ``no_change_set``: another org, an
    unknown id, and an org off ``CRM_SETUP_CHAT_ORGS`` answer the same."""
    org = _organization(user)
    me = _me(user)
    admin = _is_admin(user)
    clauses = [_VISIBLE_SQL]
    params: dict[str, Any] = {"organization_id": org, "me": me, "admin": admin}
    if change_set is not None:
        if not setup_chat_allowed(org):
            raise _refuse(404, "no_change_set", _NO_SET)
        clauses.append("change_set_id = CAST(:change_set AS uuid)")
        params["change_set"] = _set_uuid(change_set)
    start = _instant("since", since, end=False)
    stop = _instant("until", until, end=True)
    if start is not None:
        clauses.append("at >= :since")
        params["since"] = start
    if stop is not None:
        clauses.append("at < :until")
        params["until"] = stop
    if area is not None:
        if area not in AREAS or not area_on(area, org):
            raise HTTPException(status_code=422, detail=(
                f"Unknown area '{area}'. One of: {[a for a in AREAS if area_on(a, org)]}."
            ))
        clauses.append("area = :area")
        params["area"] = area
    if actor_email is not None and actor_email.strip():
        clauses.append("actor_email = :actor")
        params["actor"] = actor_email.strip().lower()
    if entity is not None and entity.strip():
        # CRM-M10-UX-7a: the rows of one thing, such as one form. The reader
        # rule of _VISIBLE_SQL still binds, so a member reads only their own.
        clauses.append("entity_id = :entity")
        params["entity"] = entity.strip()
    where = " AND ".join(clauses)
    async with _tenant_session() as db:
        total = int((await db.execute(
            text(f"SELECT count(*) FROM crm_change_log WHERE {where}"), params,
        )).scalar() or 0)
        rows = (await db.execute(
            text(
                f"SELECT {_COLUMNS} FROM crm_change_log WHERE {where} "
                "ORDER BY at DESC, id DESC LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": page_size, "offset": (page - 1) * page_size},
        )).fetchall()
        names = await _names(db, list(rows))
        mode = await current_mode(db)
    if change_set is not None and total == 0:
        raise _refuse(404, "no_change_set", _NO_SET)
    return ChangesOut(
        rows=[_row_out(r, names, admin=admin, me=me, mode=mode, org=org) for r in rows],
        total=total,
    )


# ── Undo ────────────────────────────────────────────────────────────────────

#: A deadlock (40P01), or a lock that was not free (55P03). Another write
#: held the same rows at the same moment.
_LOCK_STATES = frozenset({"40P01", "55P03"})

#: The words of an Undo that met another write: what happened, and what next.
UNDO_CONFLICT = (
    "Someone changed this at the same moment. Nothing was undone. Try Undo again."
)


def _sqlstates(exc: BaseException) -> set[str]:
    """The SQLSTATE codes along the chain of *exc*, from the fields of the
    driver, never the message text."""
    codes: set[str] = set()
    seen: BaseException | None = exc
    while seen is not None:
        code = getattr(seen, "sqlstate", None) or getattr(seen, "pgcode", None)
        if isinstance(code, str):
            codes.add(code)
        seen = getattr(seen, "orig", None) or seen.__cause__
    return codes


_LOAD_SQL = f"SELECT {_COLUMNS} FROM crm_change_log WHERE id = CAST(:id AS uuid) AND "


@router.post("/change-history/{change_id}/undo", response_model=UndoOut)
async def undo_change(
    change_id: str, user: UserContext = Depends(get_current_user),
) -> UndoOut:
    """Undo one change through the code path of the change. See the module doc."""
    org = _organization(user)
    me = _me(user)
    admin = _is_admin(user)
    wanted = checked_uuid(change_id, "change_id")
    params = {"id": wanted, "organization_id": org, "me": me, "admin": admin}
    after_commit: AfterCommit | None = None
    async with _tenant_session() as db:
        # CRM-M4a repair 3: the pipeline create lock FIRST, before the row
        # lock below. The Undo of a pipeline updates the row of each stage
        # that it removes, under this lock. An Undo of a stage that locked its
        # row first, and then waited on this lock, closed a cycle (40P01).
        await lock_pipeline_creates(db)
        # FOR UPDATE: a second Undo of the same row waits here, then reads
        # `undone_by` and gets its 409.
        row = (await db.execute(
            text(_LOAD_SQL + _VISIBLE_SQL + " FOR UPDATE"), params,
        )).first()
        if row is None or not area_on(str(row.area), org):
            # Off its flag, an area is not there. Its rows answer as an unknown
            # change, before any other refusal names them.
            raise _refuse(404, "no_change", "There is no such change.")
        if row.undone_by is not None:
            raise _refuse(409, "already_undone", "This change is undone already.")
        if not row.reversible:
            raise _refuse(409, "not_reversible", "This change cannot be undone.")
        if row.area not in _ANY_MODE and row.mode != await current_mode(db):
            raise _refuse(409, "mode_changed", (
                "The CRM setup changed after this change, so it cannot be undone now."
            ))
        handler = _UNDO.get(str(row.area))
        if handler is None:
            raise _refuse(409, "not_reversible", "This change cannot be undone.")
        if str(row.area) in ADMIN_AREAS and not admin:
            raise _refuse(403, "admin_only", "Only a CRM admin can undo this change.")
        try:
            after_commit = await handler(db, user, Logged(
                id=str(row.id), area=str(row.area), action=str(row.action),
                entity_id=row.entity_id, before=from_jsonb(row.before),
                after=from_jsonb(row.after), mode=row.mode,
                actor_email=str(row.actor_email), private_to=row.private_to,
            ))
        except DBAPIError as exc:
            if not _LOCK_STATES & _sqlstates(exc):
                raise
            # Postgres rolled the transaction back, so nothing was undone.
            raise _refuse(409, "undo_conflict", UNDO_CONFLICT) from exc
        # Read the new row back: an Undo that wrote no row is no Undo.
        undo = (await db.execute(
            text(
                f"SELECT {_COLUMNS} FROM crm_change_log WHERE "
                "organization_id = CAST(:organization_id AS uuid) "
                "AND undoes_id = CAST(:id AS uuid)"
            ),
            {"organization_id": org, "id": wanted},
        )).first()
        if undo is None:
            raise RuntimeError("an Undo function wrote no change row")
        names = await _names(db, [undo])
        mode = await current_mode(db)
        out = _row_out(undo, names, admin=admin, me=me, mode=mode, org=org)
    if after_commit is not None:
        await after_commit()
    return UndoOut(change=out, undid=wanted)


# ── The Undo of a change set (CRM-SET SET-1a) ───────────────────────────────

_NO_SET = "There is no such change set."


def _set_uuid(value: str) -> str:
    return checked_uuid(value, "change_set")


class SetUndoOut(BaseModel):
    #: The id of the change set.
    change_set_id: str
    #: The rows whose Undo function this Undo called.
    undone: int
    #: The other rows of the set: undone before this Undo, or reached by the
    #: Undo of another row of it, such as a stage that the Undo of its
    #: pipeline removed.
    skipped: int


#: The rows of one set, newest first, locked until the end of the Undo.
_SET_ROWS_SQL = (
    f"SELECT {_COLUMNS} FROM crm_change_log WHERE change_set_id = CAST(:set_id AS uuid) "
    f"AND {_VISIBLE_SQL} ORDER BY at DESC, id DESC FOR UPDATE"
)

#: The newest open row of one thing of the set that is not in the set and came
#: at or after the start of the set. An Undo row and a row that an Undo
#: reached are not open.
_NEWER_SQL = (
    "SELECT id, summary FROM crm_change_log "
    "WHERE organization_id = CAST(:organization_id AS uuid) "
    "AND change_set_id IS DISTINCT FROM CAST(:set_id AS uuid) "
    "AND entity_id = ANY(CAST(:entities AS text[])) "
    "AND undone_by IS NULL AND undoes_id IS NULL AND at >= :first "
    "ORDER BY at DESC, id DESC LIMIT 1"
)

#: The ``undone_by`` of one row now. The Undo of an earlier row of the set can
#: reach a later one: the Undo of a pipeline create removes the stages that it
#: made, and marks their rows.
_UNDONE_NOW_SQL = (
    "SELECT undone_by FROM crm_change_log "
    "WHERE organization_id = CAST(:organization_id AS uuid) AND id = CAST(:id AS uuid)"
)


def _as_instant(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _named(exc: HTTPException, row: Any) -> HTTPException:
    """*exc* with the row of the set that refused, so the answer names it."""
    detail = exc.detail if isinstance(exc.detail, dict) else {
        "code": "refused", "message": str(exc.detail)}
    return HTTPException(status_code=exc.status_code, detail={
        **detail, "change": {"id": str(row.id), "summary": str(row.summary)},
    })


def _logged(row: Any) -> Logged:
    return Logged(
        id=str(row.id), area=str(row.area), action=str(row.action),
        entity_id=row.entity_id, before=from_jsonb(row.before),
        after=from_jsonb(row.after), mode=row.mode,
        actor_email=str(row.actor_email), private_to=row.private_to,
    )


async def _set_rows(db: Any, set_id: str, org: str, me: str) -> list[Any]:
    """The rows of one set that the caller may read, newest first, locked. A
    row of an area off its flag counts as no row."""
    rows = (await db.execute(text(_SET_ROWS_SQL), {
        "set_id": set_id, "organization_id": org, "me": me, "admin": True,
    })).fetchall()
    if not rows or not all(area_on(str(r.area), org) for r in rows):
        raise _refuse(404, "no_change_set", _NO_SET)
    return list(rows)


async def _check_set(db: Any, set_id: str, org: str, rows: list[Any]) -> list[Any]:
    """The open rows of the set, newest first, or the refusal of the whole set.
    It reads only, so a refusal here changed nothing."""
    open_rows = [r for r in rows if r.undone_by is None]
    if not open_rows:
        raise _refuse(409, "already_undone", "This setup is undone already.")
    first = min(_as_instant(r.at) for r in rows)
    if undo_clock() - first > timedelta(days=SET_UNDO_DAYS):
        raise _refuse(410, "expired", (
            f"The Undo of this setup ended {SET_UNDO_DAYS} days after it was made. "
            "Change each part in CRM settings instead."
        ))
    entities = sorted({str(r.entity_id) for r in rows if r.entity_id})
    if entities:
        newer = (await db.execute(text(_NEWER_SQL), {
            "organization_id": org, "set_id": set_id, "entities": entities,
            "first": first,
        })).first()
        if newer is not None:
            raise HTTPException(status_code=409, detail={
                "code": "changed_since",
                "message": (
                    "A part of this setup changed after it was made. Undo the newer "
                    "change first, and then undo this setup."
                ),
                "change": {"id": str(newer.id), "summary": str(newer.summary)},
            })
    mode = await current_mode(db)
    for row in open_rows:
        if not row.reversible or str(row.area) not in _UNDO:
            raise _named(_refuse(409, "not_reversible", "This change cannot be undone."), row)
        if row.area not in _ANY_MODE and row.mode != mode:
            raise _named(_refuse(409, "mode_changed", (
                "The CRM setup changed after this change, so it cannot be undone now."
            )), row)
    return open_rows


async def _close_with_pipeline(db: Any, user: Any, row: Any) -> None:
    """Close a win chance row whose pipeline went with an earlier Undo: one
    row that undoes it and cannot be undone (review round 2). So the row
    offers no Undo, and a second set Undo answers 409 ``already_undone``."""
    await log_change(db, user, Change(
        area=str(row.area), action=DELETE,
        summary=" ".join(f"The win chance went with its pipeline: {row.summary}".split()),
        ladder=COMPANY, entity_id=row.entity_id,
        before=from_jsonb(row.after), reversible=False,
    ), undoes=str(row.id))


async def _pipeline_undone(db: Any, org: str, row: Any, made_by: dict[str, str]) -> bool:
    """True for a win chance row of the set whose pipeline the member undid
    alone, in Change history. The Undo of that pipeline removed the pipeline,
    so its win chances are gone with it, and the set Undo skips the row. Else
    the row answers 409 ``gone`` at each try, and blocks the set for good."""
    if str(row.area) != "pipeline_stage" or str(row.entity_id or "") not in made_by:
        return False
    owner = (await db.execute(text(_UNDONE_NOW_SQL), {
        "organization_id": org, "id": made_by[str(row.entity_id)],
    })).first()
    return owner is not None and owner.undone_by is not None


@router.post(
    "/change-history/sets/{set_id}/undo", response_model=SetUndoOut,
    dependencies=[Depends(require_crm_setup_chat), require_permission(ADMIN_PERMISSION)],
)
async def undo_change_set(
    set_id: str, user: UserContext = Depends(get_current_user),
) -> SetUndoOut:
    """Undo each open row of one change set, newest first, in one transaction.
    See the module doc. An admin only, so each area of a set is in reach."""
    org = _organization(user)
    me = _me(user)
    wanted = _set_uuid(set_id)
    after_commits: list[AfterCommit] = []
    undone = 0
    async with _tenant_session() as db:
        # The lock order of `undo_change`: the pipeline create lock FIRST,
        # then the rows of the log, then a status or a pipeline row.
        await lock_pipeline_creates(db)
        rows = await _set_rows(db, wanted, org, me)
        open_rows = await _check_set(db, wanted, org, rows)
        # The `pipeline` create row of each pipeline of the set (review round 1).
        made_by = {str(r.entity_id): str(r.id) for r in rows
                   if str(r.area) == "pipeline" and r.entity_id}
        for row in open_rows:
            now = (await db.execute(text(_UNDONE_NOW_SQL), {
                "organization_id": org, "id": str(row.id),
            })).first()
            if now is None or now.undone_by is not None:
                continue
            if await _pipeline_undone(db, org, row, made_by):
                await _close_with_pipeline(db, user, row)
                continue
            try:
                after_commit = await _UNDO[str(row.area)](db, user, _logged(row))
            except HTTPException as exc:
                # The session rolls back on the raise, so nothing was undone.
                raise _named(exc, row) from None
            except DBAPIError as exc:
                if not _LOCK_STATES & _sqlstates(exc):
                    raise
                raise _refuse(409, "undo_conflict", UNDO_CONFLICT) from exc
            if after_commit is not None:
                after_commits.append(after_commit)
            undone += 1
    for after_commit in after_commits:
        await after_commit()
    return SetUndoOut(
        change_set_id=wanted, undone=undone, skipped=len(rows) - undone,
    )


__all__ = [
    "ACTIONS",
    "ADMIN_AREAS",
    "ALWAYS_ASK",
    "AREAS",
    "CHANGE",
    "COMPANY",
    "CREATE",
    "DELETE",
    "LADDER",
    "OWN",
    "SET_UNDO_DAYS",
    "TEAM",
    "VALUE_MAX_BYTES",
    "VIAS",
    "VIA_CHAT",
    "VIA_UI",
    "VIA_WHATSAPP",
    "Change",
    "ChangeOut",
    "ChangesOut",
    "Logged",
    "SetUndoOut",
    "UndoOut",
    "area_on",
    "bounded",
    "change_set",
    "changed_since",
    "current_mode",
    "diff",
    "gated",
    "gone",
    "in_use",
    "list_changes",
    "log_change",
    "name_taken",
    "open_change",
    "plain",
    "quoted",
    "same_values",
    "undo_areas",
    "undo_change",
    "undo_change_set",
    "undo_clock",
    "undoes",
    "via_of",
]

"""The settle of a write that a tag asked for (FO-43c-2b, task 6100).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 FO-43c-2
(Q-B, Q-D, Q-E, done-whens 4, 5, 6 and 7), and ``front_office_apps.md``
§2.7 rule 3a. No migration: each column is in migration 725.

``acts.park_act`` parks the write as a My Day decision of the asker. The
asker answers the card through ``decisions.answer_decision``, and that
route knows nothing of a channel. This module settles the act outside the
answer, on the pattern of ``scheduler.scan_decided_pauses`` (Q-B).
``scheduler.scan_channel_acts`` runs on the scheduler tick. For each org
that :func:`settle_allowed` opens, ``team_channel_settle_pass.settle_pass``
opens the session and calls :func:`settle_org`.

``acts.parked_acts`` lists only the acts whose decision has an answer or
is past its expiry, so open cards never fill the batch. For each such act,
in its own savepoint:

1. Read the decision ROW only (source ``channel``, the payload names the
   act, the bound org). The answer of the row alone decides, through
   ``park.outcome_of``. The decider must be the asker of the act.
2. No answer yet: the act waits. Expiry: the act goes ``expired``. Any answer
   that is not ``yes`` from the asker: the act goes ``refused``.
3. ``yes``: ``acts.claim_parked_act`` moves the act from ``parked`` to ``running``.
   It is a compare-and-set, so a second settle or a redelivery makes no task.
4. The checks, after the claim. The digest from the act columns (Q-E) must
   be the digest of the act and of the payload. The asker must be an active
   member of the org, and must hold ``feature:projects``
   (``read_scope._has_permission``). The planned project must be the
   personal project of the asker (``ensure_personal_project``). A failed
   check sets the act ``refused``, and no task exists. Each check runs
   before ``create_personal_task``, so a refused act sends no event.
5. ``create_personal_task(..., announce=True)`` as the asker, so the asker
   is ``created_by``. ``acts.finish_act`` writes the task id and sets the act
   ``done``.

Rules that must stay true:

* It runs in ONE ``tenant_session`` of the org for each pass. The caller
  opens it and binds the same org as the context tenant, and the package
  checks both before its first read. The org comes from the loop of the
  scheduler, never from a payload, a request or a model. The package opens
  no connection (R5, ``test_team_channel_audience.py``).
* It writes ``team_channel_acts`` only through the moves of ``acts.py``.
* It is the one caller in the package of
  ``create_personal_task(announce=True)``. It never calls
  ``resolve_session_access`` (D-CHT-2), ``create_task_in``, the Action
  Broker or ``routes/actions``.
* With ``DECISIONS_ORGS`` off for the org, or both ``TEAM_CHANNELS_ORGS`` and
  ``TEAM_CHATS_REPLY_ORGS``, it reads and writes nothing.
* An act whose settle raises ends ``refused`` with the reason
  ``settle_failed``, in a second savepoint. It never tries again on each tick.
* It runs only on the tick of the workflow scheduler. While
  ``WORKFLOW_SCHEDULER_ENABLED`` is off, no act settles or expires.

Fences: ``tests/unit/test_team_channel_write_as_asker_r8.py`` (R8 and
hermetic) and ``tests/unit/test_team_channel_structure.py``.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from sqlalchemy import text

from gateway.team_channels import acts
from gateway.team_channels.flags import acts_allowed
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid

_log = get_logger("gateway.team_channels.settle")

#: The permission that the asker must hold when the task is made.
PROJECTS_FEATURE = "feature:projects"

#: Why a settle ended an act, or left it.
MADE = "made"
WAITING = "waiting"
LOST = "lost"
WRONG_ORG = "wrong_org"
NO_DECISION = "no_decision"
NOT_THE_ASKER = "not_the_asker"
DECLINED = "declined"
EXPIRED = "expired"
DIGEST_CHANGED = "digest_changed"
NOT_MEMBER = "asker_not_member"
NO_PROJECTS = "no_projects"
NOT_PERSONAL = "not_personal_project"
TASK_REFUSED = "task_refused"
SETTLE_FAILED = "settle_failed"

#: The decision of one act. It must be a ``channel`` decision of the bound
#: org, and its payload must name the act. The expiry uses the DB clock.
_DECISION_SQL = f"""
SELECT id::text AS id, organization_id::text AS organization_id, decider,
       answered_by, answer_key, answered_at, payload,
       (expires_at <= now()) AS is_expired
  FROM pm_decisions
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND source = 'channel'
   AND payload ->> 'act_id' = :act_id
"""


@dataclass(frozen=True)
class Settled:
    """What the settle did with one act.

    ``state`` is the end state that this settle wrote, or None when the act
    waits or another settle moved it first. ``reason`` is one of the codes
    above. ``task_id`` is set only for ``done``.
    """

    act_id: str
    state: str | None
    reason: str
    task_id: str | None = None


class _Refuse(Exception):
    """A check after the claim failed. It rolls back its savepoint."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def settle_allowed(organization_id: str | None) -> bool:
    """True when ``DECISIONS_ORGS`` and one of the two channel flags open the org.
    ``acts.parked_acts`` then takes the acts of the open channels only.
    ``WORKFLOW_UNATTENDED_ORGS`` never decides (Q-B)."""
    from gateway.routes.projects.decisions import decisions_allowed

    org = _norm(organization_id)
    return bool(org) and acts_allowed(org) and decisions_allowed(org)


async def read_decision(db: Any, act: dict[str, Any]) -> Any | None:
    """The decision row of *act* in the bound org, or None."""
    did, aid = _channel_uuid(act.get("decision_id")), _channel_uuid(act.get("id"))
    if did is None or aid is None:
        return None
    return (await db.execute(text(_DECISION_SQL), {"id": did, "act_id": aid})).first()


def _payload(decision: Any) -> dict[str, Any]:
    raw = decision.payload
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


async def settle_org(db: Any, organization_id: str) -> list[Settled]:
    """Settle the parked acts of ONE org in *db*. Returns what each act got.

    The caller (``team_channel_settle_pass.settle_pass``) opens *db* with
    ``tenant_session(org)`` and binds the same org as the context tenant.
    This package opens no connection (R5). Before the first read, the
    function checks that the context tenant and the session org are both
    *org*. Else it reads and writes nothing.

    It settles each act in a savepoint. A failed act rolls back its own
    savepoint, and :func:`_end_failed` then sets it ``refused``. The other
    acts go on. Nothing here commits, and nothing runs while
    :func:`settle_allowed` is False.
    """
    from acb_common.db import current_tenant

    org = _norm(organization_id)
    if not settle_allowed(org):
        return []
    if _norm(current_tenant()) != org:
        return []
    bound = (await db.execute(text(f"SELECT {_BOUND_ORG}::text"))).scalar()
    if _norm(bound) != org:
        return []
    out: list[Settled] = []
    for act in await acts.parked_acts(db):
        try:
            async with db.begin_nested():
                out.append(await settle_act(db, org, act))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one act must not stall the rest
            out.extend(await _end_failed(db, act, exc))
    for s in out:
        if s.state is not None:
            _log.info("team_channels.act_settled", act_id=s.act_id, state=s.state,
                      reason=s.reason)
    return out


async def _end_failed(db: Any, act: dict[str, Any], exc: Exception) -> list[Settled]:
    """End an act whose settle raised, so it never tries again on each tick.

    The savepoint of the act rolled back, so the act is ``parked`` again and
    no task exists. A second savepoint sets it ``refused`` with the reason
    :data:`SETTLE_FAILED`. When that write fails too, the act stays parked,
    and the next pass tries it again.
    """
    act_id = str(act.get("id") or "")
    _log.warning("team_channels.settle_failed", act_id=act_id, error=type(exc).__name__)
    try:
        async with db.begin_nested():
            moved = await acts.end_act(db, act_id, from_state=acts.PARKED,
                                       to_state=acts.REFUSED)
    except asyncio.CancelledError:
        raise
    except Exception as again:
        _log.warning("team_channels.settle_fail_end_failed", act_id=act_id,
                     error=type(again).__name__)
        return []
    return [Settled(act_id, acts.REFUSED, SETTLE_FAILED)] if moved else []


async def settle_act(db: Any, org: str, act: dict[str, Any]) -> Settled:
    """Settle one act of *org* in *db*, a session bound to *org*.

    *act* is a row of ``acts.parked_acts``. Nothing here commits.
    """
    from acb_common.db import session_actor

    from gateway.routes.workflows import park

    act_id = str(act.get("id") or "")
    if _norm(act.get("organization_id")) != org:
        return Settled(act_id, None, WRONG_ORG)
    decision = await read_decision(db, act)
    if decision is None:
        return await _end(db, act_id, acts.REFUSED, NO_DECISION)
    asker = _norm(act.get("asker"))
    if _norm(decision.organization_id) != org:
        return Settled(act_id, None, WRONG_ORG)
    if not asker or _norm(decision.decider) != asker:
        return await _end(db, act_id, acts.REFUSED, NOT_THE_ASKER)
    outcome = park.outcome_of(decision)
    if outcome == park.WAIT:
        return Settled(act_id, None, WAITING)
    if outcome == park.EXPIRE:
        return await _end(db, act_id, acts.EXPIRED, EXPIRED)
    if outcome != park.RESUME:
        return await _end(db, act_id, acts.REFUSED, DECLINED)
    claimed = await acts.claim_parked_act(db, act_id)
    if claimed is None:
        return Settled(act_id, None, LOST)
    try:
        # LOG-2: the pass has no member. The asker of each act writes it.
        async with db.begin_nested(), session_actor(db, asker, channel="automation"):
            task_id = await _make_task(db, org, claimed, decision)
    except _Refuse as refused:
        await acts.end_act(db, act_id, from_state=acts.RUNNING, to_state=acts.REFUSED)
        return Settled(act_id, acts.REFUSED, refused.reason)
    if not await acts.finish_act(db, act_id, task_id):
        raise RuntimeError("the running act was not finished")
    return Settled(act_id, acts.DONE, MADE, task_id)


async def _end(db: Any, act_id: str, to_state: str, reason: str) -> Settled:
    """End a parked act with no task. A lost compare-and-set writes nothing."""
    moved = await acts.end_act(db, act_id, from_state=acts.PARKED, to_state=to_state)
    return Settled(act_id, to_state if moved else None, reason if moved else LOST)


async def _make_task(db: Any, org: str, act: dict[str, Any], decision: Any) -> str:
    """Check the act again, then make its task as the asker. Raises
    :class:`_Refuse` for each failed check, before any write of the task."""
    from fastapi import HTTPException

    from gateway.routes.projects.core import load_default_status, resolve_organization_id
    from gateway.routes.projects.personal import create_personal_task, ensure_personal_project
    from gateway.team_channels.read_scope import _has_permission

    asker = _norm(act.get("asker"))
    payload = _payload(decision)
    digest = acts.act_digest(channel_id=str(act.get("channel_id")), asker=asker,
                             project_id=str(act.get("project_id")),
                             title=str(act.get("title") or ""),
                             description=str(act.get("description") or ""))
    if (digest != act.get("write_digest")
            or digest != payload.get(acts.WRITE_DIGEST)
            or _norm(payload.get(acts.ACT_ID)) != _norm(act.get("id"))
            or _norm(payload.get(acts.CHANNEL_ID)) != _norm(act.get("channel_id"))):
        raise _Refuse(DIGEST_CHANGED)
    if _norm(await resolve_organization_id(db, asker)) != org:
        raise _Refuse(NOT_MEMBER)
    if not await _has_permission(db, asker, PROJECTS_FEATURE):
        raise _Refuse(NO_PROJECTS)
    project = await ensure_personal_project(db, asker)
    project_id = str(project.id)
    if _norm(project_id) != _norm(act.get("project_id")):
        raise _Refuse(NOT_PERSONAL)
    try:
        status = await load_default_status(db, project_id)
        task = await create_personal_task(
            db, asker, project_id, project_id, str(status.id),
            {"title": str(act.get("title") or ""),
             "description": str(act.get("description") or ""),
             "source": "manual"},
            announce=True,
        )
    except HTTPException as exc:  # an archived or closed project refuses the write
        raise _Refuse(TASK_REFUSED) from exc
    return str(task.id)

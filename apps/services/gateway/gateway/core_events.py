"""The events of the core apps, on the one event bus (STU-E12a).

``ingestion.event_hooks.emit_event`` is the one bus, and this module adds no
second one. It holds the emit sites of the core apps, the one reader of
``CORE_EVENTS_ORGS`` and the table of the sites.

* ``CORE_EVENTS_ORGS`` is a comma list of organization ids. ``*`` opens every
  org. Empty, the default, emits nothing. A SIGHUP reload applies a change
  (``docs/flag_reload.md``). A flip in production is ``enforcement-flip``.
* ``people.person.updated`` (source ``people``) goes out AFTER the commit of a
  person edit. The payload holds ids, the actor, the changed keys and the org.
  It holds no value. Only a DIRECTORY-tier key is named. A change to an HR or
  a private key emits nothing. Directory-tier keys are org-visible, so the
  dispatcher needs no author check for a ``people.*`` event. A private source
  (calendar) needs the ``_author_may_hear`` branch (E3-S).
* ``crm.form.submitted`` (source ``crm``, CRM-FORMS S3b, task 5009) goes out
  AFTER the commit of a stored web form post. ``public_form._store`` puts
  :func:`emit_form_submitted` on the thank-you as a ``BackgroundTask``, so it
  runs after ``public_door.serve`` commits and releases the tenant. The task
  binds the org of the door row itself, emits, and releases it. Only the
  outcomes ``created``, ``linked`` and ``needs_fix`` emit. The payload holds
  ids, the target, the outcome, the checked tag and the org. It holds no text
  that the visitor typed, and no actor. It runs no author check (S3b, B10).
* ``crm.lead.created``, ``crm.deal.created``, ``crm.deal.stage_changed``,
  ``crm.deal.won`` and ``crm.deal.lost`` (source ``crm``, CRX 4b, task 6060)
  go out AFTER the commit of the write. The payload holds ids and the actor
  KIND (``member``, ``form`` or ``system``). It holds no name, no email and no
  amount. The four paths that make a lead or a deal and the one stage move
  note the event inside the transaction (``routes/crm/record_events.py``) and
  send it after the commit. A rollback sends nothing. They follow
  ``CORE_EVENTS_ORGS`` and not the journey-log flag. A Mirror org emits
  nothing. The import, the mirror sync and the own modules emit nothing. A
  deal that enters a Won or Lost stage emits ``stage_changed`` and then
  ``won`` or ``lost``, once each. A deal that is BORN in a Won stage emits
  ``deal.created`` only. The send never raises and never tries again.
* ``organization_id`` in the payload is information only. The dispatcher reads
  the bound tenant and never the payload (R5, R11).

Fence: ``tests/unit/test_core_app_events.py``, ``tests/unit/test_crm_events.py``,
``tests/unit/test_crm_events_r8.py``,
``tests/unit/test_people_events_r8.py``, ``tests/unit/test_crm_public_form.py``
and ``tests/unit/test_crm_public_form_r8.py``.
"""

from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.db import bind_tenant, current_tenant, release_tenant

_log = get_logger("gateway.core_events")

PEOPLE_SOURCE = "people"
PERSON_UPDATED = "people.person.updated"

CRM_SOURCE = "crm"
FORM_SUBMITTED = "crm.form.submitted"
#: The outcomes of a stored post that emit ``crm.form.submitted`` (S3b, B4).
#: A ``duplicate`` and a ``failed`` row emit nothing.
FORM_EMIT_OUTCOMES: frozenset[str] = frozenset({"created", "linked", "needs_fix"})


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def core_events_allowed(organization_id: str | None) -> bool:
    """True when ``CORE_EVENTS_ORGS`` holds the org, or holds ``*``. Default
    OFF. The one reader of the setting. The org is the bound tenant, never
    request input (R5)."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "core_events_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def directory_keys(names: Iterable[str]) -> list[str]:
    """The directory-tier keys of *names*, sorted. Any other key leaves."""
    from gateway.routes.tasks.people import DIRECTORY_FIELDS

    return sorted(set(names) & set(DIRECTORY_FIELDS))


def person_payload(person_id: str, actor: str, changed: list[str], org: str) -> dict[str, Any]:
    """The payload of ``people.person.updated``. Ids, the actor and the changed
    KEYS. It holds no value."""
    return {"person_id": str(person_id), "actor": actor, "changed": changed,
            "organization_id": org}


async def emit_person_updated(person_id: str, actor: str, fields: Iterable[str]) -> bool:
    """Emit ONE ``people.person.updated`` for one committed edit. Answer True
    when it went out. It never raises: a sink that fails must not fail the
    write. It emits nothing with the flag off, with no bound tenant, or when no
    directory-tier key changed."""
    try:
        org = current_tenant()
        if not core_events_allowed(org):
            return False
        changed = directory_keys(fields)
        if not changed:
            return False
        from ingestion.event_hooks import emit_event

        await emit_event(PEOPLE_SOURCE, PERSON_UPDATED,
                         person_payload(person_id, actor, changed, str(org)))
        return True
    except Exception as exc:
        _log.warning("core_events.person_updated_failed", error=type(exc).__name__)
        return False


def form_payload(form_id: str, target: str, record_kind: str | None, record_id: str | None,
                 outcome: str, tag: str | None, org: str) -> dict[str, Any]:
    """The payload of ``crm.form.submitted``: exactly seven keys (S3b, B5).
    Ids, the target, the outcome, the checked tag and the org. No answer and
    no actor."""
    return {
        "form_id": str(form_id),
        "target": str(target),
        "record_kind": record_kind,
        "record_id": str(record_id) if record_id is not None else None,
        "outcome": outcome,
        "tag": tag,
        "organization_id": str(org),
    }


async def emit_form_submitted(organization_id: str, form_id: str, target: str,
                              record_kind: str | None, record_id: str | None,
                              outcome: str, tag: str | None, new: bool = False) -> bool:
    """Emit ONE ``crm.form.submitted`` for one committed post. Answer True when
    it went out.

    It runs as the ``BackgroundTask`` of the thank-you, after the door
    committed and released the tenant. *organization_id* is the org of the
    door row (``req.door.organization_id``), never a value of the body. The
    call binds it, emits, and releases it in ``finally``. It emits nothing for
    another outcome or with the flag off. It never raises, logs the error class
    only, and never tries again (at most once).

    *new* is True when the post made a NEW lead or deal (``Made.new``). Then
    the same task also sends ``crm.lead.created`` or ``crm.deal.created``
    (CRX 4b), with the actor kind ``form``, before the form event. Its failure
    never changes the answer."""
    token = None
    try:
        if outcome not in FORM_EMIT_OUTCOMES or not core_events_allowed(organization_id):
            return False
        token = bind_tenant(str(organization_id))
        if new and record_id and record_kind in ("lead", "deal"):
            await _emit_form_record(record_kind, str(record_id))
        from ingestion.event_hooks import emit_event

        await emit_event(CRM_SOURCE, FORM_SUBMITTED, form_payload(
            form_id, target, record_kind, record_id, outcome, tag, str(organization_id)))
        return True
    except Exception as exc:
        _log.warning("core_events.form_submitted_failed", error=type(exc).__name__)
        return False
    finally:
        release_tenant(token)


# ── CRM record events (CRX 4b, task 6060) ───────────────────────────────────

LEAD_CREATED = "crm.lead.created"
DEAL_CREATED = "crm.deal.created"
DEAL_STAGE_CHANGED = "crm.deal.stage_changed"
DEAL_WON = "crm.deal.won"
DEAL_LOST = "crm.deal.lost"

#: The three kinds of actor. An email never goes in a payload.
ACTOR_KINDS: frozenset[str] = frozenset({"member", "form", "system"})


def crm_record_payload(record_id: str, pipeline_id: str | None, stage_id: str | None,
                       actor_kind: str, org: str) -> dict[str, Any]:
    """The payload of ``crm.lead.created`` and ``crm.deal.created``: ids, the
    actor kind and the org. No name, no email and no amount."""
    return {
        "record_id": str(record_id),
        "pipeline_id": str(pipeline_id) if pipeline_id else None,
        "stage_id": str(stage_id) if stage_id else None,
        "actor_kind": actor_kind if actor_kind in ACTOR_KINDS else "system",
        "organization_id": str(org),
    }


def crm_move_payload(record_id: str, pipeline_id: str | None, from_stage_id: str | None,
                     to_stage_id: str | None, actor_kind: str, org: str) -> dict[str, Any]:
    """The payload of ``crm.deal.stage_changed``, ``crm.deal.won`` and
    ``crm.deal.lost``: ids, the actor kind and the org."""
    return {
        "record_id": str(record_id),
        "pipeline_id": str(pipeline_id) if pipeline_id else None,
        "from_stage_id": str(from_stage_id) if from_stage_id else None,
        "to_stage_id": str(to_stage_id) if to_stage_id else None,
        "actor_kind": actor_kind if actor_kind in ACTOR_KINDS else "system",
        "organization_id": str(org),
    }


async def _emit_crm(event_type: str, build: Callable[[str], dict[str, Any]]) -> bool:
    """Emit ONE CRM record event on the bound tenant. True when it went out.
    It emits nothing with ``CORE_EVENTS_ORGS`` off or with no bound tenant. It
    never raises: a sink that fails must not fail the write."""
    try:
        org = current_tenant()
        if not core_events_allowed(org):
            return False
        from ingestion.event_hooks import emit_event

        await emit_event(CRM_SOURCE, event_type, build(str(org)))
        return True
    except Exception as exc:
        _log.warning("core_events.crm_record_failed", topic=event_type,
                     error=type(exc).__name__)
        return False


async def emit_lead_created(record_id: str, pipeline_id: str | None, stage_id: str | None,
                            actor_kind: str) -> bool:
    """Emit ``crm.lead.created`` for one committed lead."""
    return await _emit_crm(LEAD_CREATED, lambda org: crm_record_payload(
        record_id, pipeline_id, stage_id, actor_kind, org))


async def emit_deal_created(record_id: str, pipeline_id: str | None, stage_id: str | None,
                            actor_kind: str) -> bool:
    """Emit ``crm.deal.created`` for one committed deal."""
    return await _emit_crm(DEAL_CREATED, lambda org: crm_record_payload(
        record_id, pipeline_id, stage_id, actor_kind, org))


async def emit_deal_stage_changed(record_id: str, pipeline_id: str | None,
                                  from_stage_id: str | None, to_stage_id: str | None,
                                  actor_kind: str) -> bool:
    """Emit ``crm.deal.stage_changed`` for one committed move."""
    return await _emit_crm(DEAL_STAGE_CHANGED, lambda org: crm_move_payload(
        record_id, pipeline_id, from_stage_id, to_stage_id, actor_kind, org))


async def emit_deal_won(record_id: str, pipeline_id: str | None, from_stage_id: str | None,
                        to_stage_id: str | None, actor_kind: str) -> bool:
    """Emit ``crm.deal.won`` for a committed move into a Won stage."""
    return await _emit_crm(DEAL_WON, lambda org: crm_move_payload(
        record_id, pipeline_id, from_stage_id, to_stage_id, actor_kind, org))


async def emit_deal_lost(record_id: str, pipeline_id: str | None, from_stage_id: str | None,
                         to_stage_id: str | None, actor_kind: str) -> bool:
    """Emit ``crm.deal.lost`` for a committed move into a Lost stage."""
    return await _emit_crm(DEAL_LOST, lambda org: crm_move_payload(
        record_id, pipeline_id, from_stage_id, to_stage_id, actor_kind, org))


_FORM_RECORD_SQL = {
    "lead": "SELECT pipeline_id, status_id FROM crm_leads WHERE id = CAST(:id AS uuid)",
    "deal": "SELECT pipeline_id, status_id FROM crm_deals WHERE id = CAST(:id AS uuid)",
}


async def _emit_form_record(kind: str, record_id: str) -> bool:
    """The ``created`` event of a lead or a deal that a web form made. The
    caller bound the tenant. The post is committed, so a short read of the row
    gives the pipeline and the stage. A Mirror org emits nothing. It never
    raises."""
    try:
        from sqlalchemy import text

        from gateway.db import tenant_session
        from gateway.routes.crm.core import is_mirror_mode

        async with tenant_session() as db:
            if await is_mirror_mode(db, current_tenant()):
                return False
            row = (await db.execute(text(_FORM_RECORD_SQL[kind]), {"id": record_id})).first()
        if row is None:
            return False
        site = emit_lead_created if kind == "lead" else emit_deal_created
        return await site(record_id, row.pipeline_id, row.status_id, "form")
    except Exception as exc:
        _log.warning("core_events.form_record_failed", kind=kind, error=type(exc).__name__)
        return False


#: The emit site of each core event, by event type. The catalog lists the same
#: types. `test_core_app_events.py` fails when the two differ.
EMIT_SITES: dict[str, Callable[..., Awaitable[bool]]] = {
    PERSON_UPDATED: emit_person_updated,
    FORM_SUBMITTED: emit_form_submitted,
    LEAD_CREATED: emit_lead_created,
    DEAL_CREATED: emit_deal_created,
    DEAL_STAGE_CHANGED: emit_deal_stage_changed,
    DEAL_WON: emit_deal_won,
    DEAL_LOST: emit_deal_lost,
}

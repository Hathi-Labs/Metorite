"""Event triggers — bind workflows to platform events (spec F10, RFC §7).

The successor to ``agent_registry.json``'s hard-coded ``webhook_routes``: a
``workflow_triggers`` row with ``kind='event'`` and config
``{"source": "zoho", "event_type": "Contacts.edit"}`` (empty/omitted
``event_type`` matches every event from that source). Two entry points feed
this, both existing plumbing:

- the signed generic webhook ``POST /agent/webhook/{source}`` (routes/agent.py)
  calls :func:`dispatch_event` right after its agent routing, and
- the native provider receivers (Zoho and Gmail) emit through the ingestion
  event-hook registry (``ingestion.event_hooks``), which the gateway wires to
  :func:`dispatch_event` at startup — the lower layer never imports upward
  (the ``post_sync.py`` hook pattern).

All matches converge on the same run entrypoint as every other trigger kind.
"""

from __future__ import annotations

from typing import Any

# H4 and H-328 part (c): the org of an event is the tenant that the EMITTER
# bound. `dispatch_event` reads `current_tenant()` ONCE at entry. Two kinds of
# emitter bind it, so the org is a trusted fact:
#
# * A member request (`projects/core.py` emit, `studio/preview.py`
#   `emit_record_event`) binds the org of the session.
# * WB-46a: the WhatsApp hand-over consumer (`routes/whatsapp/org_handover.py`,
#   rule 5a) binds each org of `WHATSAPP_BOTS_ORGS` from the org list, as a
#   job binds from its own record. It never takes the org from the message.
#   It calls the door with no session open, and with the source `whatsapp`.
#
# The other emitters (`routes/agent.py` `receive_webhook`, the Zoho and Gmail
# receivers and `ingestion/consumer.py`) bind no tenant, so they start
# nothing, as before. With no tenant, or with an org that is not on
# `WORKFLOW_UNATTENDED_ORGS`, the door logs one line and starts nothing.
# ⚠️ Never take the org from the payload: it is request input (R5, R11). Never
# loop over each org: an event of org A would then start B's workflow.
from acb_common.db import current_tenant
from gateway.core_events import CRM_SOURCE
from gateway.routes.workflows import (
    conversation,
    record_condition,
    record_loss,
    record_queue,
    unattended,
)
from gateway.routes.workflows.catalog import CHANNEL_SOURCE
from gateway.routes.workflows.core import _log, _tenant_session, parse_jsonb, studio_write_on
from gateway.routes.workflows.record_write import CAP_REASON, cap_reason
from gateway.routes.workflows.service import (
    ChannelPostRefused,
    ConversationBusy,
    DuplicateDelivery,
    RunRejected,
    _change_link,
    _member_blind_write_nodes,
    _model_nodes,
    _record_link,
    load_version_serialized,
    start_run,
)
from sqlalchemy import text

#: The keys of the ``filter`` of a Studio trigger (STU-E3). The payload of
#: ``studio.record.*`` holds ids and names, never a field value. ``timer``
#: names the rule of a timer trigger (STU-E9a), with ``op`` = :data:`BREACH_OP`.
#: The key ``when`` (BRAIN-5f) is not here on purpose: only
#: ``record_condition.py`` reads it, for an org on the flag.
RECORD_FILTER_KEYS = ("package_id", "object", "op", "timer")

#: The keys of the ``filter`` of a Studio form trigger (STU-E3-2a, source
#: ``studio.form``). The payload of ``studio.form.submitted`` holds ids and
#: names only. A form filter takes no ``op`` and no ``timer``.
FORM_FILTER_KEYS = ("package_id", "view")

#: The op of a timer trigger (STU-E9a). No record write emits it, and
#: :func:`event_trigger_matches` never matches it. Only
#: ``scheduler.scan_due_timers`` reads such a trigger.
BREACH_OP = "breach"
#: The event type of the run that a breach starts (STU-E9a).
BREACH_EVENT_TYPE = "studio.record.breached"
#: The server half of a timer trigger's config (STU-E9a): the print of the
#: timer (``objects_store.timer_print``) at the arm time. Only the scan writes
#: it. ``crud.update_workflow`` carries it across a save, as it carries
#: ``last_fired_at``, and drops a value that the body sends.
TIMER_ARM_KEY = "timer_arm"


#: SHARE-1e. The keys of a Studio event that a member who does not own the app
#: may see. Such a member may not read the record, so the record id, the writer,
#: the changed keys and the rule of a timer stay out. Each key that a filter can
#: match on (:data:`RECORD_FILTER_KEYS`, :data:`FORM_FILTER_KEYS`) is here,
#: except ``timer``, which never matches a write. So a match of the full payload
#: tells the author nothing more.
SHARED_EVENT_KEYS = (
    "package_id", "object", "object_id", "op", "organization_id", "view", "action",
)


def shared_payload(payload: Any) -> dict[str, Any]:
    """The part of a Studio event payload for a member who does not own the app
    (SHARE-1e). An allow-list, so a new key is cut until it is named here. The
    one cut of the event door and of ``runs.get_run``. Pure."""
    if not isinstance(payload, dict):
        return {}
    return {k: payload[k] for k in SHARED_EVENT_KEYS if k in payload}


def _author(row: Any) -> str:
    return str(row.owner_email or "").strip().lower()


def _payload_for(
    row: Any, source: str, payload: dict[str, Any], owners: set[str],
) -> dict[str, Any]:
    """The payload that the workflow of *row* gets (SHARE-1e). The author of a
    Studio event gets the full payload only when :func:`_author_may_hear` put
    the address in *owners*. Each other source is unchanged. Pure."""
    from gateway.studio.preview import STUDIO_EVENT_SOURCES

    if source not in STUDIO_EVENT_SOURCES or _author(row) in owners:
        return payload
    return shared_payload(payload)


def is_breach_trigger(config: dict[str, Any]) -> bool:
    """True for the config of a timer trigger (STU-E9a): its filter names the op
    ``breach`` or a ``timer``. Pure."""
    flt = config.get("filter")
    return isinstance(flt, dict) and (flt.get("op") == BREACH_OP or "timer" in flt)


def event_trigger_matches(
    config: dict[str, Any],
    source: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
) -> bool:
    """Pure matcher: source must equal; empty event_type matches all (a `crm` source: the form event only).

    An optional ``filter`` (STU-E3) narrows a trigger to one package, one
    object or one op. It fails closed: a key that the payload does not hold,
    or holds with another value, is no match. A trigger of the source
    ``studio.form`` (STU-E3-2a) takes only the keys of
    :data:`FORM_FILTER_KEYS`, ``package_id`` and ``view``.

    A timer trigger (STU-E9a) never matches, whatever the payload holds. A
    record write never starts it. Only the timer scan does.
    """
    if is_breach_trigger(config):
        return False
    if str(config.get("source") or "").strip() != source:
        return False
    wanted = str(config.get("event_type") or "").strip()
    if not wanted and source == CRM_SOURCE:
        # CRX 4b: a stored `crm` row with no type was the form event before the
        # five record events came. It stays that, and never hears the five.
        wanted = "crm.form.submitted"
    if wanted and wanted != event_type:
        return False
    flt = config.get("filter")
    if not flt:
        return True
    if not isinstance(flt, dict):
        return False
    from gateway.studio.preview import FORM_EVENT_SOURCE

    data = payload or {}
    keys = FORM_FILTER_KEYS if source == FORM_EVENT_SOURCE else RECORD_FILTER_KEYS
    return all(
        k in keys and str(data.get(k) or "") == str(v) and str(v) != ""
        for k, v in flt.items()
    )


async def _author_may_hear(
    db: Any, row: Any, source: str, payload: dict[str, Any], org: str,
    studio_held: dict[str, bool], owners: set[str],
) -> bool:
    """True when the event may start the workflow of *row* (STU-E3 fix).

    Only a Studio event is checked: a record event, and a form event
    (STU-E3-2a, source ``studio.form``). Its payload names a package, and
    the run shows the actor and the ids of the payload to every member who
    reads runs. So the workflow starts only when its AUTHOR
    (``workflows.owner_email``, the person the run is attributed to) can READ
    that package, by the one Studio read rule (``studio.access``). It runs in
    the org-bound session of the door, before the version loads. The access of
    the author (*studio_held*) is asked BEFORE that session opens, so this
    call opens no second session. A missing entry is a refusal. It fails
    closed: no package id, an unknown package or a read error is a refusal. The
    log line names the workflow and holds no payload content. Other sources
    are unchanged.

    SHARE-1e: the same read says whether the author OWNS the package. Then the
    address goes into *owners*, and only such an author gets the full payload
    (:func:`_payload_for`). The author of an install is not added.
    """
    from gateway.studio import packages_store
    from gateway.studio.access import member_package
    from gateway.studio.preview import STUDIO_EVENT_SOURCES

    if source not in STUDIO_EVENT_SOURCES:
        return True
    who = _author(row)
    found = await member_package(
        db, member=who, package_id=payload.get("package_id"),
        organization_id=org, studio_held=bool(studio_held.get(who, False)),
    )
    if isinstance(found, packages_store.Package):
        owners.add(who)
    if found is not None:
        return True
    _log.warning("workflows.event_run_refused_package_access", workflow_id=str(row.workflow_id))
    return False


def _checked_link(link: tuple[Any, ...] | None) -> tuple[str, str, int | None] | None:
    """*link* in the form of ``service.start_run``: the package, the record
    and the history row of the write, or None when it is not two UUIDs and a
    change id or None (STU-D22c-1). A link of two items has no change id. A
    bad link logs one line and starts the run with no link, so one bad value
    never stops the other runs."""
    if link is None:
        return None
    try:
        if len(link) not in (2, 3):
            raise ValueError("a link holds two or three items")
        pkg, rec = _record_link(link[0], link[1])
        return pkg, rec, _change_link(rec, link[2] if len(link) == 3 else None)  # type: ignore[return-value]
    except ValueError:
        _log.warning("workflows.event_record_link_dropped")
        return None


async def _event_match(
    db: Any, row: Any, org: str, source: str = "",
) -> tuple[Any, dict[str, Any], Any] | None:
    """``(row, version, facts of the pause)`` of one candidate whose author may
    hear the event, read in the session *db* of the door, or None.

    A workflow with no version starts nothing. A task node writes
    ``pm_tasks`` with no member check, and an event names no member to check,
    so the door refuses it. WS-STU I10b: the facts of the pause come from the
    same session (``publish.pause_facts``).

    WB-46a (``whatsapp_bots.md`` §14.3 WB-46 decision 7): for the source
    ``whatsapp`` the door also refuses a version with an agent node. A
    contact outside the org starts that run, and no member pays for it. The
    door logs the refusal with the workflow id only, and starts no run."""
    from gateway.routes.workflows import publish  # late: publish imports service

    serialized = await load_version_serialized(
        db, str(row.workflow_id), int(row.latest_version)
    )
    if serialized is None:
        return None
    if _member_blind_write_nodes(serialized):
        _log.warning(
            "workflows.event_run_refused_task_node",
            workflow_id=str(row.workflow_id),
        )
        return None
    if source == CHANNEL_SOURCE and _model_nodes(serialized):
        _log.warning(
            "workflows.event_run_refused_model_node",
            workflow_id=str(row.workflow_id),
        )
        return None
    facts = await publish.pause_facts(db, org, str(row.workflow_id), int(row.latest_version))
    return row, serialized, facts


async def _event_paused(org: str, workflow_id: str, facts: Any) -> bool:
    """True when the workflow is paused, or its check could not run (WS-STU
    I10b, decision 7). A paused workflow starts nothing. Only a change that met
    a condition leaves a row (BRAIN-5f-3a), and the caller writes it. A
    fault skips it and logs the class only. It never raises."""
    from gateway.routes.workflows import publish  # late: publish imports service

    try:
        paused = await publish.trigger_pause(org, facts)
    except publish.PauseUnchecked as exc:
        _log.warning("workflows.event_pause_check_failed", workflow_id=workflow_id,
                     error=str(exc))
        return True
    if paused is None:
        return False
    _log.info("workflows.trigger_paused", workflow_id=workflow_id)
    return True


#: CRX 4b loop guard (task 6060). The engine had no guard for a run that makes
#: the event that starts it again. An ``http.request`` step may post to a public
#: form of the same org, and that makes a lead. So one workflow starts at most
#: ``CRM_EVENT_RUNS_PER_WINDOW`` runs from the five CRM record events in one
#: window, and ``CRM_EVENT_RUNS_PER_DAY`` in a day (a slow loop of one run each
#: few seconds never fills the window). ``crm.form.submitted`` is not capped: its
#: door has its own limit. The next event is skipped, and ONE ``cancelled`` row
#: for each window says why (``record_skipped_run``, ``started_by`` is
#: ``scheduler``, so the row does not count here). The count reads
#: ``workflow_runs``, so it holds across workers.
CRM_EVENT_RUNS_PER_WINDOW = 20
CRM_EVENT_WINDOW_SECONDS = 60
CRM_EVENT_RUNS_PER_DAY = 500
CRM_CAPPED_TYPES = (
    "crm.lead.created", "crm.deal.created", "crm.deal.stage_changed",
    "crm.deal.won", "crm.deal.lost",
)
STORM_WINDOW_REASON = (
    "Skipped: this workflow started too many runs from CRM events in one minute. "
    "A step of the workflow may make the event that starts it."
)
STORM_DAY_REASON = (
    "Skipped: this workflow started too many runs from CRM events today. "
    "A step of the workflow may make the event that starts it."
)
#: BRAIN-5a (task 6686). The same two limits for the three Studio record events,
#: only for an org on ``WORKFLOW_STUDIO_WRITE_ORGS``. A workflow that may write
#: to a Studio app can make the record change that starts it. The CRM events and
#: the record events of one workflow keep two counts, so the CRM count does not
#: change. ``studio.record.breached`` never comes here (``scan_due_timers``), and
#: ``studio.form.submitted`` needs a member who sends one form.
RECORD_CAPPED_TYPES = (
    "studio.record.created", "studio.record.updated", "studio.record.deleted",
)
RECORD_WINDOW_REASON = (
    "Skipped: this workflow started too many runs from record changes in one minute. "
    "A step of the workflow may make the change that starts it."
)
RECORD_DAY_REASON = (
    "Skipped: this workflow started too many runs from record changes today. "
    "A step of the workflow may make the change that starts it."
)
RUSH_REASON = "Skipped: a rush of events. A workflow runs at most two runs at once."

#: BRAIN-5f-3a. Two rows that only a change that met a condition gets.
PAUSED_REASON = (
    "Skipped: the workflow was paused, because a connection that it needs was missing or could "
    "not be checked."
)
START_REASON = "Skipped: a fault stopped the start of the run."
#: The code of each reason for the task of the owner. Each other one is a fault.
_LOSS_OF = {
    CAP_REASON: record_loss.FULL,
    RECORD_WINDOW_REASON: record_loss.LIMIT,
    RECORD_DAY_REASON: record_loss.LIMIT,
    RUSH_REASON: record_loss.RUSH,
    PAUSED_REASON: record_loss.PAUSED,
    record_condition.FAULT_REASON: record_loss.UNREAD,
    record_queue.LINE_REASON: record_loss.LINE,
}

_EVENT_STORM_SQL = """SELECT count(*) FILTER (
                                 WHERE started_at > now() - make_interval(secs => :secs)) AS recent,
                              count(*) AS daily
                         FROM workflow_runs
                        WHERE workflow_id = CAST(:wid AS uuid)
                          AND organization_id = CAST(:org AS uuid)
                          AND trigger_kind = 'event' AND started_by = :by
                          AND trigger_payload->>'event_type' = ANY(:types)
                          AND started_at > now() - interval '1 day'"""

_SKIP_SEEN_SQL = """SELECT count(*) FROM workflow_runs
                     WHERE workflow_id = CAST(:wid AS uuid) AND status = 'cancelled'
                       AND error = :err
                       AND started_at > now() - make_interval(secs => :secs)"""


async def _crm_event_storm(org: str, workflow_id: str, source: str,
                           event_type: str = "") -> str:
    """The reason to skip this event, or ``""`` to run it. The five CRM record
    events are capped, and so are the three Studio record events for an org on
    ``WORKFLOW_STUDIO_WRITE_ORGS`` (BRAIN-5a). Each other event sends no query.
    A fault in the count skips (fail closed). Never raises."""
    from gateway.studio.preview import RECORD_EVENT_SOURCE

    if source == CRM_SOURCE and event_type in CRM_CAPPED_TYPES:
        types, window_reason, day_reason = (
            CRM_CAPPED_TYPES, STORM_WINDOW_REASON, STORM_DAY_REASON)
    elif (source == RECORD_EVENT_SOURCE and event_type in RECORD_CAPPED_TYPES
            and studio_write_on(org)):
        types, window_reason, day_reason = (
            RECORD_CAPPED_TYPES, RECORD_WINDOW_REASON, RECORD_DAY_REASON)
    else:
        return ""
    try:
        async with _tenant_session(org) as db:
            row = (await db.execute(text(_EVENT_STORM_SQL), {
                "wid": workflow_id, "org": org, "by": f"event:{source}",
                "secs": CRM_EVENT_WINDOW_SECONDS, "types": list(types)})).first()
        recent, daily = int(row.recent or 0), int(row.daily or 0)
    except Exception as exc:
        _log.warning("workflows.crm_event_storm_check_failed", workflow_id=workflow_id,
                     error=type(exc).__name__)
        return "Skipped: the event count could not be read."
    if recent >= CRM_EVENT_RUNS_PER_WINDOW:
        return window_reason
    if daily >= CRM_EVENT_RUNS_PER_DAY:
        return day_reason
    return ""


async def _record_skip(
    org: str, row: Any, source: str, event_type: str, reason: str,
    lost: tuple[str, str, int | None] | None = None,
) -> None:
    """Write ONE ``cancelled`` row for a skipped event in each window, so the
    run history says why a run is missing. Best effort, never raises.

    BRAIN-5f: *lost* is the package, the record and the history row of a change
    that met the condition of the trigger and found no free place. Such a change
    does not come again, so EACH one writes its row, and the row names the three
    ids. It holds no value and no title. BRAIN-5f-3a: the row also holds the code
    of the reason and the key of the match, so one change gives one row, and
    ``record_loss.scan`` tells the owner."""
    from gateway.routes.workflows.service import record_skipped_run

    window = (3600 if reason in (STORM_DAY_REASON, RECORD_DAY_REASON, CAP_REASON)
              else CRM_EVENT_WINDOW_SECONDS)
    ids = {} if lost is None else {
        "package_id": lost[0], "record_id": lost[1], "change_id": lost[2],
        record_loss.WHY: _LOSS_OF.get(reason, record_loss.START)}
    try:
        if lost is None:
            async with _tenant_session(org) as db:
                seen = (await db.execute(text(_SKIP_SEEN_SQL), {
                    "wid": str(row.workflow_id), "err": reason, "secs": window})).scalar() or 0
            if int(seen):
                return
        await record_skipped_run(
            workflow_id=str(row.workflow_id), workflow_name=row.name,
            version=int(row.latest_version), trigger_kind="event",
            trigger_payload={"source": source, "event_type": event_type, **ids},
            reason=reason, organization_id=org, delivery_key=record_loss.key(lost))
    except Exception as exc:
        _log.warning("workflows.event_skip_record_failed", workflow_id=str(row.workflow_id),
                     error=type(exc).__name__)


_EVENT_WORKFLOWS_SQL = """SELECT t.config, w.id AS workflow_id, w.name,
                                  w.owner_email, w.latest_version, w.variables
                             FROM workflow_triggers t
                             JOIN workflows w ON w.id = t.workflow_id
                            WHERE t.kind = 'event' AND t.enabled
                              AND w.status = 'published'
                              AND w.latest_version IS NOT NULL"""


def _candidates(
    rows: Any, source: str, event_type: str, payload: dict[str, Any],
) -> list[Any]:
    """The rows whose trigger matches the event, one for each workflow. One
    event starts one run of a workflow, even when two of its triggers match
    (STU-E3). Pure."""
    candidates: list[Any] = []
    listed: set[str] = set()
    for row in rows:
        config = parse_jsonb(row.config, {}) or {}
        if not event_trigger_matches(config, source, event_type, payload):
            continue
        if str(row.workflow_id) in listed:
            continue
        listed.add(str(row.workflow_id))
        candidates.append(row)
    return candidates


async def _heard(
    org: str, link: tuple[str, str, int | None] | None, source: str, event_type: str,
    payload: dict[str, Any], candidates: list[Any], asked: dict[str, Any], owners: set[str],
) -> list[tuple[Any, dict[str, Any], Any]]:
    """Each one of *candidates* whose author may hear the event, with its version and the
    facts of its pause.

    BRAIN-5f-3a: for a workflow of *asked*, a fault is no "no". Nobody knows if the change
    met its condition, so a write that can have set the field has a row of a lost match. A
    real "no" stays silent. Each other workflow has the reads and the answer of before.

    SHARE-1e: each author who OWNS the app goes into *owners*, on both ways. A fault of
    that question adds nobody, so the workflow starts with the short payload."""
    from gateway.studio import access
    from gateway.studio.preview import STUDIO_EVENT_SOURCES

    if not candidates:
        return []
    # The access of each DISTINCT author, asked once and outside any session: the
    # resolver opens a session of its own.
    held: dict[str, bool] = {}
    plain = [r.owner_email for r in candidates if str(r.workflow_id) not in asked]
    if source in STUDIO_EVENT_SOURCES and plain:
        held = await access.members_holding_studio(plain, org)
    state = await access.members_studio_state(
        [row.owner_email for row, _ in asked.values()], org) if asked else {}
    matches: list[tuple[Any, dict[str, Any], Any]] = []
    #: The workflows of *asked* with no answer yet. Each real answer takes one out, and an
    #: owner without Studio is a "no" already, also when the reads below break.
    unsure = {wid: row for wid, (row, _) in asked.items()
              if state.get(str(row.owner_email or "").strip().lower(), False) is not False}
    fault: Exception | None = None
    try:
        async with _tenant_session(org) as db:
            for row in candidates:
                wid = str(row.workflow_id)
                may: bool | None
                if wid not in asked:
                    may = await _author_may_hear(db, row, source, payload, org, held, owners)
                else:
                    who = str(row.owner_email or "").strip().lower()
                    may = await access.member_reads_state(
                        db, member=who, package_id=payload.get("package_id"),
                        organization_id=org, studio_held=state.get(who, False))
                    if may and who not in owners and await access.member_owns_package(
                            db, member=who, package_id=payload.get("package_id"),
                            studio_held=state.get(who, False)):
                        owners.add(who)
                match = await _event_match(db, row, org, source) if may else None
                if match is not None:
                    matches.append(match)
                elif may is not None:
                    unsure.pop(wid, None)
    except Exception as exc:  # nothing starts, so each match without an answer is lost
        fault = exc
    else:
        for row, _, _ in matches:
            unsure.pop(str(row.workflow_id), None)
    for wid, row in unsure.items():
        if record_loss.key(link) and record_condition.names_field(
                asked[wid][1], payload.get("changed")):
            await _record_skip(
                org, row, source, event_type, record_condition.FAULT_REASON, link)
    if fault is not None:
        raise fault
    return matches


async def _conditions_met(
    org: str, link: tuple[str, str, int | None] | None, source: str, event_type: str,
    payload: dict[str, Any], matches: list[Any], asked: dict[str, Any],
) -> list[Any]:
    """The *matches* that start a run (BRAIN-5f): each workflow outside *asked*,
    and each one of *asked* whose condition the change met. A condition that was
    not met writes no row. One that could not be read starts nothing, and one
    plain row in a window says so, but not for a paused workflow. BRAIN-5f-3a: when
    the read broke and the write named the field, the change is a lost match with a
    row of its own."""
    if not asked:
        return matches
    met = await record_condition.starts(
        org, link, str(payload.get("object") or ""),
        [(str(row.workflow_id), str(row.owner_email or "").strip().lower(),
          asked[str(row.workflow_id)][1])
         for row, _, _ in matches if str(row.workflow_id) in asked])
    out: list[Any] = []
    for match in matches:
        answer = met.get(str(match[0].workflow_id), record_condition.YES)
        if answer == record_condition.YES:
            out.append(match)
        elif answer == record_condition.FAULT and record_condition.names_field(
                asked[str(match[0].workflow_id)][1], payload.get("changed")):
            await _record_skip(
                org, match[0], source, event_type, record_condition.FAULT_REASON, link)
        elif answer != record_condition.NO and not await _event_paused(
                org, str(match[0].workflow_id), match[2]):
            await _record_skip(org, match[0], source, event_type, record_condition.UNREAD_REASON)
    return out


async def _wait_or_skip(
    org: str, row: Any, serialized: dict[str, Any], stored: dict[str, Any], reason: str,
    lost: tuple[str, str, int | None] | None,
) -> None:
    """The change *lost* waits for a place, when its workflow may wait (BRAIN-5f-3b). Else it
    gets the row of a lost match with *reason*. *stored* is the payload of the run."""
    if lost is not None and record_queue.can_wait(org, serialized, lost):
        reason = await record_queue.keep(org, row, stored, lost, reason)
    if reason:
        await _record_skip(org, row, stored["source"], stored["event_type"], reason, lost)


async def _held_back(
    org: str, row: Any, serialized: dict[str, Any], facts: Any, stored: dict[str, Any],
    lost: tuple[str, str, int | None] | None,
) -> bool:
    """True when the match starts no run now: a pause, the limit of 5a or the cap of 5b.
    It writes the row that says why. *lost* names a change that met a condition
    (BRAIN-5f-3a), and only such a change has a row for a pause.

    BRAIN-5f-3b: a change that may wait asks for a place first. So many real approvals at one
    time wait, and they do not meet the limit of 5a."""
    wid, source, event_type = str(row.workflow_id), stored["source"], stored["event_type"]
    if await _event_paused(org, wid, facts):
        if lost is not None:
            await _wait_or_skip(org, row, serialized, stored, PAUSED_REASON, lost)
        return True
    waits = record_queue.can_wait(org, serialized, lost)
    if waits and await record_queue.no_place(org, wid):
        await _wait_or_skip(org, row, serialized, stored, CAP_REASON, lost)
        return True
    reason = await _crm_event_storm(org, wid, source, event_type)
    if not reason and not waits:
        reason = await cap_reason(org, wid, source, event_type, serialized)
    if reason:
        await _record_skip(org, row, source, event_type, reason, lost)
    return bool(reason)


async def _start_failed(
    org: str, row: Any, serialized: dict[str, Any], stored: dict[str, Any],
    lost: tuple[str, str, int | None] | None, exc: Exception,
) -> None:
    """Say why ``start_run`` started nothing. A refused run has a row, or it waits
    (BRAIN-5f-3b). A fault has a row only for a change that met a condition (*lost*,
    BRAIN-5f-3a)."""
    wid, source, event_type = str(row.workflow_id), stored["source"], stored["event_type"]
    if isinstance(exc, RunRejected):
        _log.warning("workflows.event_run_rejected", workflow_id=wid, error=str(exc))
        rush = lost is None or not isinstance(exc, ChannelPostRefused)
        if rush:
            await _wait_or_skip(org, row, serialized, stored, RUSH_REASON, lost)
        else:
            await _record_skip(org, row, source, event_type, START_REASON, lost)
        return
    _log.warning("workflows.event_start_failed", workflow_id=wid,
                 change_id=None if lost is None else lost[2], error=type(exc).__name__)
    if lost is not None:
        await _record_skip(org, row, source, event_type, START_REASON, lost)


async def has_event_workflow(
    db: Any, source: str, event_type: str, payload: dict[str, Any] | None = None,
) -> bool:
    """True when the org that *db* is bound to has at least one published
    workflow with an enabled event trigger that matches the event (WB-46a,
    the fourth fact of rule 5a). It reads in the caller's bound session, and
    RLS keeps the read in that org. It uses the matcher of the door
    (:func:`event_trigger_matches`), so the two never differ."""
    rows = (await db.execute(text(_EVENT_WORKFLOWS_SQL))).fetchall()
    return any(
        event_trigger_matches(parse_jsonb(r.config, {}) or {}, source, event_type, payload)
        for r in rows
    )


async def dispatch_event(
    source: str, event_type: str, payload: dict[str, Any], *,
    delivery_key: str | None = None,
) -> list[dict[str, str]]:
    """Start a run for every published workflow of the bound org that is bound
    to this event.

    Best-effort and never raises — event delivery must not break the webhook
    receivers that call it. Returns ``[{workflow_id, run_id}, …]``.

    WB-46a: *delivery_key* goes to ``start_run`` for each match. A second
    call with the same key starts no second run of a workflow:
    ``start_run`` raises :class:`DuplicateDelivery`, and the door catches it
    for each match. Such a match is in the result with the id of the first
    run and ``duplicate`` ``"true"``, so the caller counts it as a start. One
    duplicate never stops the other matches. ``None``, the default, keeps the
    door as it was.

    STU-D22c-1: a run of a Studio record event names its record. The link
    comes only from ``preview.take_record_link``, which the door's emit set,
    and only for the source ``studio``. ⚠️ Never read a link from *payload*: a
    signed webhook (``routes/agent.py``) can send the source ``studio`` with
    any payload. The take clears the value before a run starts, so the task of
    a run copies no link.
    """
    from gateway.studio.preview import RECORD_EVENT_SOURCE, take_record_link

    taken = take_record_link()  # always taken, so no run task copies it
    link = _checked_link(taken) if source == RECORD_EVENT_SOURCE else None
    started: list[dict[str, str]] = []
    org = current_tenant()
    if not org or not unattended.org_allowed(org):
        _log.info(
            "workflows.event_skipped_no_listed_org",
            source=source,
            event_type=event_type,
            bound=bool(org),
        )
        return started
    try:
        # One short session reads the candidate rows and closes. It never
        # holds a second connection (STU-E3 pool fix).
        async with _tenant_session(org) as db:
            rows = (await db.execute(text(_EVENT_WORKFLOWS_SQL))).fetchall()
        candidates = _candidates(rows, source, event_type, payload)
        # BRAIN-5f: the workflows that hear this change only with a condition. The
        # matcher above refuses their triggers, so an org off the flag starts none.
        asked = record_condition.asked(org, rows, candidates, source, event_type, payload)
        candidates += [row for row, _ in asked.values()]
        owners: set[str] = set()  # who gets the full payload (SHARE-1e)
        matches = await _heard(
            org, link, source, event_type, payload, candidates, asked, owners)
        # The session is closed before `start_run`: the run opens its own. The
        # reads of the conditions have their own sessions too.
        matches = await _conditions_met(org, link, source, event_type, payload, matches, asked)
        for row, serialized, facts in matches:
            lost = link if str(row.workflow_id) in asked else None
            stored = {"source": source, "event_type": event_type,
                      **_payload_for(row, source, payload, owners)}
            if await _held_back(org, row, serialized, facts, stored, lost):
                continue
            try:
                run_id = await start_run(
                    workflow_id=str(row.workflow_id),
                    workflow_name=row.name,
                    version=int(row.latest_version),
                    serialized=serialized,
                    trigger_kind="event",
                    trigger_payload=stored,
                    variables=parse_jsonb(row.variables, {}),
                    started_by=f"event:{source}",
                    organization_id=org,
                    package_id=None if link is None else link[0],
                    record_id=None if link is None else link[1],
                    change_id=None if link is None else link[2],
                    # BRAIN-5f-3a: the key also marks the run of a match.
                    delivery_key=delivery_key or record_loss.key(lost),
                    # WB-46b-1: the WhatsApp consumer passes this source. A
                    # signed agent event can name it too, and it then needs
                    # the UUIDs of a real chat (`for_start`).
                    conversation=(
                        conversation.for_start(
                            serialized, str(row.workflow_id), payload,
                            parse_jsonb(row.config, {}),
                        ) if source == CHANNEL_SOURCE else None
                    ),
                )
                started.append({"workflow_id": str(row.workflow_id), "run_id": run_id})
            except DuplicateDelivery as dup:
                # A replay of the same delivery: the first run stands.
                _log.info("workflows.event_run_duplicate", workflow_id=str(row.workflow_id))
                started.append({"workflow_id": str(row.workflow_id), "run_id": dup.run_id,
                                "duplicate": "true"})
            except ConversationBusy as busy:
                # A run of this chat is live. This is no start and no fault, so
                # the history gets no skipped run. The caller decides.
                _log.info("workflows.event_conversation_busy",
                          workflow_id=str(row.workflow_id), run_id=busy.run_id)
            except Exception as exc:
                # One start that breaks does not stop the other workflows.
                await _start_failed(org, row, serialized, stored, lost, exc)
    except Exception as exc:
        _log.warning(
            "workflows.event_dispatch_failed",
            source=source,
            event_type=event_type,
            error=str(exc)[:160],
        )
    if started:
        _log.info(
            "workflows.event_dispatched",
            source=source,
            event_type=event_type,
            runs=len(started),
        )
    return started

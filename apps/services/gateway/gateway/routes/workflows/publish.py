"""Publish — compile the draft to an immutable version (spec F6, D3).

Publish is the platform-contract choke point (§3.2 rung 3): the graph must
validate against the live capability catalog (agents, ready modules), carry
no credential-shaped strings, and compile cleanly — or nothing is published.
Runs execute versions, never the draft, so editing never breaks in-flight
automations.

AUTHORITY (spec Q3): drafting and test-running need ``feature:workflows``, and
``feature:studio`` too where ``WORKFLOW_STUDIO_GATE_ORGS`` holds the org
(STU-J1-3, ``core.AUTHOR_GATE``) — a draft fires no triggers and its writes
are still broker-held. The four routes here add no ``feature:studio`` and no
``studio:publish`` (owner rule 2, task 1818): they keep the org tier of
``workflows:publish`` until J2 decides a private tier. Publishing
ARMS the thing: webhooks, cron ticks, and event bindings start running it
unattended against production systems. So every endpoint here — publish,
rollback, disable, enable — requires ``workflows:publish`` (seeded to owner/
admin/manager by migration 133). They share it because each one changes what
runs live just as surely as publish does.

This module is also where the spec R2 health window is reset: publish,
rollback, and enable each stamp ``health_since``, which is the instant the
auto-disable policy starts counting failures from (``service.py``).

**Arming one trigger (STB-6c, ``ai_studio.md`` E13c).** The owner decided on
2026-11-13 that arming a trigger on a published workflow needs
``workflows:publish`` (D-number pending). Two doors obey it:

* ``POST /{id}/triggers/{kind}/state`` arms or disarms ONE trigger, under the
  same gate as the four routes above.
* A Save (``PUT /{id}``) calls :func:`refuse_live_arming`. Without the right,
  a Save that arms a trigger gets 403 and writes nothing. The rules:

  1. The rule covers each workflow that has a version: a published one and a
     disabled one. An enable writes only the status, so a trigger that a
     Save armed while the workflow was off goes live with no second look.
     Only a draft that was never published is free of the rule. Its first
     publish needs the right, and the editor saves before it publishes.
  2. A Save replaces the triggers as a whole. A schedule, webhook or event
     trigger that is on in the Save and not on before it is armed. So an
     add, a turn-on, and a config change of a trigger that is on (a new
     cron, a new filter, a new or removed webhook secret) each arm.
  3. Each copy counts. A second trigger with the same config arms.

  A turn-off, a removal, a manual or api trigger, and an unchanged Save arm
  nothing, and need no right.

The scans and the hook door read ``t.enabled AND w.status = 'published'``, and
they run only for an org on ``WORKFLOW_UNATTENDED_ORGS`` (``unattended.py``).
So the route answers ``live: true`` only when all three hold.

**The stop rights (STU-J3c-2, ``ai_studio_rows/J3c.md`` decision 6).**
``/disable`` and ``/enable`` check the right in the body, not in a route
dependency, because the check needs the workflow row. :func:`_stop_gate`
runs before the session. A holder of ``workflows:publish`` passes, with the
org on ``WORKFLOW_STOP_ORGS`` or off it. With the org off the flag, each
other caller gets the 403 of ``require_permission``, as before. With the org
on the flag, :func:`_check_stop_right` reads the locked row first. Then the
owner of the workflow (``owner_email``) and a holder of ``studio:publish``
pass too, and each other member gets 403. A workflow of another org is 404.

With the org on the flag, each real move writes one ``app_audit`` row in the
transaction of the move (``record_app_audit_in``): ``kind='action'``,
``detail.op`` ``workflow.disable`` or ``workflow.enable``, ``detail.subject``
``workflow``, and ``app_id`` the workflow id. A disable of a disabled
workflow and an enable of a live one write no row. A failed insert rolls
the move back. The auto-disable of ``service.py`` writes no row. Fences:
``tests/unit/test_workflows_lifecycle_rls_r8.py`` section 10 and
``tests/unit/test_workflows_author_gate.py``.

**The connections of a trigger (WS-STU I1b, ``ai_studio_rows/I1b.md``).**
Publish, rollback and enable call :func:`refuse_unmet_connection` before
they write. With the org on ``STUDIO_CONNECTION_GATE_ORGS``, a trigger that
names an unmet connection gets 422 ``graph_invalid`` with the code
``needs_connection``. A ``member`` need is checked for the member who
publishes the version. An ``org`` need fails closed until I9b-2. With the
org off, nothing reads the registry.
Fences: ``tests/unit/test_workflows_connections.py`` and
``tests/unit/test_workflows_connections_r8.py``.

**The pause of a live trigger (WS-STU I10b-1, ``ai_studio_rows/I10b.md``).**
The six doors that start a run (schedule, event, hook, manual, agent and
timer) ask :func:`trigger_pause`. It applies the enable rule above, through
the one core :func:`_first_unmet_trigger`, to ``published_by`` of the live
version. So a trigger pauses exactly when an enable of that version refuses.
Each door call computes the pause, and nothing stores it. With the org off
``STUDIO_CONNECTION_GATE_ORGS``, no door sends new SQL.
Fences: ``tests/unit/test_workflows_trigger_pause.py`` and
``tests/unit/test_workflows_trigger_pause_r8.py``.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter
from collections.abc import Iterable
from typing import Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_auth.access import IdentityUnavailable, is_active_member
from acb_common.db import current_tenant
from acb_common.studio_flags import connection_gate_on
from fastapi import Depends, HTTPException
from gateway.package_host import resolve as package_resolve
from gateway.routes.apps._common import record_app_audit_in
from gateway.routes.workflows import stop_flag, unattended
from gateway.routes.workflows.core import (
    _log,
    _tenant_session,
    _uid,
    iso,
    load_workflow_or_404,
    parse_jsonb,
    router,
    studio_write_on,
)
from gateway.routes.workflows.engine.graph import (
    GraphIssue,
    GraphValidationError,
    compile_graph,
    trigger_configs,
    trigger_connection_issues,
    without_pins,
)
from gateway.routes.workflows.service import UNATTENDED_TRIGGERS
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import text

#: The authority to make a workflow live (spec Q3). Named once so the route
#: gate and the catalog's capability probe can never drift apart.
PUBLISH_PERMISSION = "workflows:publish"

#: The ``detail.op`` of the audit row of each stop move (STU-J3c-2).
DISABLE_OP = "workflow.disable"
ENABLE_OP = "workflow.enable"

#: The 403 of a member with the org on the flag who is not the owner and holds
#: none of the two rights.
STOP_REFUSAL = (
    "Only the owner of this workflow, or a member who may publish workflows "
    "or Studio work, can pause it or turn it on."
)

#: The trigger kinds that have a state. A scan or the hook door reads the
#: ``enabled`` flag of each one. A ``manual`` or an ``api`` trigger starts a
#: run only when a member or an agent asks, and no door reads its flag.
ARMABLE_KINDS = UNATTENDED_TRIGGERS

#: The 403 of a Save that would arm a trigger without the right.
ARMING_REFUSAL = (
    "Only a member who may publish workflows can turn on a trigger of a "
    "workflow that has been published. Save it with the trigger off, or ask "
    "a publisher."
)

#: WS-STU I1b. The one sentence of a publish, a rollback or an enable that the
#: connection check refuses. The name has passed the grammar of I1a
#: (``graph.trigger_connection_issues``), so it holds no space, no newline and
#: no character outside ASCII. The code is ``invoke.NEEDS_CONNECTION``.
CONNECTION_REFUSAL = (
    "This workflow names a connection that you do not have: `{name}`. It cannot "
    "publish until that connection exists."
)
#: WS-STU I1b. A ``reconnect`` of a publish: the caller has the row, and the
#: row does not give a scope that the trigger needs.
PUBLISH_RECONNECT = (
    "Your connection `{name}` does not give the access that this workflow needs. "
    "Reconnect it in Integrations, then publish again."
)
#: WS-STU I1b. A rollback: the same two cases, with the verb of a rollback.
ROLLBACK_REFUSAL = (
    "This workflow names a connection that you do not have: `{name}`. It cannot go "
    "back to this version until that connection exists."
)
ROLLBACK_RECONNECT = (
    "Your connection `{name}` does not give the access that this workflow needs. "
    "Reconnect it in Integrations, then go back to this version again."
)
#: WS-STU I1b. An enable checks the rows of the member who published the
#: version, not of the caller. So one sentence covers ``missing`` and
#: ``reconnect``, and it names no member. The caller cannot learn whether
#: that member holds a row.
ENABLE_REFUSAL = (
    "The member who published this version cannot use the connection `{name}`. "
    "Publish this workflow again from an account that can use it."
)
#: WS-STU I1b. An enable whose publisher is no longer an active member of the
#: org. Their rows can stay connected, so the check refuses before the read.
ENABLE_INACTIVE = (
    "The member who published this version is no longer an active member. Publish "
    "this workflow again from your account."
)
#: WS-STU I1b. The 409 of an enable when the database has no row for the live
#: version. The check fails closed, because it cannot read the connections.
MISSING_VERSION = (
    "This workflow has no live version to turn on. Publish it again."
)

#: The sentence of each route for ``missing`` and ``reconnect``.
_ROUTE_TEXT: dict[str, tuple[str, str]] = {
    "publish": (CONNECTION_REFUSAL, PUBLISH_RECONNECT),
    "rollback": (ROLLBACK_REFUSAL, ROLLBACK_RECONNECT),
    "enable": (ENABLE_REFUSAL, ENABLE_REFUSAL),
}


#: WS-STU I1b. Whether the check counts an ``org`` need of a workflow as
#: approved. It is False, so an ``org`` need fails closed with the reason
#: ``org_approval``. The owner decided on 2026-11-14 (task 3169, ``I9.md``
#: points 1 and 2): only a holder of ``studio:publish`` approves an org need,
#: never the publisher of the version, and a version with no approval record
#: fails closed. A workflow has no approval record until I9b-2. Change only
#: this line, and its test ``test_the_org_account_is_not_approved``.
WORKFLOW_ORG_APPROVED = False


def _needs_connection_code() -> str:
    """``routes/studio/invoke.NEEDS_CONNECTION``, the one code of a missing
    connection (WS-STU I1a). The import is late, because the Studio routes
    import this package."""
    from gateway.routes.studio.invoke import NEEDS_CONNECTION

    return NEEDS_CONNECTION


def connection_refusal_text(route: str, reason: str, name: str) -> str:
    """The one sentence of an unmet need of a trigger (WS-STU I1b).

    ``org_approval`` takes ``invoke.ORG_APPROVAL_TEXT``, the sentence of
    I9b-1, on each route, so a caller learns nothing of the rows or the scopes
    of the org account. The spec chose that sentence, and it says "this app".
    ``reconnect`` and ``missing`` take the sentence of *route*
    (:data:`_ROUTE_TEXT`)."""
    from gateway.routes.studio.invoke import ORG_APPROVAL_TEXT

    if reason == package_resolve.REASON_ORG_APPROVAL:
        return str(ORG_APPROVAL_TEXT)
    missing, reconnect = _ROUTE_TEXT[route]
    chosen = reconnect if reason == package_resolve.REASON_RECONNECT else missing
    return chosen.format(name=name)


#: WS-STU I1b. The 503 of an enable when the member read got no database
#: connection in time (``IdentityUnavailable``). The member did nothing wrong,
#: so the answer asks for a retry, as the identity 503 of ``acb_auth.deps``
#: does, and never says that the publisher left.
PUBLISHER_CHECK_UNAVAILABLE = (
    "We could not check the member who published this version. Try again in a moment."
)


async def _member_active(member: str) -> bool:
    """True when *member* is an active member of the bound org now. It asks
    ``acb_auth.access.is_active_member``, the one reader.

    A pool or connect timeout (``IdentityUnavailable``) raises 503 with
    :data:`PUBLISHER_CHECK_UNAVAILABLE` and ``Retry-After``, so the member can
    try again. Each other failure fails closed and answers False.

    ⚠️ The reader opens a second pooled connection while the enable holds the
    lock on the workflow row. The check cannot move before the ``FOR UPDATE``
    read, because the member is ``published_by`` of the latest version, and
    only the locked row names that version. The read is one indexed lookup,
    so the lock waits for a short time only."""
    try:
        return await is_active_member(member, current_tenant())
    except IdentityUnavailable as exc:
        raise HTTPException(status_code=503, detail=PUBLISHER_CHECK_UNAVAILABLE,
                            headers={"Retry-After": "2"}) from exc
    except Exception as exc:
        _log.warning("workflows.publisher_active_failed", error=type(exc).__name__)
        return False


def _graph_invalid(issues: list[GraphIssue]) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"error": "graph_invalid", "issues": [i.as_dict() for i in issues]},
    )


#: WS-STU I10b. The reason of the shared core when the publisher of the
#: version is no longer an active member of the org.
REASON_INACTIVE = "inactive"


def _named_triggers(graph: Any) -> list[tuple[str, dict[str, Any]]]:
    """The trigger nodes of *graph* whose config names a connection. Pure."""
    return [(nid, cfg) for nid, cfg in trigger_configs(graph)
            if isinstance(cfg, dict) and package_resolve.connection_names(cfg) != ()]


async def _first_unmet_trigger(db: Any, triggers: list[tuple[str, dict[str, Any]]],
                               viewer: str, *, active: bool,
                               ) -> tuple[str, str, str] | None:
    """THE one rule of the connections of a live trigger (WS-STU I1b, I10b).

    It answers ``(node id, reason, provider)`` for the first unmet need, or
    None when each need is met. The refusal of :func:`refuse_unmet_connection`
    and the pause of :func:`trigger_pause` both call it, so a trigger pauses
    exactly when an enable of that version refuses.

    *active* is the answer of the member read of *viewer*. False gives
    :data:`REASON_INACTIVE`, with no registry read. Otherwise the met set is
    ``resolve.met_connections`` of *viewer* in the org that *db* binds, and
    the rule is ``resolve.first_unmet_need`` with
    :data:`WORKFLOW_ORG_APPROVED`.
    """
    if not active:
        return triggers[0][0], REASON_INACTIVE, ""
    met = await package_resolve.met_connections(db, viewer=viewer)
    for nid, cfg in triggers:
        unmet = package_resolve.first_unmet_need(cfg, met, org_approved=WORKFLOW_ORG_APPROVED)
        if unmet is not None:
            return nid, unmet[2], unmet[0] or ""
    return None


async def refuse_unmet_connection(db: Any, graph: Any, viewer: str,
                                  route: str = "publish") -> None:
    """422 ``graph_invalid`` when a trigger of *graph* names a connection that
    *viewer* does not meet (WS-STU I1b, ``ai_studio.md`` §8.1 rule 9).

    Publish, rollback and enable call it before they write, because each one
    makes a version live. The rules:

    1. **Dark.** With the bound tenant off ``STUDIO_CONNECTION_GATE_ORGS``
       (``studio_flags.connection_gate_on``), it returns at once and reads
       nothing. The org comes from the session, never from request input.
    2. **No name, no read.** A trigger with no ``connections`` reads nothing.
    3. **The grammar first.** A list that the grammar of I1a refuses gets its
       grammar issues, with no read. An old version can hold such a list,
       because a rollback and an enable do not compile the graph.
    4. **The one read and the one rule.** :func:`_first_unmet_trigger`, the
       shared core of the refusal and the pause (I10b). No second reader
       exists.
    5. **The viewer** is the member who publishes the version: the caller of
       a publish or a rollback, and ``published_by`` of the version that an
       enable makes live. A ``member`` need is met only by a connected row
       of that member.
    6. **The org account** is not approved (:data:`WORKFLOW_ORG_APPROVED`).
       So an ``org`` need always refuses with the sentence of I9b-1, whatever
       the org rows hold.
    7. **An enable** first asks whether *viewer* is still an active member
       (:func:`_member_active`). The rows of a removed member can stay
       connected, so a removed member never meets a need.

    *route* is ``publish``, ``rollback`` or ``enable``, and picks the sentence
    (:func:`connection_refusal_text`).

    The issue has the code ``needs_connection`` and the trigger node id.
    """
    if not connection_gate_on(current_tenant()):
        return
    triggers = _named_triggers(graph)
    if not triggers:
        return
    issues = [i for nid, cfg in triggers for i in trigger_connection_issues(nid, cfg)]
    if issues:
        raise _graph_invalid(issues)
    active = route != "enable" or await _member_active(viewer)
    found = await _first_unmet_trigger(db, triggers, viewer, active=active)
    if found is None:
        return
    nid, reason, name = found
    if reason == REASON_INACTIVE:
        raise _graph_invalid([GraphIssue(_needs_connection_code(), ENABLE_INACTIVE, nid)])
    text_ = connection_refusal_text(route, reason, name)
    raise _graph_invalid([GraphIssue(_needs_connection_code(), text_, nid)])


# ── The pause of a live trigger (WS-STU I10b) ───────────────────────────────

#: WS-STU I10b. The pause of a trigger whose need is ``missing``,
#: ``reconnect`` or ``org_approval``. ``{label}`` is
#: ``connections/labels.provider_label`` of the provider that the trigger
#: config names. It names no member and no account.
PAUSED_TEXT = "Paused: {label} is not connected."
#: WS-STU I10b. The pause of a trigger whose publisher is no longer an active
#: member of the org. It has the meaning of :data:`ENABLE_INACTIVE`.
PAUSED_PUBLISHER_TEXT = (
    "Paused: the member who published this version is no longer an active member. "
    "Publish this workflow again from your account."
)
#: WS-STU I10b. The pause of a trigger whose ``connections`` list the grammar
#: of I1a refuses. An enable refuses such a version too.
PAUSED_INVALID_TEXT = "Paused: the connections of this trigger are not valid."
#: WS-STU I10b. The 409 of the hook door. The caller is outside the org, so
#: the sentence names no provider.
HOOK_PAUSED_TEXT = "This workflow is paused, so it started nothing."
#: WS-STU I10b. The words that the manual door and the agent door add.
NOTHING_RAN = " Nothing ran."
#: WS-STU I10b. The answer of a member door when the check could not run.
PAUSE_CHECK_UNAVAILABLE = (
    "We could not check the connections of this workflow. Try again in a moment. "
    "Nothing ran."
)
#: WS-STU I10b. The reason of the ``cancelled`` row of a schedule tick when
#: the check could not run.
PAUSE_CHECK_SKIPPED = (
    "tick skipped — the connections of this workflow could not be checked"
)
#: WS-STU I10b-2. What a read of a workflow (``GET /workflows/{id}``) and the
#: answer of ``set_trigger_state`` say when the check could not run. The doors
#: fail closed in that state, so the sentence says that nothing runs.
PAUSE_READ_UNAVAILABLE = "We could not check the connections of this workflow."


class PauseUnchecked(Exception):
    """The check of :func:`trigger_pause` could not run: the member read had
    no connection in time, or a read failed. Each door fails closed."""


class PauseFacts:
    """The facts of one live version that :func:`trigger_pause` needs: the
    trigger nodes that name a connection, and ``published_by``."""

    __slots__ = ("published_by", "triggers")

    def __init__(self, triggers: list[tuple[str, dict[str, Any]]], published_by: str) -> None:
        self.triggers = triggers
        self.published_by = published_by


_PAUSE_FACTS_SQL = (
    "SELECT graph, published_by FROM workflow_versions "
    "WHERE workflow_id = :wid AND version = :v"
)


def pause_gate_on(org: str | None) -> bool:
    """True when the org is on ``STUDIO_CONNECTION_GATE_ORGS``. A door that
    must open a session for :func:`pause_facts` asks first, so an org off the
    flag opens no session and sends no SQL."""
    return connection_gate_on(org)


async def pause_facts(db: Any, org: str, workflow_id: str, version: int) -> PauseFacts | None:
    """The facts of version *version* of *workflow_id*, read in the session
    *db* that the door already holds (WS-STU I10b, decision 2a).

    *org* is the org of the workflow row, or the bound tenant of the event
    door, never request input (R5). With *org* off the flag, it answers None
    and sends no SQL. A version whose triggers name no connection answers
    None too, so the check makes no member read and no registry read.
    """
    if not connection_gate_on(org):
        return None
    row = (await db.execute(text(_PAUSE_FACTS_SQL),
                            {"wid": str(workflow_id), "v": int(version)})).fetchone()
    if row is None:
        return None
    triggers = _named_triggers(parse_jsonb(row.graph, {}))
    if not triggers:
        return None
    return PauseFacts(triggers, str(row.published_by or ""))


async def trigger_pause(org: str, facts: PauseFacts | None) -> str | None:
    """The pause sentence of a live trigger, or None when it may run (WS-STU
    I10b, decision 2b). The door calls it with no session open.

    The rule is the rule of an enable (:func:`_first_unmet_trigger`): first
    ``is_active_member`` of ``published_by``, then ``met_connections`` of
    that member in its own ``_tenant_session(org)``. The pause is computed on
    each call and never stored.

    It returns at once, with no SQL, when *org* is off the flag or *facts* is
    None. A fault of a read raises :class:`PauseUnchecked`, and the door
    fails closed.
    """
    if facts is None or not connection_gate_on(org):
        return None
    triggers = facts.triggers
    if not triggers:
        return None
    if any(trigger_connection_issues(nid, cfg) for nid, cfg in triggers):
        return PAUSED_INVALID_TEXT
    try:
        # strict: a read error is a fault (PauseUnchecked), never "the
        # publisher left".
        active = await is_active_member(facts.published_by, org, strict=True)
        async with _tenant_session(org) as db:
            found = await _first_unmet_trigger(db, triggers, facts.published_by,
                                               active=active)
    except Exception as exc:
        raise PauseUnchecked(type(exc).__name__) from exc
    if found is None:
        return None
    _nid, reason, name = found
    if reason == REASON_INACTIVE:
        return PAUSED_PUBLISHER_TEXT
    from gateway.connections.labels import provider_label

    return PAUSED_TEXT.format(label=provider_label(name) if name else "a connection")


async def pause_note(org: str, workflow_id: str, facts: PauseFacts | None) -> str | None:
    """The pause sentence for a read or an arm answer (WS-STU I10b-2), or None.

    The caller holds no session. A fault does not fail the read: it answers
    :data:`PAUSE_READ_UNAVAILABLE` and logs one line that names the workflow
    id only. The sentence has no suffix, because the read is not a run.
    """
    try:
        return await trigger_pause(org, facts)
    except PauseUnchecked:
        _log.warning("workflows.pause_read_unchecked", workflow_id=workflow_id)
        return PAUSE_READ_UNAVAILABLE


#: The issue code of a publish of a channel post in an org that the step does
#: not open (CH-TEAM-2b decision 7).
CHANNEL_POST_OFF = "channel_post_off"


def refuse_channel_post(serialized: Any, organization_id: Any) -> None:
    """422 ``graph_invalid`` with :data:`CHANNEL_POST_OFF` when the run model
    holds a ``channel_post`` node and ``channel_post.org_allowed`` does not
    open the org (CH-TEAM-2b decision 7). The org is the org of the workflow
    row that the member read in the member's own tenant."""
    from gateway.routes.workflows import channel_post

    nodes = channel_post.post_nodes(serialized if isinstance(serialized, dict) else {})
    if not nodes or channel_post.org_allowed(str(organization_id or "")):
        return
    raise HTTPException(
        status_code=422,
        detail={
            "error": "graph_invalid",
            "issues": [
                GraphIssue(
                    CHANNEL_POST_OFF,
                    "Team channel posts are not turned on for this organization, "
                    "so a workflow with a channel post cannot go live.",
                    nid,
                ).as_dict()
                for nid in nodes
            ],
        },
    )


@router.post("/{workflow_id}/publish", dependencies=[require_permission(PUBLISH_PERMISSION)])
async def publish_workflow(
    workflow_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        # FO-61b: a version holds no sample data, in either column.
        graph = without_pins(parse_jsonb(row.graph, {"nodes": [], "edges": []}))
        ready_modules = (
            await db.execute(
                text("SELECT id FROM workflow_modules WHERE status = 'ready'"),
            )
        ).fetchall()
        from gateway.routes.workflows.catalog import known_agent_names, retired_agent_names

        try:
            from gateway.routes.workflows.tools import (
                destructive_action_names,
                tool_arg_schemas,
            )

            # WFC-5: a retired assistant gets `retired_agent`, so no version
            # that names one is published.
            serialized = compile_graph(
                graph,
                known_modules={str(m.id) for m in ready_modules},
                known_agents=known_agent_names(),
                destructive_actions=destructive_action_names(),
                tool_schemas=tool_arg_schemas(),
                retired_agents=retired_agent_names(),
                record_values=studio_write_on(getattr(row, "organization_id", None)),
            )
        except GraphValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "graph_invalid",
                    "issues": [i.as_dict() for i in exc.issues],
                },
            ) from exc
        # WS-STU I1b: after the compile, before the INSERT.
        await refuse_unmet_connection(db, graph, _uid(user))
        # CH-TEAM-2b decision 7: the publish door of the palette gate.
        refuse_channel_post(serialized, getattr(row, "organization_id", None))

        version = int(row.latest_version or 0) + 1
        vrow = (
            await db.execute(
                text(
                    """INSERT INTO workflow_versions
                   (workflow_id, version, serialized, graph, published_by)
                   VALUES (:wid, :v, :serialized ::jsonb, :graph ::jsonb, :by)
                   RETURNING published_at"""
                ),
                {
                    "wid": workflow_id,
                    "v": version,
                    "serialized": json.dumps(serialized, default=str),
                    "graph": json.dumps(graph, default=str),
                    "by": _uid(user),
                },
            )
        ).fetchone()
        await db.execute(
            text(
                """UPDATE workflows SET status = 'published',
                       latest_version = :v, updated_at = now(),
                       disabled_reason = NULL, disabled_at = NULL,
                       health_since = now()
                   WHERE id = :id"""
            ),
            {"id": workflow_id, "v": version},
        )
    return {
        "workflow_id": workflow_id,
        "version": version,
        "published_at": iso(vrow.published_at),
        "status": "published",
    }


@router.post(
    "/{workflow_id}/versions/{version}/rollback",
    dependencies=[require_permission(PUBLISH_PERMISSION)],
)
async def rollback_workflow(
    workflow_id: str,
    version: int,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Rollback = republish an old version (spec F6): copy version N's
    immutable snapshot into a NEW version and make it live.

    Deliberately does NOT re-validate against the current catalog as a gate —
    a rollback is usually an incident response, and version N already passed
    publish validation when it shipped. Catalog drift since then (an agent
    renamed, a module retired) is surfaced as non-blocking ``warnings``
    instead. The draft edit-model (``workflows.graph``) is untouched: runs
    execute versions, never the draft, and unpublished edits must survive.
    """
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        vrow = (
            await db.execute(
                text(
                    "SELECT serialized, graph FROM workflow_versions "
                    "WHERE workflow_id = :wid AND version = :v"
                ),
                {"wid": workflow_id, "v": version},
            )
        ).fetchone()
        if vrow is None:
            raise HTTPException(status_code=404, detail=f"No version {version}")
        latest = int(row.latest_version or 0)
        if version == latest and row.status == "published":
            raise HTTPException(
                status_code=409, detail=f"v{version} is already the live version"
            )
        # WS-STU I1b: a rollback makes the snapshot live, so its trigger
        # connections must be met, as for a publish.
        await refuse_unmet_connection(
            db, parse_jsonb(vrow.graph, {}), _uid(user), route="rollback"
        )
        # CH-TEAM-2b decision 7: a rollback makes the snapshot live too.
        refuse_channel_post(
            parse_jsonb(vrow.serialized, {}), getattr(row, "organization_id", None))
        new_version = latest + 1
        await db.execute(
            text(
                """INSERT INTO workflow_versions
                   (workflow_id, version, serialized, graph, published_by)
                   VALUES (:wid, :v, :serialized ::jsonb, :graph ::jsonb, :by)"""
            ),
            {
                "wid": workflow_id,
                "v": new_version,
                "serialized": json.dumps(parse_jsonb(vrow.serialized, {}), default=str),
                "graph": json.dumps(without_pins(parse_jsonb(vrow.graph, {})), default=str),
                "by": _uid(user),
            },
        )
        await db.execute(
            text(
                """UPDATE workflows SET status = 'published',
                       latest_version = :v, updated_at = now(),
                       disabled_reason = NULL, disabled_at = NULL,
                       health_since = now()
                   WHERE id = :id"""
            ),
            {"id": workflow_id, "v": new_version},
        )
        ready_modules = (
            await db.execute(
                text("SELECT id FROM workflow_modules WHERE status = 'ready'"),
            )
        ).fetchall()

    warnings: list[dict[str, Any]] = []
    try:
        from gateway.routes.workflows.catalog import known_agent_names, retired_agent_names
        from gateway.routes.workflows.engine.graph import validate_graph
        from gateway.routes.workflows.tools import (
                destructive_action_names,
                tool_arg_schemas,
            )

        warnings = [
            i.as_dict()
            for i in validate_graph(
                parse_jsonb(vrow.graph, {"nodes": [], "edges": []}),
                known_modules={str(m.id) for m in ready_modules},
                known_agents=known_agent_names(),
                destructive_actions=destructive_action_names(),
                tool_schemas=tool_arg_schemas(),
                retired_agents=retired_agent_names(),
                record_values=studio_write_on(getattr(row, "organization_id", None)),
            )
        ]
    except Exception:  # warnings are advisory — never fail a rollback over them
        warnings = []
    return {
        "workflow_id": workflow_id,
        "version": new_version,
        "rolled_back_to": version,
        "status": "published",
        "warnings": warnings,
    }


# ── The stop rights (STU-J3c-2) ──────────────────────────────────────────────

#: The workflow row, locked until the commit. A second stop move waits, then
#: reads the status that the first move wrote, so one real move writes one
#: audit row.
_LOCK_SQL = "SELECT * FROM workflows WHERE id = :id FOR UPDATE"


def _stop_gate(user: UserContext) -> bool:
    """The check of ``/disable`` and ``/enable`` before the session.

    Answers True when the org is on ``WORKFLOW_STOP_ORGS``: then the route
    reads the row, calls :func:`_check_stop_right`, and writes the audit row.
    With the org off the flag, a caller without ``workflows:publish`` gets the
    401 or the 403 of ``require_permission``, as before J3c-2. The org comes
    from the session, never from request input (R5).
    """
    if not user.email:
        raise HTTPException(status_code=401, detail="Authentication required")
    stop_on = stop_flag.stop_on(user.organization_id)
    if not stop_on and not user.has_permission(PUBLISH_PERMISSION):
        raise HTTPException(
            status_code=403,
            detail=f"Forbidden: missing permission(s) {[PUBLISH_PERMISSION]}.",
        )
    return stop_on


def _is_owner(row: Any, user: UserContext) -> bool:
    """True when the caller is ``owner_email`` of the workflow. The compare
    ignores case and outer spaces, as ``crud._is_author`` does."""
    return str(row.owner_email or "").strip().lower() == str(user.email or "").strip().lower()


def _stop_right() -> str:
    """The Studio right that also stops a workflow, with the org on the flag.

    It is ``routes/studio/packages.SHARE_RIGHT``, the one name of
    ``studio:publish``, so no file of ``routes/workflows`` names a Studio
    right by hand (``test_workflows_author_gate.py``). The import is late,
    because the Studio routes import this package.
    """
    from gateway.routes.studio.packages import SHARE_RIGHT

    return SHARE_RIGHT


def _check_stop_right(user: UserContext, row: Any) -> None:
    """403 unless the caller is the owner of *row* or holds one of the two rights.

    The route calls it only with the org on the flag, after the locked read.
    So a workflow of another org answers 404 first.
    """
    if (user.has_permission(PUBLISH_PERMISSION) or user.has_permission(_stop_right())
            or _is_owner(row, user)):
        return
    raise HTTPException(status_code=403, detail=STOP_REFUSAL)


async def _lock_workflow_or_404(db: Any, workflow_id: str) -> Any:
    row = (await db.execute(text(_LOCK_SQL), {"id": workflow_id})).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return row


async def _audit_stop(db: Any, user: UserContext, workflow_id: str, op: str,
                      version: Any) -> None:
    """The audit row of one stop move, in the transaction of the move. It
    raises on a failure, so the move rolls back."""
    await record_app_audit_in(
        db, app_id=str(workflow_id), user_email=_uid(user), kind="action",
        detail={"op": op, "subject": "workflow"},
        app_version=int(version) if version else None)


@router.post("/{workflow_id}/disable")
async def disable_workflow(
    workflow_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Stop all triggers firing without deleting anything (spec R2).

    The reason is recorded the same way the auto-disable policy records its
    own, so the gallery answers "why is this off?" identically whether a human
    or the platform switched it off.

    The right is checked in the body (STU-J3c-2): :func:`_stop_gate`, then
    :func:`_check_stop_right` with the org on ``WORKFLOW_STOP_ORGS``.
    """
    stop_on = _stop_gate(user)
    async with _tenant_session() as db:
        row = await _lock_workflow_or_404(db, workflow_id)
        if stop_on:
            _check_stop_right(user, row)
        reason = f"Disabled by {_uid(user)}"
        await db.execute(
            text(
                """UPDATE workflows SET status = 'disabled',
                       disabled_reason = :reason, disabled_at = now(),
                       updated_at = now()
                   WHERE id = :id"""
            ),
            {"id": workflow_id, "reason": reason},
        )
        # A disable of a disabled workflow writes its reason again, as
        # before J3c-2. It moves nothing, so it writes no audit row.
        if stop_on and row.status != "disabled":
            await _audit_stop(db, user, workflow_id, DISABLE_OP, row.latest_version)
    return {"workflow_id": workflow_id, "status": "disabled", "disabled_reason": reason}


@router.post("/{workflow_id}/enable")
async def enable_workflow(
    workflow_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Put a disabled workflow back on its existing live version (spec R2).

    The recovery half of disable — and of the auto-disable policy, which is
    only a defensible thing to ship because getting back out of it is one
    click. Publishing would also re-enable, but it would mint a pointless new
    version when the fix was upstream (a credential rotated, an API back up)
    and nothing in the graph changed.

    Resetting ``health_since`` is what makes re-enabling stick: the failures
    that tripped the policy are still the newest rows in ``workflow_runs``, so
    without a fresh window the very next failure would re-disable immediately.
    It carries the same authority as publish because it arms the automation
    just as surely. With the org on ``WORKFLOW_STOP_ORGS``, the owner and a
    holder of ``studio:publish`` may enable too (STU-J3c-2, decision 6E).
    """
    stop_on = _stop_gate(user)
    async with _tenant_session() as db:
        row = await _lock_workflow_or_404(db, workflow_id)
        if stop_on:
            _check_stop_right(user, row)
        if not row.latest_version:
            raise HTTPException(
                status_code=409,
                detail="Workflow has never been published — publish it instead",
            )
        if row.status == "published":
            return {
                "workflow_id": workflow_id,
                "status": "published",
                "version": int(row.latest_version),
                "already_live": True,
            }
        if connection_gate_on(current_tenant()):
            # WS-STU I1b: an enable makes the latest version live again, so
            # the trigger connections of that snapshot must be met, for the
            # member who published it. A missing version fails closed.
            snap = (
                await db.execute(
                    text(
                        "SELECT graph, published_by FROM workflow_versions "
                        "WHERE workflow_id = :wid AND version = :v"
                    ),
                    {"wid": workflow_id, "v": int(row.latest_version)},
                )
            ).fetchone()
            if snap is None:
                raise HTTPException(status_code=409, detail=MISSING_VERSION)
            await refuse_unmet_connection(
                db, parse_jsonb(snap.graph, {}), str(snap.published_by or ""), route="enable"
            )
        await db.execute(
            text(
                """UPDATE workflows SET status = 'published',
                       disabled_reason = NULL, disabled_at = NULL,
                       health_since = now(), updated_at = now()
                   WHERE id = :id"""
            ),
            {"id": workflow_id},
        )
        if stop_on:
            await _audit_stop(db, user, workflow_id, ENABLE_OP, row.latest_version)
    _log.info("workflows.re_enabled", workflow_id=workflow_id, by=_uid(user))
    return {
        "workflow_id": workflow_id,
        "status": "published",
        "version": int(row.latest_version),
        "already_live": False,
    }


# ── Arming one trigger (STB-6c) ──────────────────────────────────────────────


def _armed(triggers: Iterable[tuple[str, Any, bool]]) -> Counter[tuple[str, str]]:
    """The enabled triggers of :data:`ARMABLE_KINDS`, one key for each copy.

    The kind and the config identify a trigger, as in the E3 rule of
    ``crud._studio_event_keys``.
    """
    return Counter(
        (str(kind), json.dumps(config or {}, sort_keys=True, default=str))
        for kind, config, enabled in triggers
        if enabled and kind in ARMABLE_KINDS
    )


def arms_a_live_trigger(
    old: Iterable[tuple[str, Any, bool]], new: Iterable[tuple[str, Any, bool]]
) -> bool:
    """True when *new* holds an enabled armable trigger that *old* does not hold.

    Each item is ``(kind, config, enabled)``. A Save replaces the triggers as a
    whole, so an add, a turn-on, a config change of an enabled trigger and a
    second copy of one each arm a trigger. A turn-off, a removal and a
    ``manual`` or ``api`` trigger arm nothing.
    """
    return bool(_armed(new) - _armed(old))


def refuse_live_arming(
    user: UserContext,
    latest_version: int | None,
    old: Iterable[tuple[str, Any, bool]],
    new: Iterable[tuple[str, Any, bool]],
) -> None:
    """403 when a Save arms a trigger of a workflow that has a version, and the
    caller does not hold :data:`PUBLISH_PERMISSION`.

    ``crud.update_workflow`` calls it before it writes. The rule covers a
    published AND a disabled workflow. An enable of a disabled workflow
    writes only its status, so it would make an armed trigger live with no
    second look. Only a draft that was never published passes. Its first
    publish needs the right, and the editor saves before it publishes.
    The check reads the right only when the Save arms a trigger, so every
    other Save is unchanged.
    """
    if not latest_version or not arms_a_live_trigger(old, new):
        return
    if user.has_permission(PUBLISH_PERMISSION):
        return
    raise HTTPException(status_code=403, detail=ARMING_REFUSAL)


class TriggerState(BaseModel):
    """The body of ``POST /{id}/triggers/{kind}/state``.

    ``trigger_id`` is the ``id`` of one trigger in ``GET /workflows/{id}``. It
    is needed only when the workflow holds more than one trigger of the kind.
    A Save gives each trigger a new id, so a stale id gets 404 and arms
    nothing.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool
    trigger_id: uuid.UUID | None = None


def _pick_trigger(rows: list[Any], kind: str, trigger_id: uuid.UUID | None) -> Any:
    """The one trigger of *kind* that the request names, or a plain refusal."""
    of_kind = [r for r in rows if r.kind == kind]
    if trigger_id is not None:
        for r in of_kind:
            if str(r.id).lower() == str(trigger_id).lower():
                return r
        raise HTTPException(
            status_code=404,
            detail=(
                f"This workflow has no {kind} trigger with that id. A save gives "
                "each trigger a new id, so read the workflow again."
            ),
        )
    if not of_kind:
        raise HTTPException(status_code=404, detail=f"This workflow has no {kind} trigger.")
    if len(of_kind) > 1:
        raise HTTPException(
            status_code=409,
            detail=(
                f"This workflow has {len(of_kind)} {kind} triggers. Name one with "
                "trigger_id, from the triggers of the workflow."
            ),
        )
    return of_kind[0]


#: The write of one trigger. Each names the workflow and the kind too, so a
#: trigger of another workflow or kind never changes.
_SET_STATE_SQL = (
    "UPDATE workflow_triggers SET enabled = :on "
    "WHERE id = :tid AND workflow_id = :wid AND kind = :kind RETURNING id"
)
#: A schedule that turns on loses its old baseline. The next scan sets a new
#: one (``scheduler._claim_baseline``), so no catch-up tick fires.
_ARM_SCHEDULE_SQL = (
    "UPDATE workflow_triggers SET enabled = :on, last_fired_at = NULL "
    "WHERE id = :tid AND workflow_id = :wid AND kind = :kind RETURNING id"
)


def _state_note(enabled: bool, status: str | None, org_listed: bool) -> str:
    """One plain sentence on what the new state does."""
    if not enabled:
        return "The trigger is off. It starts nothing."
    if status == "published" and org_listed:
        return "The trigger is on, and the workflow is published, so the trigger is live."
    if status == "published":
        return (
            "The trigger is armed, but this organization does not run workflows "
            "without a person yet. It starts nothing until that is turned on."
        )
    if status == "disabled":
        return (
            "The trigger is on, but the workflow is disabled. It starts nothing "
            "until the workflow is enabled."
        )
    return (
        "The trigger is on, but the workflow is not published. It starts nothing "
        "until the workflow is published."
    )


@router.post(
    "/{workflow_id}/triggers/{kind}/state",
    dependencies=[require_permission(PUBLISH_PERMISSION)],
)
async def set_trigger_state(
    workflow_id: str,
    kind: str,
    body: TriggerState,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Arm or disarm ONE trigger of a workflow, and leave the others alone.

    * **The gate** is ``workflows:publish``, as for the four routes above
      (owner decision of 2026-11-13). The org is the bound session's, so the
      workflow of another org is 404 under RLS.
    * **The kind** must be one of :data:`ARMABLE_KINDS`. A ``manual`` or an
      ``api`` trigger is always available, so it gets 422.
    * **One trigger.** With one trigger of the kind, no ``trigger_id`` is
      needed. With two or more, the body must name one, or the answer is 409.
    * **The E3 rule.** Only the author of the workflow may turn on a Studio
      record trigger (``crud._refuse_foreign_studio_trigger``). A turn-off is
      open to each holder of the right.
    * **A draft or a disabled workflow.** The route writes the flag, and the
      answer says ``live: false`` with a ``note``. The scans read
      ``t.enabled AND w.status = 'published'``, so nothing starts until a
      publish or an enable.
    * **An org off ``WORKFLOW_UNATTENDED_ORGS``.** No door starts a run there
      (``unattended.org_allowed``, the one reader). So ``live`` is false, and
      the ``note`` says that the org does not run workflows without a person.
    * **A schedule** that turns on loses its old ``last_fired_at``. The next
      scan sets a new baseline, as for a new schedule. So it never fires a
      catch-up tick for the time it was off.

    The answer is the new state of the trigger. It never holds the config,
    because a webhook config holds its secret, and it never holds the hook
    token.
    """
    # A lazy import: crud registers the `/{workflow_id}` routes, and the
    # package `__init__` fixes the order of registration.
    from gateway.routes.workflows.crud import (
        TRIGGER_KINDS,
        TriggerSpec,
        _is_author,
        _refuse_foreign_studio_trigger,
    )

    if kind not in TRIGGER_KINDS:
        raise HTTPException(status_code=422, detail=f"Unknown trigger kind '{kind}'")
    if kind not in ARMABLE_KINDS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"A {kind} trigger is always available, so it has no on or off "
                "state. Only a schedule, webhook or event trigger has one."
            ),
        )
    facts: PauseFacts | None = None
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        # Lock every trigger of the workflow, then the workflow row: the same
        # order as a Save, so the two cannot deadlock.
        rows = (
            await db.execute(
                text(
                    "SELECT id, kind, config, enabled FROM workflow_triggers "
                    "WHERE workflow_id = :wid ORDER BY created_at, id FOR UPDATE"
                ),
                {"wid": workflow_id},
            )
        ).fetchall()
        target = _pick_trigger(rows, kind, body.trigger_id)
        changed = bool(target.enabled) != body.enabled
        if changed and body.enabled and not _is_author(row, user):
            await _refuse_foreign_studio_trigger(
                db,
                workflow_id,
                [
                    TriggerSpec(
                        kind=r.kind,
                        config=parse_jsonb(r.config, {}) or {},
                        enabled=True if r.id == target.id else bool(r.enabled),
                    )
                    for r in rows
                ],
            )
        if changed:
            sql = _ARM_SCHEDULE_SQL if kind == "schedule" and body.enabled else _SET_STATE_SQL
            done = (
                await db.execute(
                    text(sql),
                    {"on": body.enabled, "tid": target.id, "wid": workflow_id, "kind": kind},
                )
            ).fetchone()
            if done is None:  # the row lock makes this unreachable. It fails closed.
                raise HTTPException(
                    status_code=409,
                    detail="The triggers of this workflow changed. Read the workflow again.",
                )
            await db.execute(
                text("UPDATE workflows SET updated_at = now() WHERE id = :id"),
                {"id": workflow_id},
            )
        # WS-STU I10b-2: read the facts of the live version in this session
        # only when the answer could say `live: true`. The org is the org of
        # the row (R5). A turn-off, a draft and an off org read nothing.
        if (
            body.enabled
            and row.status == "published"
            and row.latest_version
            and unattended.org_allowed(str(row.organization_id or ""))
        ):
            facts = await pause_facts(
                db, str(row.organization_id), workflow_id, int(row.latest_version)
            )
    if changed:
        _log.info(
            "workflows.trigger_state",
            workflow_id=workflow_id,
            trigger_id=str(target.id),
            kind=kind,
            enabled=body.enabled,
            by=_uid(user),
        )
    # The org of the row that RLS let this session read. The doors ask the
    # same list for the same org before they start a run.
    org_listed = unattended.org_allowed(str(row.organization_id or ""))
    live = bool(
        body.enabled and row.status == "published" and row.latest_version and org_listed
    )
    note = _state_note(body.enabled, row.status, org_listed)
    if live:
        # WS-STU I10b-2: the check runs with no session open. The pause is
        # computed here and never stored (D3).
        paused = await pause_note(str(row.organization_id), workflow_id, facts)
        if paused is not None:
            live, note = False, paused
    return {
        "workflow_id": workflow_id,
        "trigger_id": str(target.id),
        "kind": kind,
        "enabled": body.enabled,
        "changed": changed,
        "workflow_status": row.status,
        "live": live,
        "note": note,
    }

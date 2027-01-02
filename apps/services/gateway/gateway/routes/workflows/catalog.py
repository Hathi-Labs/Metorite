"""The node palette catalog — served, never hard-coded (spec F3, D7).

Integrations come from ``acb_skills``'s registry with a live availability
probe, tools from the workflow tool registry, modules from the org module
library. The palette can only offer what the platform has.

**One AI step (WFC-2, D223, ``ai_studio.md`` §14).** The palette, the
search and the Copilot offer ONE agent step, "Ask Mira": the ``orchestrator``
agent of the live registry, under a member label. No specialist and no dynamic
agent is offered.

**The retired assistants leave the workflows (WFC-5, D242 item 6a).** A
workflow ACCEPTS Ask Mira and the org's own dynamic agents
(``known_agent_names()``), and no name of ``retired_agent_names()``. Validate,
Save, publish and a draft run refuse such a node with ``retired_agent``, and
a run of a stored version fails that step (``service._agent_runner``).
Fence: ``tests/unit/test_workflows_catalog_offer.py``.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from fastapi import Depends
from gateway.routes.workflows.core import (
    _log,
    _tenant_session,
    iso,
    router,
    studio_write_on,
)
from gateway.routes.workflows.engine.graph import NODE_TYPES
from gateway.routes.workflows.engine.handlers import own_timeout_max
from gateway.routes.workflows.engine.safe import takes_pin
from gateway.routes.workflows.tools import list_tools
from sqlalchemy import text

#: The one agent that a workflow offers (WFC-2). The runtime name stays
#: ``orchestrator``, so a node runs the same agent as before. The member sees
#: the label only.
ASK_MIRA_AGENT = "orchestrator"
ASK_MIRA_LABEL = "Ask Mira"
#: Member words. No product name of another vendor, and no model or tier name.
ASK_MIRA_DESCRIPTION = branded(
    "Give Mira, the Metorite assistant, a message about the data of this run. "
    "Mira can sort, sum up, decide or draft text. The answer goes to the next step."
)
#: The agent names that a member or the Copilot may put in a NEW node.
OFFERED_AGENTS = frozenset({ASK_MIRA_AGENT})

#: The step types whose form offers a time limit (FO-W3, ``workflows_app.md``
#: §16.4). The other types that take one end in at most a few seconds.
TIMED_STEP_TYPES = ("agent", "tool", "module")

#: Static metadata for the non-capability node types (Logic / Output).
NODE_TYPE_META = [
    {
        "type": "trigger",
        "category": "trigger",
        "label": "Trigger",
        "description": "Where the workflow starts: manual, webhook, schedule, or event.",
    },
    {
        "type": "agent",
        "category": "agent",
        "label": ASK_MIRA_LABEL,
        "description": ASK_MIRA_DESCRIPTION,
    },
    {
        "type": "tool",
        "category": "tool",
        "label": "Integration action",
        "description": "Invoke a typed integration action or HTTP request.",
    },
    {
        "type": "module",
        "category": "module",
        "label": "Module",
        "description": "Run a Module Studio code module (pure transform).",
    },
    {
        "type": "condition",
        "category": "logic",
        "label": "Condition",
        "description": "Branch on a comparison — true/false handles.",
    },
    {
        "type": "set",
        "category": "logic",
        "label": "Set variables",
        "description": "Assign values into the run's variables.",
    },
    {
        "type": "approval",
        "category": "logic",
        "label": "Human approval",
        "description": (
            "Pause the run until a human approves it in the approvals inbox. "
            "Required upstream of any write action."
        ),
    },
    {
        "type": "wait",
        "category": "logic",
        "label": "Wait",
        "description": (
            "Pause for a duration before continuing — seconds to days. "
            "Long waits survive restarts; the scheduler resumes them."
        ),
    },
    {
        # STU-E4 built the node, and WFC-4a-1 offers it. The words are plain,
        # because the palette search and the Copilot shortlist show them.
        "type": "human_step",
        "category": "logic",
        "label": "Human step",
        "description": (
            "Give one member a task, and pause the run until the task is done. "
            "The person, the title and the description are fixed words: the "
            "step cannot read data from earlier steps."
        ),
    },
    {
        "type": "pm_task",
        "category": "action",
        "label": "Update task (Projects)",
        "description": (
            "Set fields on a task in the Projects app: title, description, "
            "importance, dates, or its status by lane name. This step cannot "
            "run yet: a run does not check which tasks a member can see."
        ),
    },
    {
        "type": "pm_lifecycle",
        "category": "action",
        "label": "Lifecycle sweep (Projects)",
        "description": (
            "Archive long-closed tasks and close stale ones, per each root "
            "project's lifecycle policy (archive/close months and timezone "
            "live on the project — projects with no policy are untouched). "
            "This step cannot run yet: a run does not check which tasks a "
            "member can see."
        ),
    },
    {
        "type": "output",
        "category": "output",
        "label": "Output",
        "description": "Yield the run's result.",
    },
]

#: The node types that the palette search and the Copilot shortlist do NOT
#: offer (WFC-4a-1, ``ai_studio.md`` §14). The data stays: each type stays in
#: ``NODE_TYPE_META`` and in ``graph.NODE_TYPES``, so a stored graph still draws,
#: validates and publishes as before. ``pm_task`` and ``pm_lifecycle`` cannot
#: run (``service._MEMBER_BLIND_WRITE_TYPES``: every run door refuses them).
#: ``studio_write`` has a form for the owner of the workflow only. The palette
#: search of that owner finds it through :func:`search_steps_for` (BRAIN-5c).
#: The Copilot shortlist does not. The Copilot prompt forbids the
#: two task types by name. Fence: ``tests/unit/test_workflows_node_offer.py``.
#: CH-TEAM-2b: ``channel_post`` is never in the search or the Copilot
#: shortlist. The catalog lists :data:`CHANNEL_POST_META` only for an org of
#: ``channel_post.org_allowed`` (:func:`node_types_for`).
UNOFFERED_NODE_TYPES = frozenset({"pm_task", "pm_lifecycle", "studio_write", "channel_post", "wait_for_message"})

#: The palette entry of the channel post (CH-TEAM-2b decision 7). It is not in
#: :data:`NODE_TYPE_META`, so the search never offers it. Only
#: :func:`node_types_for` adds it, and only for an org that the step opens.
CHANNEL_POST_META: dict[str, str] = {
    "type": "channel_post",
    "category": "action",
    "label": "Post to a team channel",
    "description": (
        "Post a fixed text, with links to records, to a team channel. Put a "
        "Human approval node directly above it: the owner of the workflow "
        "approves each post. The text takes no values from other steps."
    ),
}


#: The palette entry of the node that waits for a WhatsApp message (WB-46b-1).
#: It follows the pattern of :data:`CHANNEL_POST_META`: only an org on
#: ``WHATSAPP_CHANNEL_EVENTS_ORGS`` gets it, as it gets the topic
#: :data:`CHANNEL_EVENT_TOPIC`. The search and the Copilot never offer it.
WAIT_FOR_MESSAGE_META: dict[str, str] = {
    "type": "wait_for_message",
    "category": "logic",
    "label": "Wait for a message",
    "description": (
        "Pause the run until the same person sends the next WhatsApp message. "
        "The run ends when no message comes in the idle time of the trigger."
    ),
}


def node_types_for(organization_id: str | None) -> list[dict[str, str]]:
    """The node types of the palette of one org (CH-TEAM-2b decision 7).

    :data:`NODE_TYPE_META`, plus :data:`CHANNEL_POST_META` only when
    ``channel_post.org_allowed`` opens the org, and
    :data:`WAIT_FOR_MESSAGE_META` only for an org with the channel events. The
    org is the session's, never request input."""
    from gateway.routes.whatsapp.org_events import channel_events_enabled
    from gateway.routes.workflows.channel_post import org_allowed

    types = list(NODE_TYPE_META)
    if org_allowed(organization_id):
        types.append(CHANNEL_POST_META)
    if channel_events_enabled(organization_id):
        types.append(WAIT_FOR_MESSAGE_META)
    return types

#: The palette search rows of the pair "approval, then a Studio write" (BRAIN-5c).
#: ``studio_write`` stays in :data:`UNOFFERED_NODE_TYPES`, so the Copilot never
#: gets it. Only :func:`search_steps_for` gives these rows, and only to the editor.
#: The keys are the drops of ``NodePalette.tsx``, and no key is a node type.
RECORD_WRITE_STEPS: list[dict[str, str]] = [
    {
        "type": "studio_write.create",
        "category": "tool",
        "label": "Add a record",
        "description": "Write a new record in a Studio app, after you approve it.",
    },
    {
        "type": "studio_write.update",
        "category": "tool",
        "label": "Change a record",
        "description": "Write a change to a record in a Studio app, after you approve it.",
    },
]


def search_steps_for(organization_id: str | None) -> list[dict[str, str]]:
    """The extra steps of the palette search of one org (BRAIN-5c). Empty with
    ``WORKFLOW_STUDIO_WRITE_ORGS`` off. The org is the session's (R5)."""
    return list(RECORD_WRITE_STEPS) if studio_write_on(organization_id) else []


def record_write_for(organization_id: str | None) -> dict[str, Any] | None:
    """What the editor says about a Studio write of a record change, or None
    with ``WORKFLOW_STUDIO_WRITE_ORGS`` off (BRAIN-5c).

    ``open_cards_max`` is the cap of open cards. ``blocked`` is the plain
    sentence of the first other switch that is off, or None when the step can
    run. ``secret_names`` holds the words that make a field key a secret, whole
    parts and pairs: a card never shows such a value, so the run stops there.
    ``values`` says which fields of the record a step can take (BRAIN-5d-2,
    ``record_values.offer``), and ``condition`` which field a trigger can test
    (BRAIN-5f-2, ``record_condition.offer``). Those modules own each word, so the editor says
    what a run says. This is the offer and no check: each run and each write asks again."""
    # Late: they import service seams.
    from gateway.routes.workflows import record_condition, record_values, record_write

    if not studio_write_on(organization_id):
        return None
    code = record_write.flag_refusal(str(organization_id))
    return {
        "open_cards_max": record_write.OPEN_CARDS_MAX,
        "blocked": None if code is None else record_write.WORDS[code],
        "secret_names": {"parts": sorted(record_write._SECRET_PARTS),
                         "pairs": list(record_write._SECRET_PAIRS)},
        "values": record_values.offer(),
        "condition": record_condition.offer(),
    }


#: The topics a workflow can bind an event trigger to: the `pm.*` events
#: (WS-27f) and the core app events (STU-E12a, `people.person.updated`, and
#: CRM-FORMS S3b, `crm.form.submitted`).
#: Served rather than typed from memory — an editor offering a topic the app
#: does not emit is a trigger that silently never fires (D7, the same rule the
#: agent and integration lists already follow).
EVENT_TOPICS = [
    {"source": "projects", "event_type": "pm.task.created", "label": "Task created"},
    {"source": "projects", "event_type": "pm.task.updated", "label": "Task updated"},
    {
        "source": "projects",
        "event_type": "pm.task.status_changed",
        "label": "Task status changed",
    },
    {"source": "projects", "event_type": "pm.task.assigned", "label": "Task assigned"},
    {"source": "projects", "event_type": "pm.task.moved", "label": "Task moved"},
    {"source": "projects", "event_type": "pm.task.deleted", "label": "Task deleted"},
    {
        "source": "projects",
        "event_type": "pm.task.comment_added",
        "label": "Comment added to a task",
    },
    {"source": "projects", "event_type": "pm.project.created", "label": "Project created"},
    {"source": "projects", "event_type": "pm.project.updated", "label": "Project updated"},
    {"source": "projects", "event_type": "pm.project.moved", "label": "Project moved"},
    {"source": "projects", "event_type": "pm.project.deleted", "label": "Project deleted"},
    {"source": "people", "event_type": "people.person.updated", "label": "Person updated"},
    {"source": "crm", "event_type": "crm.form.submitted", "label": "Form submitted"},
]

#: The five CRM record events (CRX 4b). Like the WhatsApp topic, :func:`event_topics`
#: serves them only to an org on ``CORE_EVENTS_ORGS``, because an org off the
#: flag never gets the event and a published workflow would wait for ever.
CRM_RECORD_TOPICS = [
    {"source": "crm", "event_type": "crm.lead.created", "label": "Lead made"},
    {"source": "crm", "event_type": "crm.deal.created", "label": "Deal made"},
    {"source": "crm", "event_type": "crm.deal.stage_changed", "label": "Deal changed stage"},
    {"source": "crm", "event_type": "crm.deal.won", "label": "Deal won"},
    {"source": "crm", "event_type": "crm.deal.lost", "label": "Deal lost"},
]

#: The old name of the one list, kept for a reader that still imports it.
PM_EVENT_TOPICS = EVENT_TOPICS

#: The source and the event type of a message on an org WhatsApp number
#: (WS-WB WB-46a, ``whatsapp_bots.md`` §14.3 WB-46). Only the hand-over
#: consumer (``routes/whatsapp/org_handover.py``, rule 5a) passes this source
#: to ``triggers.dispatch_event``.
CHANNEL_SOURCE = "whatsapp"
CHANNEL_EVENT_TYPE = "channel.message"

#: The topic of a WhatsApp message. It is NOT in :data:`EVENT_TOPICS`, and no
#: bus emit site sends it. :func:`event_topics` serves it only to an org on
#: ``WHATSAPP_CHANNEL_EVENTS_ORGS``.
CHANNEL_EVENT_TOPIC = {
    "source": CHANNEL_SOURCE,
    "event_type": CHANNEL_EVENT_TYPE,
    "label": "WhatsApp message received",
}


def event_topics(organization_id: str | None) -> list[dict[str, str]]:
    """The event topics that the editor of *organization_id* offers.

    With ``WHATSAPP_CHANNEL_EVENTS_ORGS`` off for the org, this is
    :data:`EVENT_TOPICS`, the same object as before WB-46a. On, the list
    ends with :data:`CHANNEL_EVENT_TOPIC`. The org comes from the session of
    the caller, never from input."""
    from gateway.core_events import core_events_allowed
    from gateway.routes.whatsapp.org_events import channel_events_enabled

    topics = EVENT_TOPICS
    if core_events_allowed(organization_id):
        topics = [*topics, *CRM_RECORD_TOPICS]
    if channel_events_enabled(organization_id):
        return [*topics, CHANNEL_EVENT_TOPIC]
    return topics

CONDITION_OPS = [
    "equals",
    "not_equals",
    "contains",
    "not_contains",
    "gt",
    "gte",
    "lt",
    "lte",
    "is_empty",
    "not_empty",
    "truthy",
]


def retired_agent_names() -> frozenset[str]:
    """The names that a workflow refuses: ``_AGENT_REGISTRY`` less
    ``OFFERED_AGENTS`` (WFC-5, owner 2026-11-30).

    Derived, never copied. A dynamic agent of the org is never in it. The
    import is NOT failure-tolerant: a caller that cannot read the registry
    must refuse the node, never run it. The inspector's copy is
    ``RETIRED_AGENT_NAMES`` in the workflows ``types.ts``. Fence:
    ``tests/unit/test_workflows_catalog_offer.py``.
    """
    from gateway.routes.agent import _AGENT_REGISTRY

    registry = frozenset(str(a.get("name")) for a in _AGENT_REGISTRY if a.get("name"))
    return registry - OFFERED_AGENTS


def known_agent_names() -> set[str]:
    """The agent names that a workflow ACCEPTS: Ask Mira and the org's own
    dynamic agents, with no retired name (WFC-5).

    Accept is not offer: the palette and the Copilot still offer Ask Mira
    only (WFC-2). The retired names go AFTER the union, so a dynamic agent
    named like a retired one cannot add it back.

    Import is deferred and failure-tolerant: catalog and publish validation
    degrade to skipping the agent-existence check rather than breaking. When
    the registry does not load, the answer is empty, so no agent validates.
    """
    from gateway.routes.workflows.engine.graph import is_retired_agent

    names: set[str] = set()
    try:
        from gateway.routes.agent import _AGENT_REGISTRY

        names.update(str(a.get("name")) for a in _AGENT_REGISTRY if a.get("name"))
    except Exception:
        pass
    try:
        from gateway.routes.agent import _load_dynamic_agents

        names.update(str(a.get("name")) for a in _load_dynamic_agents() if a.get("name"))
    except Exception:
        pass
    try:
        retired = retired_agent_names()
    except Exception as exc:
        _log.warning("workflows.retired_agents_unknown", error=str(exc)[:120])
        return set()
    return {name for name in names if not is_retired_agent(name, retired)}


def _agent_entries() -> list[dict[str, Any]]:
    """The agents that a workflow OFFERS: Ask Mira only (WFC-2).

    The entry needs the live registry, so the palette never offers an agent
    that the runtime cannot resolve. A specialist of ``_AGENT_REGISTRY`` and
    each dynamic agent stay out of the offer. A dynamic agent stays in
    ``known_agent_names()``, and a specialist does not (WFC-5). The text of a
    dynamic agent is member-written, so it never reaches the palette, the
    search or the Copilot prompt.
    """
    try:
        from gateway.routes.agent import _AGENT_REGISTRY

        registered = {str(a.get("name")) for a in _AGENT_REGISTRY if a.get("name")}
    except Exception as exc:
        _log.warning("workflows.catalog_agents_failed", error=str(exc)[:120])
        return []
    return [
        {
            "name": name,
            "label": ASK_MIRA_LABEL,
            "description": ASK_MIRA_DESCRIPTION,
            "tags": [],
            "integrations": [],
        }
        for name in sorted(OFFERED_AGENTS & registered)
    ]


def _offered_integrations() -> list[dict[str, Any]]:
    """The integration rows that the palette and the search show (owner Q7).

    A row with no registered action has nothing to put on the canvas, so the
    offer hides it. The data seam stays whole: ``_integration_entries`` keeps
    every registered service, and a row comes back when an action names it.
    """
    return [row for row in _integration_entries() if row["actions"]]


def _integration_entries() -> list[dict[str, Any]]:
    """All registered integrations + whether credentials resolve right now."""
    try:
        from acb_common import get_settings
        from acb_skills.integrations import build_integrations, list_registered

        services = list_registered()
        resolved, unavailable = build_integrations([], services, get_settings())
    except Exception as exc:
        _log.warning("workflows.catalog_integrations_failed", error=str(exc)[:120])
        return []
    tools_by_integration: dict[str, list[dict[str, Any]]] = {}
    for spec in list_tools():
        if spec.integration:
            tools_by_integration.setdefault(spec.integration, []).append(_tool_entry(spec))
    return [
        {
            "service": service,
            "available": service in resolved,
            "unavailable_reason": unavailable.get(service),
            "actions": tools_by_integration.get(service, []),
        }
        for service in sorted(services)
    ]


def _tool_entry(spec: Any) -> dict[str, Any]:
    from gateway.routes.workflows.engine.tool_args import parse_args_schema

    return {
        "action": spec.action,
        "label": spec.label,
        "description": spec.description,
        "integration": spec.integration,
        # Raw declaration (kept for anything reading the contract verbatim)
        # plus the parsed form the editor renders fields from — the browser
        # must not re-implement the mini-language, or the two drift.
        "args_schema": spec.args_schema,
        "args": [a.as_dict() for a in parse_args_schema(spec.args_schema)],
        "read_only": spec.read_only,
        "destructive": spec.destructive,
        "open_world": spec.open_world,
    }


@router.get("/catalog")
async def get_catalog(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        modules = (
            await db.execute(
                text(
                    "SELECT id, name, description, input_schema, output_schema, "
                    "status, updated_at, created_by, provenance FROM workflow_modules "
                    "WHERE status != 'disabled' ORDER BY name"
                ),
            )
        ).fetchall()
    from gateway.routes.workflows.core import module_of_other_member, parse_jsonb

    org = getattr(user, "organization_id", None)
    # BRAIN-5c: off the flag, the key is absent, so the answer is as before. It
    # is no entry of `node_types`, because the chat tool of Mira lists those.
    record_write = record_write_for(org)
    return {
        "node_types": node_types_for(org),
        "condition_ops": CONDITION_OPS,
        "step_timeouts": {t: int(own_timeout_max(t)) for t in TIMED_STEP_TYPES},
        # FO-61b: the steps that a safe test does not run take sample data.
        "sample_data_types": sorted(t for t in NODE_TYPES if takes_pin(t)),
        "event_topics": event_topics(org),
        "agents": _agent_entries(),
        "integrations": _offered_integrations(),
        "tools": [_tool_entry(s) for s in list_tools()],
        "modules": [
            {
                "id": str(m.id),
                "name": m.name,
                "description": m.description or "",
                "input_schema": parse_jsonb(m.input_schema, {}),
                "output_schema": parse_jsonb(m.output_schema, {}),
                "status": m.status,
                "updated_at": iso(m.updated_at),
                "other_member": module_of_other_member(m, getattr(user, "email", None)),
            }
            for m in modules
        ],
        **({} if record_write is None else {"record_write": record_write}),
    }

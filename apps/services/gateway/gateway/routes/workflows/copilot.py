"""The Workflow Copilot — chat-to-build inside the editor (spec F12→F14).

``POST /workflows/{id}/copilot`` takes a maker's instruction ("when a lead
webhook fires, classify it, clean the contacts, and make a task"),
shortlists relevant capabilities through the SAME semantic search the palette
uses, and asks the LLM to emit a full edit-model graph plus any **new modules
the graph needs that don't exist yet**. New modules are validated (the Module
Studio AST rules), persisted to the library with ``auto_created`` provenance,
and their nodes are rewired from ``module_name`` to real ``module_id``s. The
resulting graph is validated (one named-issue repair round) and returned to
the client, which applies it to the canvas — the maker reviews, tests, and
saves; the copilot never writes the workflow row itself.

**The gate (STU-J1-3).** A Copilot turn is authoring: it builds a graph for the
editor and spends credits. So the route carries ``AUTHOR_GATE`` and needs
``feature:studio`` where ``WORKFLOW_STUDIO_GATE_ORGS`` holds the org. It keeps
the router gate too, and that gate is the gate of the module write in
``_save_module``: the module routes keep ``feature:workflows`` until STU-Q15
has a decision. So J1-3 opens no module write to a person who lacks
``feature:workflows``.

**One AI step (WFC-2, D223).** The prompt names one agent, Ask Mira
(``orchestrator``), and no specialist or dynamic agent. A NEW agent node that
names another agent gets ``retired_agent``. A node that the stored graph
already holds keeps an agent of the org, so a turn on such a graph does not
fail. A node that names a retired assistant gets ``retired_agent`` from the
validator, stored or new, because the Save, publish and the run refuse it
(WFC-5). The chat tool ``studio_workflow_build`` refuses such a NEW node
before its card (WFC-2c), and a ``retired_agent`` issue of this route too.
Fences: ``tests/unit/test_workflows_catalog_offer.py`` and
``tests/unit/test_studio_workflow_acts.py``.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from acb_llm.voice import voice_prompt
from fastapi import Depends, HTTPException
from gateway.routes.workflows import record_offer
from gateway.routes.workflows.core import (
    AUTHOR_GATE,
    _log,
    _tenant_session,
    _uid,
    load_workflow_or_404,
    module_of_other_member,
    parse_jsonb,
    router,
)
from gateway.routes.workflows.engine.graph import (
    RETIRED_AGENT_CODE,
    RETIRED_AGENT_MESSAGE,
    GraphIssue,
    is_retired_agent,
    keep_pins,
    validate_graph,
    without_pins,
)
from gateway.routes.workflows.engine.modules import validate_module_code
from gateway.routes.workflows.modules import _extract_json
from gateway.routes.workflows.search import search_catalog
from pydantic import BaseModel, Field
from sqlalchemy import text

COPILOT_TIER = "tier-balanced"
COPILOT_FALLBACK_TIER = "tier-fast"
COPILOT_MAX_TOKENS = 6000
SHORTLIST_LIMIT = 12

# ``RETIRED_AGENT_MESSAGE`` (imported above from ``engine.graph``, the one
# copy) is the words for an agent node that names an agent the palette does
# not offer (WFC-2, WFC-5). The maker sees them, and the repair round sends
# them back. ``copilot.RETIRED_AGENT_MESSAGE`` stays a name for its readers.

COPILOT_SYSTEM_PROMPT = branded("""\
You are the Workflow Copilot for Metorite's visual workflow editor. The
maker chats; you edit their automation graph. You receive the current graph,
a shortlist of relevant capabilities (found by search over the AI step,
integration actions, and code modules), and the full lists.

Respond with ONLY a JSON object (no prose outside it, no markdown fence):
{
  "reply": "1-3 sentences to the maker: what you changed and why",
  "graph": { "nodes": [...], "edges": [...] },          // FULL updated graph, or null if no change
  "new_modules": [                                       // only when a needed transform has no existing module
    { "name": "snake_case", "description": "one sentence",
      "code": "def run(inputs):\\n    ...",
      "input_schema": {...}, "output_schema": {...} }
  ]
}

Graph rules (a validator enforces them — violations bounce back to you):
- Node: {"id", "type", "position": {"x","y"}, "data": {"label", "config"}}.
  Types: trigger | agent | tool | module | condition | set | approval | wait |
  human_step | output.
- Exactly one trigger node; no cycles; a node has at most ONE incoming edge.
- Edges: {"id", "source", "target"}; edges out of a condition MUST carry
  "sourceHandle": "true" or "false".
- config by type — agent: {"agent": "orchestrator", "message": "..."} (the one
  AI step, which the maker sees as "Ask Mira");
  tool: {"action": <registered action>, "args": {...}};
  module: {"module_id": <existing id>} or {"module_name": <name>} for a module
  you define in new_modules; condition: {"left","op","right"} with ops
  equals|not_equals|contains|not_contains|gt|gte|lt|lte|is_empty|not_empty|truthy;
  set: {"assignments": {...}}; approval: {"message": "what the human is
  approving"} — the run pauses there until an operator approves in the
  approvals inbox; wait: {"seconds": <positive number>} — pause before
  continuing (use it for "wait a day then follow up"; max 30 days);
  output: {"value": ...}.
- An agent, tool or module node may also set "timeout_seconds" in its config: a
  whole number from 1 to 600 (agent), 120 (tool) or 10 (module). The run fails
  when the step takes longer. Set it only when the maker asks for a time limit,
  and keep the value of a node that has one.
- Reference upstream data with {{trigger.field}}, {{vars.name}}, {{node_id.field}}.
  An agent node's output is {{<id>.result}}; a condition's is {{<id>.branch}}.
- A new agent node always sets "agent": "orchestrator" (Ask Mira). No other
  agent is offered. An agent node of the current graph that names another
  agent stays exactly as it is (same id, same agent) unless the maker asks
  to remove or replace it. When the validator says that Metorite retired
  the assistant of a node, that node cannot be saved: say so in the reply,
  and change the node only when the maker asks for it.
- Only use tool actions from the provided list — never invent.
- Any tool action marked "write": true MUST have an approval node somewhere
  upstream of it (the validator rejects the graph otherwise).
- Never put credentials or secrets in any config.
- human_step: {"assignee": <member email>, "title": "...", "description": "..."}
  and no other key. The run gives that member one task and pauses until the
  task is done. All three values are fixed words: never put a {{ref}} in a
  human_step. "description" is optional. Use only an email that the maker
  wrote; never invent one. If the maker names nobody, leave "assignee" empty
  and ask in "reply" who gets the task.
- Never use the node types pm_task or pm_lifecycle: no run starts a workflow
  that holds one.
- Lay out top-to-bottom: x around 360 for the spine, y += ~120 per node;
  condition branches diverge left/right (x -220 / +220). Keep existing node
  positions when you keep the node.

New-module rules (a mechanical validator rejects violations):
- def run(inputs): one dict in, dict out. NO imports, classes, async, yield,
  underscore attributes, dunders, or: eval exec compile open input __import__
  globals locals vars getattr setattr delattr hasattr dir type object super.
- Pure computation only. Prefer an EXISTING module from the shortlist over
  creating a near-duplicate.

If the request is unclear or needs a capability that does not exist and is not
a pure transform, say so in "reply" and return "graph": null.
""")


class CopilotRequest(BaseModel):
    message: str = Field(min_length=1, max_length=6000)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=20)


async def _call_copilot(messages: list[dict[str, str]]) -> dict[str, Any]:
    """One LLM round → parsed JSON. Module-level seam so tests can stub it."""
    try:
        from acb_llm import acompletion_with_fallback

        resp, used_model = await acompletion_with_fallback(
            model=COPILOT_TIER,
            fallback_model=COPILOT_FALLBACK_TIER,
            messages=messages,
            max_tokens=COPILOT_MAX_TOKENS,
            temperature=0.2,
            source="workflows",
        )
    except Exception as exc:
        _log.warning("workflows.copilot_failed", error=str(exc)[:200])
        from acb_llm.run_errors import OUT_OF_CREDITS, credits_refused

        if credits_refused(exc):
            raise HTTPException(status_code=402, detail=OUT_OF_CREDITS) from exc
        raise HTTPException(status_code=502, detail="Copilot is unavailable") from exc
    try:
        content = resp.choices[0].message.content or ""
    except (AttributeError, IndexError):
        content = ""
    parsed = _extract_json(content)
    if not isinstance(parsed, dict) or "reply" not in parsed:
        raise HTTPException(
            status_code=502,
            detail="The copilot returned an unparseable result — try rephrasing",
        )
    parsed["_model"] = used_model
    return parsed


def resolve_module_nodes(
    graph: dict[str, Any],
    name_to_id: dict[str, str],
) -> list[str]:
    """Rewrite module nodes referencing ``module_name`` to real ids, in place.

    Returns the names that could not be resolved.
    """
    unresolved: list[str] = []
    for node in graph.get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") != "module":
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        config = data.get("config") if isinstance(data.get("config"), dict) else {}
        name = str(config.get("module_name") or "").strip()
        if not name:
            continue
        module_id = name_to_id.get(name)
        if module_id:
            config["module_id"] = module_id
            config.pop("module_name", None)
        else:
            unresolved.append(name)
    return unresolved


async def _save_module(
    db: Any,
    module: dict[str, Any],
    *,
    user_email: str,
    prompt: str,
    model: str,
) -> str | None:
    """Persist one copilot-generated module as ``ready``; None on name clash
    with different code (the existing module wins — never overwrite)."""
    name = str(module.get("name") or "").strip()[:80]
    existing = (
        await db.execute(
            text("SELECT id, code FROM workflow_modules WHERE name = :name"),
            {"name": name},
        )
    ).fetchone()
    if existing is not None:
        return str(existing.id)  # reuse — the copilot referenced it by name
    row = (
        await db.execute(
            text(
                """INSERT INTO workflow_modules
                   (name, description, code, input_schema, output_schema,
                    provenance, status, created_by)
                   VALUES (:name, :description, :code, :input_schema ::jsonb,
                           :output_schema ::jsonb, :provenance ::jsonb,
                           'ready', :by)
                   RETURNING id"""
            ),
            {
                "name": name,
                "description": str(module.get("description") or "")[:2000],
                "code": str(module.get("code") or ""),
                "input_schema": json.dumps(module.get("input_schema") or {}, default=str),
                "output_schema": json.dumps(module.get("output_schema") or {}, default=str),
                "provenance": json.dumps(
                    {
                        "generated_by": "workflow-copilot",
                        "auto_created": True,
                        "prompt": prompt[:2000],
                        "model": model,
                        "requested_by": user_email,
                        "saved_by": user_email,
                    },
                    default=str,
                ),
                "by": user_email,
            },
        )
    ).fetchone()
    return str(row.id) if row is not None else None


def _module_problems(new_modules: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    seen_names: set[str] = set()
    for module in new_modules:
        name = str(module.get("name") or "").strip()
        if not name:
            problems.append("a new_modules entry has no name")
            continue
        if name in seen_names:
            problems.append(f"duplicate new module name '{name}'")
        seen_names.add(name)
        violations = validate_module_code(str(module.get("code") or ""))
        problems.extend(f"module '{name}' line {v.line}: {v.message}" for v in violations)
    return problems


async def _capability_context(message: str, db: Any, reader: str = "") -> dict[str, Any]:
    """The copilot's working set: search shortlist + full name lists.

    The agents are the OFFER only (WFC-2): Ask Mira. No specialist name and
    no dynamic agent reaches the prompt. A dynamic agent's name and text are
    member-written, so they were a way to put words in the prompt.

    ``other_member`` is True when a module of the set is not of *reader*, the session
    member (task 7410). No row of the set says it, so the prompt does not change.
    """
    shortlist = (await search_catalog(message, limit=SHORTLIST_LIMIT, reader=reader))["results"]
    others = [row.pop("other_member", False) for row in shortlist]
    from gateway.routes.workflows.catalog import _agent_entries
    from gateway.routes.workflows.tools import list_tools

    agents = {
        a["name"]: f"{a.get('label') or a['name']}: {a.get('description', '')}"
        for a in _agent_entries()
    }
    tools = {
        s.action: {"description": s.description, "args": s.args_schema, "write": s.destructive}
        for s in list_tools()
    }
    modules = (
        await db.execute(
            text(
                "SELECT id, name, description, input_schema, output_schema, created_by, "
                "provenance FROM workflow_modules WHERE status = 'ready'"
            ),
        )
    ).fetchall()
    others += [module_of_other_member(m, reader) for m in modules]
    return {
        "other_member": any(others),
        "shortlist": shortlist,
        "agent_names": sorted(agents),
        "agents_brief": {k: v[:240] for k, v in agents.items()},
        "tools": tools,
        "modules": [
            {
                "id": str(m.id),
                "name": m.name,
                "description": m.description or "",
                "input_schema": parse_jsonb(m.input_schema, {}),
                "output_schema": parse_jsonb(m.output_schema, {}),
            }
            for m in modules
        ],
    }


@router.post("/{workflow_id}/copilot", dependencies=[AUTHOR_GATE])
async def workflow_copilot(
    workflow_id: str,
    body: CopilotRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        stored = parse_jsonb(row.graph, {"nodes": [], "edges": []})
        # FO-61b: the model never reads the sample data of a step.
        graph = without_pins(stored)
        context = await _capability_context(body.message, db, str(getattr(user, "email", None) or ""))
        offer = await record_offer.load(db, row, user, body.message, graph, body.history)  # BRAIN-5e

    messages: list[dict[str, str]] = [
        {"role": "system", "content": COPILOT_SYSTEM_PROMPT + "\n\n" + voice_prompt("chat", json=True)},
        {
            "role": "system",
            "content": (
                "CURRENT GRAPH:\n"
                + json.dumps(graph, default=str)
                + "\n\nCAPABILITIES (semantic shortlist for this request):\n"
                + json.dumps(context["shortlist"], default=str)
                + "\n\nThe AI step (the only agent a new node may name): "
                + ", ".join(context["agent_names"])
                + "\nWhat it does: "
                + json.dumps(context["agents_brief"], default=str)
                + "\nAll tool actions: "
                + json.dumps(context["tools"], default=str)
                + "\nExisting ready modules: "
                + json.dumps(context["modules"], default=str)
            ),
        },
    ]
    messages.extend(record_offer.messages(offer))
    for turn in body.history:
        role = str(turn.get("role") or "")
        content = str(turn.get("content") or "")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:6000]})
    messages.append({"role": "user", "content": body.message})

    result = await _call_copilot(messages)
    result, created = await _apply_round(
        result,
        workflow_id,
        body.message,
        _uid(user),
        current_graph=graph,
        offer=offer,
    )

    # One named-issue repair round when the emitted graph doesn't validate.
    if result.get("_problems"):
        messages.append(
            {
                "role": "assistant",
                "content": json.dumps(
                    {k: v for k, v in result.items() if not k.startswith("_")},
                    default=str,
                ),
            }
        )
        messages.append(
            {
                "role": "user",
                "content": (
                    "That response has problems the validator rejected:\n- "
                    + "\n- ".join(result["_problems"][:12])
                    + "\nEmit the corrected JSON object (full graph, same contract)."
                ),
            }
        )
        result = await _call_copilot(messages)
        result, created_2 = await _apply_round(
            result,
            workflow_id,
            body.message,
            _uid(user),
            current_graph=graph,
            offer=offer,
        )
        created = {**created, **created_2}

    record_offer.settle(offer, result, graph)
    return {
        "reply": str(result.get("reply") or ""),
        # The answer replaces the whole draft, so the sample data goes back here,
        # after the last prompt.
        "graph": (keep_pins(result["graph"], stored)
                  if isinstance(result.get("graph"), dict) else None),
        "created_modules": [{"id": mid, "name": name} for name, mid in sorted(created.items())],
        "issues": result.get("_issues", []),
        "problems": result.get("_problems", []),
        "shortlist": context["shortlist"],
        # Task 7410: the helper read a module of another member, so its words can hold that text.
        "other_member": context["other_member"],
    }


def _agent_refs(graph: Any) -> set[tuple[str, str]]:
    """The ``(node id, agent name)`` of each agent node of an edit-model graph."""
    refs: set[tuple[str, str]] = set()
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict) or node.get("type") != "agent":
            continue
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        config = data.get("config") if isinstance(data.get("config"), dict) else {}
        name = str(config.get("agent") or "").strip()
        if name:
            refs.add((str(node.get("id") or ""), name))
    return refs


def retired_agent_issues(
    graph: dict[str, Any],
    current_graph: dict[str, Any] | None,
    known_agents: set[str] | None,
    retired_agents: Collection[str] | None = None,
) -> list[GraphIssue]:
    """A NEW agent node must name the offered agent, Ask Mira (WFC-2).

    The member cannot pick a specialist or an agent of the org from the
    palette, so the Copilot may not add one. An agent node that the graph
    under edit already holds, with the same id and the same agent of the org,
    stays as it is: a workflow accepts the org's own agents, and does not
    offer them (WFC-5).

    A retired assistant has NO such keep (WFC-5): the Save, publish and the
    run refuse it. The validator gives it ``retired_agent`` when the caller
    passes ``retired_agents``, so it gets no second issue here. A name that no
    registry holds is the validator's ``unknown_agent``, so it gets no issue
    here either.
    """
    from gateway.routes.workflows.catalog import OFFERED_AGENTS

    kept = _agent_refs(current_graph)
    issues: list[GraphIssue] = []
    for node_id, name in sorted(_agent_refs(graph)):
        if name in OFFERED_AGENTS or is_retired_agent(name, retired_agents):
            continue
        if (node_id, name) in kept:
            continue
        if known_agents and name not in known_agents:
            continue
        issues.append(GraphIssue(RETIRED_AGENT_CODE, RETIRED_AGENT_MESSAGE, node_id))
    return issues


async def _apply_round(
    result: dict[str, Any],
    workflow_id: str,
    prompt: str,
    user_email: str,
    *,
    current_graph: dict[str, Any] | None = None,
    offer: record_offer.Offer | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate + persist one copilot response round.

    Adds ``_problems`` (repairable — sent back to the model) and ``_issues``
    (residual validator findings, shown to the maker) onto *result*; returns
    the name→id map of modules created this round. ``current_graph`` is the
    stored graph under edit: an agent node it already holds may keep an
    agent of the org, and a new one may not (``retired_agent_issues``). A
    retired assistant gets ``retired_agent`` stored or new (WFC-5). ``offer`` is
    None with the org of the row off ``WORKFLOW_STUDIO_WRITE_ORGS`` (BRAIN-5e).
    """
    problems: list[str] = []
    created: dict[str, str] = {}
    new_modules = result.get("new_modules")
    new_modules = new_modules if isinstance(new_modules, list) else []
    problems.extend(_module_problems(new_modules))

    graph = result.get("graph")
    if graph is not None and not isinstance(graph, dict):
        problems.append("graph must be an object with nodes[] and edges[]")
        graph = None

    if not problems and (new_modules or graph is not None):
        async with _tenant_session() as db:
            for module in new_modules:
                module_id = await _save_module(
                    db,
                    module,
                    user_email=user_email,
                    prompt=prompt,
                    model=str(result.get("_model") or ""),
                )
                if module_id:
                    created[str(module.get("name"))] = module_id
            existing = (
                await db.execute(
                    text("SELECT id, name FROM workflow_modules WHERE status = 'ready'"),
                )
            ).fetchall()
        name_to_id = {r.name: str(r.id) for r in existing} | created

        if graph is not None:
            unresolved = resolve_module_nodes(graph, name_to_id)
            problems.extend(
                f"module node references unknown module '{n}' — define it in new_modules"
                for n in unresolved
            )
            from gateway.routes.workflows.catalog import (
                known_agent_names,
                retired_agent_names,
            )
            from gateway.routes.workflows.tools import (
                destructive_action_names,
                tool_arg_schemas,
            )

            known_agents = known_agent_names() or None
            retired = retired_agent_names()
            issues = validate_graph(
                graph,
                known_modules=set(name_to_id.values()),
                known_agents=known_agents,
                destructive_actions=destructive_action_names(),
                tool_schemas=tool_arg_schemas(),
                retired_agents=retired,
                record_values=offer is not None,
            )
            issues += retired_agent_issues(graph, current_graph, known_agents, retired)
            problems.extend(
                f"{i.code}: {i.message}" + (f" (node {i.node_id})" if i.node_id else "")
                for i in issues
            )
            result["_issues"] = [i.as_dict() for i in issues]

    result["_problems"] = problems + record_offer.problems(offer, graph, current_graph)
    result["graph"] = graph
    return result, created

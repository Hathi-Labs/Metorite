"""Edit-model validation + compile to the flat run-model DAG (RFC §4, §6).

The edit-model is React-Flow-native JSON persisted verbatim:

    {"nodes": [{id, type, position, data: {label, config, outputs?, pin?}}, …],
     "edges": [{id, source, target, sourceHandle?, label?}, …]}

Publish compiles it to the serialized run-model executed by ``runner``:

    {"version": 1, "entry": "<trigger node id>",
     "blocks": [{id, type, label, config}, …],
     "connections": [{source, target, handle}, …]}

``data.pin`` is the sample data of a step for a safe test (FO-61b,
``workflows_app.md`` §16.5). It stays in the draft: :func:`compile_graph` never
reads it, and :func:`without_pins` takes it out at each door that copies a graph.

Validation is design-time and exhaustive — the run time assumes a valid DAG.
v1 shape limits (spec §8 Slice 1): exactly one trigger, no cycles, no fan-in
(a node has at most one incoming edge; condition branches diverge and end
separately). Fan-out from a node is allowed (parallel branches).
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

from acb_common.app_manifests.base import OP_PATTERN
from acb_common.brand import branded
from acb_common.secret_shapes import KEY_SHAPES, PRIVATE_KEY_SHAPE
from acb_common.studio_manifest import (
    CONNECTION_NAME_RE,
    MAX_CONNECTION_SCOPE_CHARS,
    MAX_CONNECTION_SCOPES,
    MAX_CONNECTIONS,
    connection_item,
    connection_scopes,
)
from gateway.routes.workflows.engine import record_refs
from gateway.routes.workflows.engine.handlers import (
    MAX_WAIT_SECONDS,
    TIMEOUT_KEY,
    is_node_timeout,
    own_timeout_max,
)
from gateway.routes.workflows.engine.safe import BLOCK_PIN_KEY, takes_pin
from gateway.routes.workflows.engine.templating import (
    RESERVED_ROOTS,
    collect_refs,
)
from gateway.routes.workflows.engine.tool_args import check_args

SERIALIZED_VERSION = 1

#: The issue code and the member words for an agent node that names an
#: assistant that Metorite retired (WFC-2, WFC-5). This is the ONE copy of the
#: words: the validator, the Save, the Copilot and the run step all read it.
#: The caller passes the retired names (``catalog.retired_agent_names()``),
#: so this engine imports no registry.
RETIRED_AGENT_CODE = "retired_agent"
RETIRED_AGENT_MESSAGE = branded("Use Ask Mira: Metorite retired this assistant.")

NODE_TYPES = frozenset(
    {
        "trigger",
        "agent",
        "tool",
        "module",
        "condition",
        "set",
        "approval",
        "wait",
        "output",
        # WS-27f / §13 U1 — the first node type that acts on an INTERNAL app.
        # Not a `tool`: tools reach external systems through the Integration
        # Registry and carry the write-class approval gate, which a task moving
        # to Done must not need.
        "pm_task",
        # WS-27z — the Projects lifecycle sweep. Internal like `pm_task`, and
        # deliberately CONFIG-FREE: the whole policy (windows, timezone,
        # which projects) lives in `pm_projects` columns, so there is nothing
        # here for `_validate_node_config` to require.
        "pm_lifecycle",
        # STU-B2c-2d (`ai_studio.md` §3.2) — one write of an object of a Studio
        # package. It must follow an `approval` node directly, and one approval
        # clears at most one such node (`_validate_studio_writes`). Its config is
        # literal: a `{{ref}}` never reaches the write.
        "studio_write",
        # STU-E4 (`ai_studio.md` §3.3) — a task in the one task store for a
        # named person, and a pause until that task is done. Its config is
        # literal (`HUMAN_STEP_KEYS`), and `human_step.py` owns the rest.
        "human_step",
        # CH-TEAM-2b (`whatsapp_assistant_channel.md` §19.3 CH-TEAM-2) — one
        # post to a team channel. Like `studio_write`, it must follow an
        # `approval` node directly, one approval clears one such step, and its
        # config is literal (`CHANNEL_POST_KEYS`).
        "channel_post",
        # WB-46b-1 (`whatsapp_bots.md` §14.3 WB-46) — a pause until the next
        # message of the WhatsApp chat that started the run. It has no config.
        "wait_for_message",
    }
)

#: The gate nodes. One pause row holds a run, so `wait_for_message` may not
#: stand on a branch that is parallel to one of them
#: (`_validate_message_waits`).
GATE_TYPES = frozenset({"approval", "wait", "human_step", "wait_for_message"})

#: The node types that ONE approval directly above clears (STU-B2c-2d,
#: CH-TEAM-2b). The parked decision of that approval is the approval of the
#: step, so ``_validate_studio_writes`` and ``runtime_gate_of`` hold the
#: shape for each type of this set.
APPROVED_STEP_TYPES = frozenset({"studio_write", "channel_post"})

#: The node types that take no timeout of their own (FO-W3). A trigger and a gate
#: do no work: a gate waits for a person, a time or a message. An approved step
#: may not be cut short, because its one approval is then used up.
NO_OWN_TIMEOUT = GATE_TYPES | APPROVED_STEP_TYPES | {"trigger"}

#: The config keys of a ``channel_post`` node, and no other (CH-TEAM-2b).
#: ``digest`` (CH-TEAM-3b) names a text that the step computes at each run.
#: A config holds ``text`` or ``digest``, never both.
CHANNEL_POST_KEYS = frozenset({"channel_id", "text", "refs", "digest"})
#: The kinds of a computed post (CH-TEAM-3b), a closed set. The value of
#: ``digest`` is one of them. ``channel_post.DIGEST_LABELS`` holds one label
#: for each kind, and ``test_workflow_channel_post_digest.py`` holds the two
#: sets equal.
CHANNEL_POST_DIGESTS = frozenset({"standup"})
#: The keys of one ref of a ``channel_post`` node.
CHANNEL_POST_REF_KEYS = frozenset({"kind", "id"})
#: The kinds of a ref. **Deliberately a copy** of
#: ``team_channels.policy.CRM_KINDS`` plus ``read_scope.TASK_KIND``: this
#: engine imports no app package. ``test_workflow_channel_post.py`` holds the
#: two lists equal, both ways.
CHANNEL_POST_REF_KINDS = frozenset({"leads", "deals", "contacts", "organizations", "task"})
#: The longest text, and the most refs, of one post.
CHANNEL_POST_TEXT_MAX = 2000
CHANNEL_POST_REFS_MAX = 20

#: The config keys of a ``human_step`` node, and no other (STU-E4). The
#: assignee is a member email in the graph, never a ``{{ref}}``, so a trigger
#: payload cannot choose who gets the task.
HUMAN_STEP_KEYS = frozenset({"assignee", "title", "description"})

#: WS-STU I1b. The issue code of a trigger whose ``connections`` the grammar of
#: I1a refuses. A workflow names its connections in ``data.config.connections``
#: of its ONE trigger node, so the canvas Save keeps them, and each version
#: snapshot carries them. ⚠️ ``serialized.connections`` is the list of EDGES of
#: the run model. A reader of the names reads the trigger config, never that key.
CONNECTIONS_INVALID = "connections_invalid"
#: WS-STU I9a. The keys of one item of ``connections`` that is an object.
CONNECTION_ITEM_KEYS = frozenset({"name", "as", "scopes"})

#: The config keys of a ``studio_write`` node, and no other (STU-B2c-2d).
STUDIO_WRITE_KEYS = frozenset({"package_id", "action", "data", "record_id"})
_ACTION_ID = re.compile(OP_PATTERN)

#: Node types whose outgoing edges carry branch handles.
BRANCHING_TYPES = frozenset({"condition"})

#: What a ``pm_task`` node may set.
#:
#: **Deliberately a copy** of `routes/projects/automation.PATCHABLE_FIELDS`
#: (plus `status`), not an import: this engine is transport-free and must not
#: acquire an import edge into an app package to validate a graph. The house
#: answer to a copied vocabulary is a both-ways fence, and there is one —
#: `test_projects_automation.py` fails if either side grows a field the other
#: lacks, in either direction.
PM_TASK_FIELDS = frozenset(
    {
        "title", "description", "importance", "leveraged", "due_at",
        "start_date", "estimate_mins", "status",
    }
)

#: Very conservative "this looks like a secret" patterns — publish refuses a
#: graph containing one anywhere in node config (platform contract rung 3:
#: secrets live in the Integration Registry, never in workflow JSON).
SECRET_PATTERNS = (*KEY_SHAPES, PRIVATE_KEY_SHAPE)  # the list: acb_common.secret_shapes


@dataclass(slots=True)
class GraphIssue:
    """One design-time validation finding, addressable to a node/edge."""

    code: str
    message: str
    node_id: str | None = None
    edge_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.node_id:
            out["node_id"] = self.node_id
        if self.edge_id:
            out["edge_id"] = self.edge_id
        return out


class GraphValidationError(Exception):
    """Raised by ``compile_graph`` when the graph has blocking issues."""

    def __init__(self, issues: list[GraphIssue]):
        self.issues = issues
        super().__init__("; ".join(f"{i.code}: {i.message}" for i in issues[:5]))


@dataclass(slots=True)
class _Parsed:
    nodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    edges: list[dict[str, Any]] = field(default_factory=list)


def _parse(graph: dict[str, Any]) -> tuple[_Parsed, list[GraphIssue]]:
    issues: list[GraphIssue] = []
    parsed = _Parsed()
    nodes = graph.get("nodes")
    edges = graph.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        issues.append(GraphIssue("malformed", "graph must have nodes[] and edges[]"))
        return parsed, issues
    for node in nodes:
        if not isinstance(node, dict) or not node.get("id"):
            issues.append(GraphIssue("malformed_node", "node without an id"))
            continue
        node_id = str(node["id"])
        if node_id in parsed.nodes:
            issues.append(GraphIssue("duplicate_node", f"duplicate node id '{node_id}'", node_id))
            continue
        if node_id in RESERVED_ROOTS:
            issues.append(
                GraphIssue(
                    "reserved_id",
                    f"'{node_id}' is a reserved name",
                    node_id,
                )
            )
            continue
        parsed.nodes[node_id] = node
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        parsed.edges.append(edge)
    return parsed, issues


def _node_type(node: dict[str, Any]) -> str:
    return str(node.get("type") or "")


def _node_config(node: dict[str, Any]) -> dict[str, Any]:
    data = node.get("data")
    if isinstance(data, dict) and isinstance(data.get("config"), dict):
        return data["config"]
    return {}


def is_retired_agent(agent: Any, retired_agents: Collection[str] | None) -> bool:
    """True when *agent* names one of *retired_agents* (WFC-5).

    The compare ignores case and outer spaces, because the agent loader can
    reach a repo by a name in another case. This is the ONE rule: the
    validator, the Save, the Copilot, ``catalog.known_agent_names`` and the
    run step (``service._agent_runner``) all call it.
    """
    if not retired_agents:
        return False
    name = str(agent or "").strip().lower()
    return bool(name) and name in {str(r).strip().lower() for r in retired_agents}


def retired_agent_nodes(
    graph: Any, retired_agents: Collection[str] | None
) -> list[GraphIssue]:
    """One ``retired_agent`` issue for each agent node that names a retired
    assistant (WFC-5). It reads any graph shape, so a Save refuses the node
    even in a draft that does not parse yet. ``validate_graph`` gives the same
    issue for a graph that parses."""
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    issues: list[GraphIssue] = []
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict) or _node_type(node) != "agent":
            continue
        if is_retired_agent(_node_config(node).get("agent"), retired_agents):
            node_id = str(node.get("id") or "") or None
            issues.append(GraphIssue(RETIRED_AGENT_CODE, RETIRED_AGENT_MESSAGE, node_id))
    return issues


def _upstream_map(
    parsed: _Parsed,
) -> dict[str, set[str]]:
    """node id → the set of node ids reachable walking edges backwards."""
    parents: dict[str, set[str]] = {nid: set() for nid in parsed.nodes}
    for edge in parsed.edges:
        src, tgt = str(edge.get("source")), str(edge.get("target"))
        if src in parsed.nodes and tgt in parsed.nodes:
            parents[tgt].add(src)
    upstream: dict[str, set[str]] = {}

    def walk(nid: str, seen: set[str]) -> set[str]:
        if nid in upstream:
            return upstream[nid]
        if nid in seen:  # cycle — reported separately
            return set()
        seen.add(nid)
        acc: set[str] = set()
        for parent in parents.get(nid, ()):
            acc.add(parent)
            acc |= walk(parent, seen)
        upstream[nid] = acc
        return acc

    for nid in parsed.nodes:
        walk(nid, set())
    return upstream


def validate_graph(
    graph: dict[str, Any],
    *,
    known_modules: set[str] | None = None,
    known_agents: set[str] | None = None,
    destructive_actions: set[str] | None = None,
    tool_schemas: dict[str, dict[str, str]] | None = None,
    retired_agents: Collection[str] | None = None,
    record_values: bool = False,
) -> list[GraphIssue]:
    """Design-time validation. Returns ALL issues (empty list = publishable).

    ``known_modules`` / ``known_agents``, when provided, let publish verify
    referenced capabilities actually exist; ``retired_agents`` (WFC-5) gives
    an agent node that names one of them ``retired_agent`` with
    ``RETIRED_AGENT_MESSAGE``, before the ``unknown_agent`` check, so each
    caller that passes ``known_agents`` passes it too; ``destructive_actions``
    names the write-class tool actions that REQUIRE a Human-approval node upstream
    (spec success criterion #5); ``tool_schemas`` maps each action to its
    declared arguments so a tool node missing a required one is caught here
    rather than at 3am inside a published run. The pure structural checks
    never need any of them (the editor calls this without context for live
    badges). ``record_values`` (BRAIN-5d) is ``core.studio_write_on`` of the
    org: a Studio write may then take values of the record (``record_refs``).
    """
    parsed, issues = _parse(graph)
    if issues:
        return issues

    triggers = [n for n, node in parsed.nodes.items() if _node_type(node) == "trigger"]
    if not triggers:
        issues.append(GraphIssue("no_trigger", "the graph needs a trigger node"))
    for nid in triggers[1:]:
        issues.append(GraphIssue("multiple_triggers", "only one trigger per workflow", nid))

    edge_keys = _validate_edges(parsed, issues)
    _validate_topology(parsed, edge_keys, triggers, issues)
    _validate_studio_writes(parsed, edge_keys, issues)

    upstream = _upstream_map(parsed)
    _validate_message_waits(parsed, edge_keys, upstream, issues)
    for nid, node in parsed.nodes.items():
        _validate_node(
            nid,
            node,
            upstream.get(nid, set()),
            issues,
            known_modules=known_modules,
            known_agents=known_agents,
            retired_agents=retired_agents,
            record_values=record_values,
        )
        if tool_schemas is not None and _node_type(node) == "tool":
            _validate_tool_args(nid, node, tool_schemas, issues)
        # Write-class actions need a human gate upstream (platform contract
        # rung 3 — the runtime broker gates them too; this makes the intent
        # explicit in the graph before anything publishes).
        if destructive_actions and _node_type(node) == "tool":
            action = str(_node_config(node).get("action") or "").strip()
            if action in destructive_actions and not any(
                _node_type(parsed.nodes[u]) == "approval"
                for u in upstream.get(nid, set())
                if u in parsed.nodes
            ):
                issues.append(
                    GraphIssue(
                        "write_without_approval",
                        f"'{action}' writes to an external system — add a "
                        "Human approval node upstream of it",
                        nid,
                    )
                )
    return issues


def _validate_tool_args(
    nid: str,
    node: dict[str, Any],
    tool_schemas: dict[str, dict[str, str]],
    issues: list[GraphIssue],
) -> None:
    """A tool node must supply the arguments its action declares.

    An unknown action is left alone: ``_validate_node`` already reports the
    missing/unknown action, and stacking "and also every argument is wrong"
    on top of that buries the one issue the maker can act on.
    """
    config = _node_config(node)
    action = str(config.get("action") or "").strip()
    schema = tool_schemas.get(action)
    if not action or schema is None:
        return
    for problem in check_args(schema, config.get("args"), action=action):
        issues.append(GraphIssue("tool_args", problem, nid))


def _validate_edges(
    parsed: _Parsed,
    issues: list[GraphIssue],
) -> set[tuple[str, str, str]]:
    """Edge sanity: endpoints exist, no duplicates, branch handles present."""
    edge_keys: set[tuple[str, str, str]] = set()
    for edge in parsed.edges:
        src, tgt = str(edge.get("source")), str(edge.get("target"))
        handle = str(edge.get("sourceHandle") or "")
        edge_id = str(edge.get("id") or f"{src}->{tgt}")
        if src not in parsed.nodes or tgt not in parsed.nodes:
            issues.append(
                GraphIssue("dangling_edge", "edge references a missing node", edge_id=edge_id)
            )
            continue
        if (src, tgt, handle) in edge_keys:
            issues.append(GraphIssue("duplicate_edge", "duplicate edge", edge_id=edge_id))
            continue
        edge_keys.add((src, tgt, handle))
        src_type = _node_type(parsed.nodes[src])
        if src_type in BRANCHING_TYPES and handle not in ("true", "false"):
            issues.append(
                GraphIssue(
                    "missing_branch_handle",
                    "edges out of a condition must be the true or false handle",
                    edge_id=edge_id,
                )
            )
        if _node_type(parsed.nodes[tgt]) == "trigger":
            issues.append(
                GraphIssue("edge_into_trigger", "nothing can flow into a trigger", edge_id=edge_id)
            )
    return edge_keys


def _validate_topology(
    parsed: _Parsed,
    edge_keys: set[tuple[str, str, str]],
    triggers: list[str],
    issues: list[GraphIssue],
) -> None:
    """Shape limits (v1): no fan-in, no cycles, everything trigger-reachable."""
    incoming: dict[str, int] = dict.fromkeys(parsed.nodes, 0)
    adjacency: dict[str, list[str]] = {nid: [] for nid in parsed.nodes}
    for src, tgt, _handle in edge_keys:
        adjacency[src].append(tgt)
        incoming[tgt] += 1

    for nid, count in incoming.items():
        if count > 1:
            issues.append(
                GraphIssue(
                    "fan_in",
                    "a node may have only one incoming edge (v1)",
                    nid,
                )
            )

    white, gray, black = 0, 1, 2
    color = dict.fromkeys(parsed.nodes, white)

    def dfs(nid: str) -> bool:
        color[nid] = gray
        for nxt in adjacency[nid]:
            if color[nxt] == gray:
                return True
            if color[nxt] == white and dfs(nxt):
                return True
        color[nid] = black
        return False

    if any(dfs(nid) for nid in parsed.nodes if color[nid] == white):
        issues.append(
            GraphIssue("cycle", "the graph contains a cycle (loops arrive in a later slice)")
        )

    if len(triggers) == 1:
        reachable = {triggers[0]}
        stack = [triggers[0]]
        while stack:
            for nxt in adjacency[stack.pop()]:
                if nxt not in reachable:
                    reachable.add(nxt)
                    stack.append(nxt)
        for nid in parsed.nodes:
            if nid not in reachable:
                issues.append(
                    GraphIssue("unreachable", "node is not connected to the trigger", nid)
                )


def _validate_message_waits(
    parsed: _Parsed,
    edge_keys: set[tuple[str, str, str]],
    upstream: dict[str, set[str]],
    issues: list[GraphIssue],
) -> None:
    """Refuse a ``wait_for_message`` node that is parallel to another gate
    (WB-46b-1). A run stores one pause row, so the second gate would wait
    unseen, and the idle end of the message would cancel it unasked.

    Two nodes are parallel when neither is upstream of the other, unless the
    two arms of one condition part them: only one arm runs. A node has one
    parent (no fan-in), so the path from the trigger is one line."""
    waits = [n for n, node in parsed.nodes.items() if _node_type(node) == "wait_for_message"]
    if not waits:
        return
    parent = {tgt: (src, handle) for src, tgt, handle in sorted(edge_keys)}

    def path(nid: str) -> list[tuple[str, str]]:
        """``(node, handle that leaves it)`` from the trigger to *nid*."""
        steps: list[tuple[str, str]] = []
        seen: set[str] = set()
        while nid in parent and nid not in seen:
            seen.add(nid)
            nid, handle = parent[nid]
            steps.append((nid, handle))
        return steps[::-1]

    gates = [n for n, node in parsed.nodes.items() if _node_type(node) in GATE_TYPES]
    for wait in waits:
        for gate in gates:
            if gate == wait or gate in upstream.get(wait, set()) or wait in upstream.get(gate, set()):
                continue
            shared = [
                (a, b) for a, b in zip(path(wait), path(gate), strict=False) if a[0] == b[0]
            ]
            if not shared:
                continue  # not one tree: the check above names that fault
            (split, left), (_same, right) = shared[-1]
            if _node_type(parsed.nodes[split]) in BRANCHING_TYPES and left != right:
                continue
            issues.append(
                GraphIssue(
                    "parallel_message_wait",
                    "Wait for a message cannot run beside another step that waits. "
                    "Put the two steps one after the other",
                    wait,
                )
            )
            break


def _validate_studio_writes(
    parsed: _Parsed,
    edge_keys: set[tuple[str, str, str]],
    issues: list[GraphIssue],
) -> None:
    """Each step of :data:`APPROVED_STEP_TYPES` follows an ``approval`` node
    DIRECTLY, and one approval clears at most one such step (STU-B2c-2d, and
    CH-TEAM-2b for ``channel_post``).

    The parked decision of the approval is the ONE approval of the step, so a
    step two nodes down, or a second step under the same approval, would run
    on an answer that did not name it. ``runtime_gate_of`` checks the same
    shape again at run time, because a draft run never passes this check.
    """
    parents: dict[str, list[str]] = {}
    steps_of: dict[str, list[str]] = {}
    for src, tgt, _handle in sorted(edge_keys):
        parents.setdefault(tgt, []).append(src)
        if _node_type(parsed.nodes[tgt]) in APPROVED_STEP_TYPES:
            steps_of.setdefault(src, []).append(tgt)
    for nid, node in parsed.nodes.items():
        ntype = _node_type(node)
        if ntype not in APPROVED_STEP_TYPES:
            continue
        above = parents.get(nid, [])
        if len(above) != 1 or _node_type(parsed.nodes[above[0]]) != "approval":
            issues.append(_no_gate_issue(ntype, nid))
    for gate, steps in steps_of.items():
        if _node_type(parsed.nodes[gate]) == "approval" and len(steps) > 1:
            for nid in steps[1:]:
                issues.append(
                    GraphIssue(
                        "approval_clears_one_write",
                        "one Human approval clears one Studio write only — add a "
                        "second approval node"
                        if _node_type(parsed.nodes[nid]) == "studio_write"
                        else "one Human approval clears one channel post only — add a "
                        "second approval node",
                        nid,
                    )
                )


def _no_gate_issue(ntype: str, nid: str) -> GraphIssue:
    """The issue of an approved step with no approval directly above it."""
    if ntype == "studio_write":
        return GraphIssue(
            "studio_write_without_approval",
            "a Studio write node must follow a Human approval node directly",
            nid,
        )
    return GraphIssue(
        "channel_post_without_approval",
        "a channel post must follow a Human approval node directly",
        nid,
    )


def runtime_gate_of(serialized: dict[str, Any], node_id: str) -> str | None:
    """The approval node that clears the approved step *node_id* (a type of
    :data:`APPROVED_STEP_TYPES`) of a compiled run-model, or None when the
    shape is wrong (STU-B2c-2d, CH-TEAM-2b).

    The run-time twin of :func:`_validate_studio_writes`. It reads the
    connections of the run's own snapshot, never node input.
    """
    types = {str(b.get("id")): str(b.get("type") or "") for b in serialized.get("blocks") or []}
    if types.get(node_id) not in APPROVED_STEP_TYPES:
        return None
    conns = serialized.get("connections") or []
    above = [str(c.get("source")) for c in conns if str(c.get("target")) == node_id]
    if len(above) != 1 or types.get(above[0]) != "approval":
        return None
    gate = above[0]
    steps = [
        c for c in conns
        if str(c.get("source")) == gate
        and types.get(str(c.get("target"))) in APPROVED_STEP_TYPES
    ]
    return gate if len(steps) == 1 else None


#: The node types that end a branch and act on nothing. ``output`` only
#: resolves a value (``handlers.execute_node``).
END_TYPES = frozenset({"output"})


def gate_clears_only(serialized: dict[str, Any], node_id: str) -> bool:
    """True when the approval above the approved step *node_id* clears that
    step and nothing else (CH-TEAM-2c, D131.3). Pure.

    A level grant adds the approval to ``resolved_approvals``, and then each
    node below the approval runs. So the grant is safe only when the approval
    has ONE connection, to *node_id*, and *node_id* leads only to a node of
    :data:`END_TYPES` with no connection out. Each other shape gives False
    (fail closed). It reads the connections of the run's own snapshot.
    """
    gate = runtime_gate_of(serialized, node_id)
    if gate is None:
        return False
    types = {str(b.get("id")): str(b.get("type") or "") for b in serialized.get("blocks") or []}
    conns = serialized.get("connections") or []

    def below(nid: str) -> list[str]:
        return [str(c.get("target")) for c in conns if str(c.get("source")) == nid]

    if below(gate) != [node_id]:
        return False
    return all(types.get(nid) in END_TYPES and not below(nid) for nid in below(node_id))


def studio_write_prints(graph: Any) -> set[tuple[str, str, str]]:
    """Each node of the edit-model *graph* whose type reads as
    ``studio_write``, as ``(id, type, config)`` (WFC-4a-2s).

    ``crud.update_workflow`` compares the prints of the stored draft and of a
    Save, so a member who is not the owner cannot add or change a write. The
    read is wider than ``_parse``, so no shape hides a write. It reads a
    duplicate id, a node with no id, and a type in another case or with outer
    spaces. The print keeps the exact type, so a new spelling is a change.
    The id is the id that ``compile_graph`` gives the block. The config is
    ``_node_config``, the config of the run, as JSON with sorted keys. So a
    missing config and ``{}`` give one print, because the run reads both as
    ``{}``. ``compile_graph`` reads ``nodes`` only, so a write in another key
    of the draft never runs.
    """
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        return set()
    prints: set[tuple[str, str, str]] = set()
    for node in nodes:
        if not isinstance(node, dict):
            continue
        kind = str(node.get("type") or "")
        if kind.strip().lower() != "studio_write":
            continue
        node_id = str(node["id"]) if node.get("id") else ""
        config = json.dumps(_node_config(node), sort_keys=True, default=str)
        prints.add((node_id, kind, config))
    return prints


# ── Sample data (FO-61b) ─────────────────────────────────────────────────────

#: The key of the sample data in ``node.data``, never inside ``config``. The key
#: decides, and never the value: null, 0, false and "" are values.
PIN_KEY = "pin"
#: The most bytes of one pin, as compact UTF-8 JSON. The editor measures the same.
MAX_PIN_BYTES = 64 * 1024
#: The most levels of one pin. A deeper value can fail each later read of the draft.
MAX_PIN_DEPTH = 40


def _nodes_of(graph: Any) -> list[Any]:
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    return nodes if isinstance(nodes, list) else []


def _pinned_nodes(graph: Any) -> list[tuple[dict[str, Any], Any]]:
    """Each node of *graph* that holds a pin, with the value of the pin."""
    return [(n, n["data"][PIN_KEY]) for n in _nodes_of(graph)
            if isinstance(n, dict) and isinstance(n.get("data"), dict) and PIN_KEY in n["data"]]


def without_pins(graph: Any) -> Any:
    """*graph* with no pin. It changes no input. Each door that copies a draft
    out of the draft calls it: Publish, a rollback, Duplicate and the prompt of
    the Copilot. ``test_workflows_pinned_data.py`` finds a door that forgets it."""
    if not _pinned_nodes(graph):
        return graph
    return {**graph, "nodes": [
        {**n, "data": {k: v for k, v in n["data"].items() if k != PIN_KEY}}
        if isinstance(n, dict) and isinstance(n.get("data"), dict) else n
        for n in graph["nodes"]
    ]}


def keep_pins(graph: Any, stored: Any) -> Any:
    """*graph* with the pins of *stored* on each node that keeps its id and its
    type, and with no other pin. The Copilot sees no pin and answers with a
    whole graph, so a pin of its own is not the member's data."""
    kept = {(str(n.get("id")), _node_type(n)): pin for n, pin in _pinned_nodes(stored)}
    clean = without_pins(graph)
    if not kept or not _nodes_of(clean):
        return clean

    def put(node: Any) -> Any:
        key = (str(node.get("id")), _node_type(node)) if isinstance(node, dict) else None
        if key not in kept:
            return node
        data = node["data"] if isinstance(node.get("data"), dict) else {}
        return {**node, "data": {**data, PIN_KEY: kept[key]}}

    return {**clean, "nodes": [put(n) for n in clean["nodes"]]}


def add_pins(serialized: dict[str, Any], graph: Any) -> dict[str, Any]:
    """The run model of a SAFE run: *serialized* with the pins of *graph*. Only
    ``safe_test.py`` calls it, so no version and no real run holds a pin."""
    pins = {str(n.get("id")): pin for n, pin in _pinned_nodes(graph)}
    return {**serialized, "blocks": [
        {**b, BLOCK_PIN_KEY: pins[b["id"]]} if b["id"] in pins and takes_pin(b["type"]) else b
        for b in serialized["blocks"]
    ]}


def pin_problem(graph: Any) -> str | None:
    """Why the pins of *graph* cannot be saved, in plain words, or None."""
    for node, pin in _pinned_nodes(graph):
        why = _pin_value_problem(pin) if takes_pin(_node_type(node)) else (
            "cannot be saved. This step runs in a safe test, so it makes its own data.")
        if why:
            label = str(node["data"].get("label") or node.get("id") or "a step")[:80]
            return f"The sample data of the step \"{label}\" {why}"
    return None


def _pin_value_problem(pin: Any) -> str | None:
    """The database refuses NaN, a NUL and half of a character pair, and the
    JSON reader of Python takes each one. The walk uses no recursion."""
    stack: list[tuple[Any, int]] = [(pin, 1)]
    while stack:
        value, depth = stack.pop()
        if depth > MAX_PIN_DEPTH:
            return f"has too many levels. The limit is {MAX_PIN_DEPTH}."
        if isinstance(value, float) and not math.isfinite(value):
            return "holds a number that is too large."
        if isinstance(value, str) and re.search("[\x00\ud800-\udfff]", value):
            return "holds a character that cannot be saved."
        if isinstance(value, dict):
            stack.extend((v, depth + 1) for pair in value.items() for v in pair)
        elif isinstance(value, list):
            stack.extend((v, depth + 1) for v in value)
    size = len(json.dumps(pin, ensure_ascii=False, separators=(",", ":"), default=str).encode())
    return "is larger than 64 KiB. Make it shorter." if size > MAX_PIN_BYTES else None


def _validate_studio_write_config(
    nid: str, config: dict[str, Any], issues: list[GraphIssue]
) -> None:
    """A Studio write names a package, a declared action and literal values.

    Only :data:`STUDIO_WRITE_KEYS`. ``package_id`` and ``record_id`` are UUIDs,
    ``action`` is an action id of the manifest, and ``data`` is an object. No
    value holds a ``{{ref}}``, so the approved write is the write that runs:
    a trigger payload or a node output never changes it.
    """
    unknown = sorted(k for k in config if k not in STUDIO_WRITE_KEYS)
    if unknown:
        issues.append(GraphIssue(
            "unknown_field",
            f"Studio write node cannot set {unknown} — one of {sorted(STUDIO_WRITE_KEYS)}",
            nid,
        ))
    if any("{{" in s for s in _flatten_strings(config)):
        issues.append(GraphIssue(
            "templated_config", "a Studio write node takes literal values only", nid,
        ))
    if not _is_uuid(config.get("package_id")):
        issues.append(GraphIssue(
            "missing_config", "Studio write node needs a package id", nid,
        ))
    if not isinstance(config.get("action"), str) or not _ACTION_ID.fullmatch(config["action"]):
        issues.append(GraphIssue(
            "missing_config", "Studio write node needs an action id of the package", nid,
        ))
    if "data" in config and not isinstance(config.get("data"), dict):
        issues.append(GraphIssue(
            "missing_config", "Studio write node data must be an object", nid,
        ))
    if "record_id" in config and not _is_uuid(config.get("record_id")):
        issues.append(GraphIssue(
            "missing_config", "Studio write node record id must be a UUID", nid,
        ))


def _validate_record_write_config(
    nid: str, config: dict[str, Any], issues: list[GraphIssue]
) -> None:
    """A Studio write that may take values of the record (BRAIN-5d), for an org
    on ``WORKFLOW_STUDIO_WRITE_ORGS``. ``record_refs.problem`` holds the one
    form of a reference. Each other rule is that of a literal write."""
    why = record_refs.problem(config)
    if why is not None:
        issues.append(GraphIssue("templated_config", why, nid))
    literal: list[GraphIssue] = []
    _validate_studio_write_config(
        nid, {k: v for k, v in config.items() if k != record_refs.SOURCE_KEY}, literal)
    issues.extend(i for i in literal if i.code != "templated_config")


def _validate_channel_post_config(
    nid: str, config: dict[str, Any], issues: list[GraphIssue]
) -> None:
    """A channel post names a channel, a literal text and typed refs only
    (CH-TEAM-2b, decision 5).

    Only :data:`CHANNEL_POST_KEYS`. ``channel_id`` is a UUID. ``text`` is 1
    to :data:`CHANNEL_POST_TEXT_MAX` characters. A config with ``digest``
    (CH-TEAM-3b) holds no ``text``, and its value is a kind of
    :data:`CHANNEL_POST_DIGESTS`. ``refs`` is a list of at
    most :data:`CHANNEL_POST_REFS_MAX` objects ``{"kind", "id"}``, each kind
    of :data:`CHANNEL_POST_REF_KINDS` and each id a UUID. No value holds a
    ``{{ref}}``, so no output of an agent node reaches the post, and the
    approved post is the post that goes.
    """
    unknown = sorted(k for k in config if k not in CHANNEL_POST_KEYS)
    if unknown:
        issues.append(GraphIssue(
            "unknown_field",
            f"channel post node cannot set {unknown} — one of {sorted(CHANNEL_POST_KEYS)}",
            nid,
        ))
    if any("{{" in s for s in _flatten_strings(config)):
        issues.append(GraphIssue(
            "templated_config", "a channel post node takes literal values only", nid,
        ))
    if not _is_uuid(config.get("channel_id")):
        issues.append(GraphIssue("missing_config", "channel post node needs a channel id", nid))
    if "digest" in config:
        # CH-TEAM-3b: the step computes the text at each run, so the config
        # holds no text. One literal kind of the closed set, and no text.
        if "text" in config:
            issues.append(GraphIssue(
                "unknown_field", "a channel post node takes a text or a digest, not both", nid,
            ))
        kind = config.get("digest")
        if not isinstance(kind, str) or kind not in CHANNEL_POST_DIGESTS:
            issues.append(GraphIssue(
                "missing_config",
                f"channel post digest must be one of {sorted(CHANNEL_POST_DIGESTS)}",
                nid,
            ))
        return _check_channel_post_refs(nid, config, issues)
    body = config.get("text")
    if not isinstance(body, str) or not body.strip() or len(body) > CHANNEL_POST_TEXT_MAX:
        issues.append(GraphIssue(
            "missing_config",
            f"channel post node needs a text of 1 to {CHANNEL_POST_TEXT_MAX} characters",
            nid,
        ))
    _check_channel_post_refs(nid, config, issues)


def _check_channel_post_refs(
    nid: str, config: dict[str, Any], issues: list[GraphIssue]
) -> None:
    """The refs rule of :func:`_validate_channel_post_config`."""
    if channel_post_refs(config.get("refs", [])) is None:
        issues.append(GraphIssue(
            "missing_config",
            f"channel post refs are at most {CHANNEL_POST_REFS_MAX} objects of a kind "
            f"of {sorted(CHANNEL_POST_REF_KINDS)} and a record id",
            nid,
        ))


def channel_post_refs(raw: Any) -> list[tuple[str, str]] | None:
    """The refs of a ``channel_post`` config as ``(kind, id)`` pairs in their
    order, with each id in lower case. None when the value breaks the rule
    of :func:`_validate_channel_post_config`. The run reads the refs through
    this function too, so the run and publish read one rule."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > CHANNEL_POST_REFS_MAX:
        return None
    out: list[tuple[str, str]] = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != CHANNEL_POST_REF_KEYS:
            return None
        kind, rid = item.get("kind"), item.get("id")
        if not isinstance(kind, str) or kind not in CHANNEL_POST_REF_KINDS or not _is_uuid(rid):
            return None
        out.append((kind, str(uuid.UUID(rid))))
    return out


def _is_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _validate_node(
    nid: str,
    node: dict[str, Any],
    upstream: set[str],
    issues: list[GraphIssue],
    *,
    known_modules: set[str] | None,
    known_agents: set[str] | None,
    retired_agents: Collection[str] | None = None,
    record_values: bool = False,
) -> None:
    """Per-node checks: type, {{ref}} roots, secrets, required config."""
    ntype = _node_type(node)
    config = _node_config(node)
    if ntype not in NODE_TYPES:
        issues.append(GraphIssue("unknown_type", f"unknown node type '{ntype}'", nid))
        return
    # {{ref}} roots must be a reserved root or an upstream node id.
    legal_roots = set(RESERVED_ROOTS) | upstream
    for ref in sorted(collect_refs(config)):
        root = ref.split(".", 1)[0]
        if root not in legal_roots:
            issues.append(
                GraphIssue(
                    "unresolved_ref",
                    f"'{{{{{ref}}}}}' does not resolve to the trigger, vars, or an upstream node",
                    nid,
                )
            )
    # Secret-shaped strings never publish.
    for text_val in _flatten_strings(config):
        if any(p.search(text_val) for p in SECRET_PATTERNS):
            issues.append(
                GraphIssue(
                    "secret_in_config",
                    "node config contains a credential-shaped string — use the Integration Registry",
                    nid,
                )
            )
            break
    _validate_timeout(nid, ntype, config, issues)
    _validate_node_config(
        nid,
        ntype,
        config,
        issues,
        known_modules=known_modules,
        known_agents=known_agents,
        retired_agents=retired_agents,
        record_values=record_values,
    )


def _validate_timeout(
    nid: str, ntype: str, config: dict[str, Any], issues: list[GraphIssue]
) -> None:
    """The timeout of one node (FO-W3): a whole number, at most the ceiling of
    its type. The issue names the ceiling."""
    value = config.get(TIMEOUT_KEY)
    if value is None:
        return
    if ntype in NO_OWN_TIMEOUT:
        issues.append(GraphIssue("bad_timeout", "this step cannot have its own time limit", nid))
    elif not is_node_timeout(value, ntype):
        issues.append(
            GraphIssue(
                "bad_timeout",
                "the time limit of this step must be a whole number of seconds "
                f"from 1 to {own_timeout_max(ntype):.0f}",
                nid,
            )
        )


def _validate_node_config(
    nid: str,
    ntype: str,
    config: dict[str, Any],
    issues: list[GraphIssue],
    *,
    known_modules: set[str] | None,
    known_agents: set[str] | None,
    retired_agents: Collection[str] | None = None,
    record_values: bool = False,
) -> None:
    """Per-type required-config checks."""
    if ntype == "agent":
        agent = str(config.get("agent") or "").strip()
        if not agent:
            issues.append(GraphIssue("missing_config", "agent node needs an agent name", nid))
        elif is_retired_agent(agent, retired_agents):
            # WFC-5: before `unknown_agent`, because `known_agent_names()`
            # holds no retired name. So the member reads why, not "not registered".
            issues.append(GraphIssue(RETIRED_AGENT_CODE, RETIRED_AGENT_MESSAGE, nid))
        elif known_agents is not None and agent not in known_agents:
            issues.append(GraphIssue("unknown_agent", f"agent '{agent}' is not registered", nid))
    elif ntype == "tool":
        if not str(config.get("action") or "").strip():
            issues.append(GraphIssue("missing_config", "tool node needs an action", nid))
    elif ntype == "module":
        module_id = str(config.get("module_id") or "").strip()
        if not module_id:
            issues.append(GraphIssue("missing_config", "module node needs a module", nid))
        elif known_modules is not None and module_id not in known_modules:
            issues.append(
                GraphIssue("unknown_module", "module does not exist or is not ready", nid)
            )
    elif ntype == "condition":
        if not str(config.get("op") or "").strip():
            issues.append(GraphIssue("missing_config", "condition node needs an operator", nid))
    elif ntype == "set" and not isinstance(config.get("assignments"), dict):
        issues.append(GraphIssue("missing_config", "set node needs assignments", nid))
    elif ntype == "wait":
        _validate_wait_config(nid, config, issues)
    else:
        # The nodes of an internal app, one table (keeps this under the ceiling).
        check = (_RECORD_VALIDATORS if record_values else _INTERNAL_VALIDATORS).get(ntype)
        if check is not None:
            check(nid, config, issues)


def _validate_human_step_config(
    nid: str, config: dict[str, Any], issues: list[GraphIssue]
) -> None:
    """A human step needs a person and a title, both literal (STU-E4).

    The person is a member email. A ``{{ref}}`` is refused, so a trigger payload
    never picks who gets the task. Publish refuses a key outside
    :data:`HUMAN_STEP_KEYS`. The org check of the member happens at run time,
    because only the run knows its org.
    """
    unknown = sorted(k for k in config if k not in HUMAN_STEP_KEYS)
    if unknown:
        issues.append(
            GraphIssue(
                "unknown_field",
                f"human step cannot set {unknown} — one of {sorted(HUMAN_STEP_KEYS)}",
                nid,
            )
        )
    who = config.get("assignee")
    if not isinstance(who, str) or "@" not in who or "{{" in who or len(who.strip()) > 254:
        issues.append(
            GraphIssue("missing_config", "human step needs a person: write a member email", nid)
        )
    title = config.get("title")
    if not isinstance(title, str) or not title.strip() or "{{" in title:
        issues.append(GraphIssue("missing_config", "human step needs a title", nid))
    description = config.get("description")
    if description is not None and (not isinstance(description, str) or "{{" in description):
        issues.append(
            GraphIssue("unknown_field", "human step text must be plain text", nid)
        )


def _validate_pm_task_config(
    nid: str, config: dict[str, Any], issues: list[GraphIssue]
) -> None:
    """A task node needs a task to act on and something to do to it.

    Both checks land at PUBLISH rather than at run time, which is the whole
    point of the gate: an automation whose target is missing should fail while
    the maker is looking at the canvas, not silently at 3am against a task that
    turns out not to exist.

    Field NAMES are checked here; field values are not, because a value may be
    a ``{{ref}}`` that only resolves during a run.
    """
    if not str(config.get("task_id") or "").strip():
        issues.append(
            GraphIssue("missing_config", "task node needs a task id", nid)
        )
    fields = config.get("fields")
    if not isinstance(fields, dict) or not fields:
        issues.append(
            GraphIssue(
                "missing_config",
                "task node needs at least one field to set",
                nid,
            )
        )
        return
    unknown = sorted(k for k in fields if k not in PM_TASK_FIELDS)
    if unknown:
        issues.append(
            GraphIssue(
                "unknown_field",
                f"task node cannot set {unknown} — one of {sorted(PM_TASK_FIELDS)}",
                nid,
            )
        )


def _validate_wait_config(nid: str, config: dict[str, Any], issues: list[GraphIssue]) -> None:
    """A wait needs a positive duration. ``{{refs}}`` are resolved at RUN
    time, so a templated duration can only be checked for presence here."""
    raw = config.get("seconds")
    if isinstance(raw, str) and "{{" in raw:
        return
    try:
        seconds = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        issues.append(GraphIssue("missing_config", "wait node needs a duration", nid))
        return
    if seconds <= 0:
        issues.append(GraphIssue("missing_config", "wait duration must be positive", nid))
    elif seconds > MAX_WAIT_SECONDS:
        issues.append(
            GraphIssue(
                "missing_config",
                f"wait duration exceeds the {MAX_WAIT_SECONDS // 86400}-day maximum",
                nid,
            )
        )


def _flatten_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _flatten_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _flatten_strings(v)]
    return []


def _scopes_ok(raw: dict[str, Any]) -> bool:
    """True when the ``scopes`` of one item pass the grammar of I9a: a list of
    at most :data:`MAX_CONNECTION_SCOPES` words with no space, each at most
    :data:`MAX_CONNECTION_SCOPE_CHARS` characters, once each."""
    scopes = connection_scopes(raw)
    if scopes is None or len(scopes) > MAX_CONNECTION_SCOPES or len(set(scopes)) != len(scopes):
        return False
    return all(
        s and len(s) <= MAX_CONNECTION_SCOPE_CHARS and s == "".join(s.split()) for s in scopes
    )


def _item_problem(i: int, raw: Any) -> str | None:
    """The one sentence of what is wrong with item *i* of ``connections``, or
    None (WS-STU I1b). Each cause has its own sentence: the name, a key, the
    ``as`` and the ``scopes``. No sentence echoes a value."""
    name = raw.get("name") if isinstance(raw, dict) else raw
    if not isinstance(name, str) or not CONNECTION_NAME_RE.fullmatch(name):
        return (f"connection {i} of the trigger is not mcp:<server> or a provider id, "
                "such as zoho")
    if not isinstance(raw, dict):
        return None
    if set(raw) - CONNECTION_ITEM_KEYS:
        return f"connection {i} of the trigger has a key that is not name, as or scopes"
    if connection_item(raw) is None:
        return f"the as of connection {i} of the trigger must be org or member"
    if not _scopes_ok(raw):
        return (f"the scopes of connection {i} of the trigger must be a list of at most "
                f"{MAX_CONNECTION_SCOPES} words with no space, each once")
    return None


def trigger_connection_issues(nid: str | None, config: Any) -> list[GraphIssue]:
    """The grammar issues of the ``connections`` of one trigger config (WS-STU I1b).

    It is the grammar of I1a (``studio_manifest._check_connections``) on the
    same constants. Each name is ``mcp:<server>`` or a provider id, once each,
    and at most :data:`MAX_CONNECTIONS` names. An item is a text, or an object
    with the keys of :data:`CONNECTION_ITEM_KEYS` only. No config, and no
    ``connections`` key, give no issue. A message never echoes a value, so a
    hostile name cannot put its own text in a refusal. Pure.
    """
    if not isinstance(config, dict) or "connections" not in config:
        return []
    items = config["connections"]
    if not isinstance(items, list):
        return [GraphIssue(CONNECTIONS_INVALID,
                           "the connections of a trigger must be a list of names", nid)]
    if len(items) > MAX_CONNECTIONS:
        return [GraphIssue(CONNECTIONS_INVALID,
                           f"a trigger names at most {MAX_CONNECTIONS} connections — "
                           "remove the extra ones", nid)]
    issues: list[GraphIssue] = []
    names: list[str] = []
    for i, raw in enumerate(items, start=1):
        problem = _item_problem(i, raw)
        if problem is not None:
            issues.append(GraphIssue(CONNECTIONS_INVALID, problem, nid))
            continue
        item = connection_item(raw)
        if item is None:  # unreachable: _item_problem refuses an item with no name
            continue
        names.append(item[0])
    if len(set(names)) != len(names):
        issues.append(GraphIssue(CONNECTIONS_INVALID,
                                 "the trigger names a connection twice — remove the copy", nid))
    return issues


def trigger_configs(graph: Any) -> list[tuple[str | None, Any]]:
    """The id and the config of each trigger node of *graph* (WS-STU I1b).

    It reads any graph shape, as :func:`retired_agent_nodes` does, so the
    connection check of a rollback or an enable sees each trigger of an old
    snapshot too. The config is the raw ``data.config``, so a value of a wrong
    shape stays visible to :func:`trigger_connection_issues`.
    """
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    found: list[tuple[str | None, Any]] = []
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict) or _node_type(node) != "trigger":
            continue
        data = node.get("data")
        config = data.get("config") if isinstance(data, dict) else None
        found.append((str(node.get("id") or "") or None, config))
    return found


def _validate_trigger_config(nid: str, config: dict[str, Any], issues: list[GraphIssue]) -> None:
    issues.extend(trigger_connection_issues(nid, config))


#: The config checks of the nodes that act on an internal app, and of the
#: trigger (its ``connections``, WS-STU I1b).
_INTERNAL_VALIDATORS = {
    "pm_task": _validate_pm_task_config,
    "studio_write": _validate_studio_write_config,
    "channel_post": _validate_channel_post_config,
    "human_step": _validate_human_step_config,
    "trigger": _validate_trigger_config,
}
#: The same checks for an org whose Studio writes may take values of the record.
_RECORD_VALIDATORS = {**_INTERNAL_VALIDATORS, "studio_write": _validate_record_write_config}


def compile_graph(
    graph: dict[str, Any],
    *,
    known_modules: set[str] | None = None,
    known_agents: set[str] | None = None,
    destructive_actions: set[str] | None = None,
    tool_schemas: dict[str, dict[str, str]] | None = None,
    retired_agents: Collection[str] | None = None,
    record_values: bool = False,
) -> dict[str, Any]:
    """Compile the edit-model to the serialized run-model, or raise.

    Raises :class:`GraphValidationError` carrying every issue when the graph
    is not publishable. ``retired_agents`` is the WFC-5 check of
    :func:`validate_graph`, and ``record_values`` is its BRAIN-5d switch.
    """
    issues = validate_graph(
        graph,
        known_modules=known_modules,
        known_agents=known_agents,
        destructive_actions=destructive_actions,
        tool_schemas=tool_schemas,
        retired_agents=retired_agents,
        record_values=record_values,
    )
    if issues:
        raise GraphValidationError(issues)
    parsed, _ = _parse(graph)
    entry = next(nid for nid, node in parsed.nodes.items() if _node_type(node) == "trigger")
    blocks = []
    for nid, node in parsed.nodes.items():
        data = node.get("data") if isinstance(node.get("data"), dict) else {}
        blocks.append(
            {
                "id": nid,
                "type": _node_type(node),
                "label": str(data.get("label") or nid),
                "config": _node_config(node),
            }
        )
    connections = [
        {
            "source": str(e.get("source")),
            "target": str(e.get("target")),
            "handle": str(e.get("sourceHandle") or "") or None,
        }
        for e in parsed.edges
    ]
    return {
        "version": SERIALIZED_VERSION,
        "entry": entry,
        "blocks": blocks,
        "connections": connections,
    }

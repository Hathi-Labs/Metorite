"""Compile the serialized run-model to a MAF workflow and execute it (RFC §6).

The engine is a compile target, not a scheduler: each block becomes a MAF
``FunctionExecutor`` closing over one shared run-state dict (the ``{{…}}``
state bus — RFC §6.4's shared-state bridge), each connection becomes an edge,
and condition branches become conditional edges keyed on the token's branch.
MAF's superstep scheduler does the routing, fan-out, and completion detection.

Per-node lifecycle events go to an injected ``emit`` callback so the transport
layer (SSE, persistence) stays out of the engine.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from agent_framework import WorkflowBuilder, WorkflowContext, executor
from gateway.routes.workflows.engine.handlers import (
    WAIT_INLINE_MAX_SECONDS,
    NodeExecutionError,
    NodeRefusedError,
    NodeServices,
    execute_node,
    node_timeout,
    resolve_wait_seconds,
)
from gateway.routes.workflows.engine.safe import SAMPLE_KEY, STAND_IN_KEY, mark_no_data, stand_in

#: Overall wall-clock budget for one run.
RUN_TIMEOUT_SECS = 15 * 60.0

#: The ``error`` of a run that a disable stopped (STU-J3c-1). The service
#: writes it on the ``cancelled`` run row.
WORKFLOW_STOPPED = "workflow_stopped"

EmitFn = Callable[[str, str, dict[str, Any]], None]
"""emit(node_id, status, detail) — status: running | ok | error | waiting |
skipped | pending."""


@dataclass(slots=True)
class RunOutcome:
    status: str  # succeeded | failed | paused | cancelled (a stop, STU-J3c-1, or a refusal, BRAIN-5b)
    state: dict[str, Any]  # final merged run state (node outputs)
    node_results: dict[str, Any]  # node_id → {status, output|error, duration_ms}
    outputs: list[Any]  # values yielded by output nodes
    error: str | None = None
    #: Gate nodes (approval or long wait) that halted their branch this run
    #: (status == "paused").
    paused_nodes: list[str] = field(default_factory=list)
    #: Long-wait pauses only: node_id → unix epoch seconds to resume at.
    #: Empty when the pause is an approval (a human resumes that one).
    wait_until: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class _Token:
    """The message routed along edges; data travels via the shared state."""

    branch: str | None = None


class _NodeFailure(Exception):
    def __init__(self, node_id: str, message: str):
        self.node_id = node_id
        self.message = message
        super().__init__(f"{node_id}: {message}")


class _RunStopped(Exception):
    """The workflow of the run is disabled, so this node does not start.

    It is NOT a :class:`_NodeFailure`, so :func:`_run_compiled` never calls a
    stop a failure (STU-J3c-1)."""

    def __init__(self, node_id: str):
        self.node_id = node_id
        super().__init__(f"{node_id}: {WORKFLOW_STOPPED}")


def _noop_emit(node_id: str, status: str, detail: dict[str, Any]) -> None:
    return None


async def execute_workflow(
    serialized: dict[str, Any],
    trigger_payload: dict[str, Any],
    services: NodeServices,
    *,
    variables: dict[str, Any] | None = None,
    emit: EmitFn | None = None,
    run_timeout: float = RUN_TIMEOUT_SECS,
    precomputed: dict[str, Any] | None = None,
    resolved_approvals: set[str] | None = None,
    elapsed_waits: set[str] | None = None,
    done_human_steps: dict[str, str] | None = None,
    received_messages: dict[str, dict[str, str]] | None = None,
) -> RunOutcome:
    """Execute one compiled workflow version against a trigger payload.

    *precomputed* replays a paused run: node ids mapped to their prior
    outputs pass through instantly (emitted as cached ``ok``) so resume
    re-walks the graph without re-running side effects.
    *resolved_approvals* names approval nodes a human has approved — any
    other approval node PAUSES its branch (outcome status ``paused``).
    *elapsed_waits* is the same idea for wait nodes whose deadline has
    passed: named waits run through, unnamed long waits pause the branch.
    *done_human_steps* maps a human step node (STU-E4) to the id of its done
    task: a named step runs through with that task id in its output, and any
    other human step pauses its branch.
    *received_messages* maps a ``wait_for_message`` node (WB-46b-1) to the ids
    of the message that cleared it. Those ids are its output. In a run that is
    a conversation, any other such node pauses.

    **The stop (STU-J3c-1).** When ``services.is_stopped`` is set, each node
    that is not replayed asks it first, before its gate. On True the node does
    not start, and the outcome is ``cancelled`` with ``WORKFLOW_STOPPED``. A
    stop wins over ``paused``. A node that did not run reads ``skipped``.
    ⚠️ In a fan-out, MAF cancels the sibling executors of the same superstep
    when one raises (as it does for a ``_NodeFailure``). So a sibling node
    that already runs can be cancelled before it ends, and then it reads
    ``skipped``. A side effect that it started can be half done.
    """
    emit = emit or _noop_emit
    precomputed = precomputed or {}
    resolved_approvals = resolved_approvals or set()
    elapsed_waits = elapsed_waits or set()
    done_human_steps = done_human_steps or {}
    received_messages = received_messages or {}
    #: What cleared a gate, added to the output of its node.
    gate_facts = {
        **{n: {"task_id": t} for n, t in done_human_steps.items()}, **received_messages
    }
    paused_nodes: list[str] = []
    stopped_nodes: list[str] = []
    refused_nodes: list[str] = []
    wait_until: dict[str, float] = {}
    blocks: list[dict[str, Any]] = list(serialized.get("blocks") or [])
    connections: list[dict[str, Any]] = list(serialized.get("connections") or [])
    entry_id = str(serialized.get("entry") or "")
    by_id = {str(b["id"]): b for b in blocks}
    if entry_id not in by_id:
        return RunOutcome(
            status="failed",
            state={},
            node_results={},
            outputs=[],
            error="compiled workflow has no entry block",
        )

    # The shared state bus: node outputs keyed by node id + reserved roots.
    state: dict[str, Any] = {
        "trigger": dict(trigger_payload or {}),
        "vars": dict(variables or {}),
    }
    node_results: dict[str, Any] = {}
    outputs: list[Any] = []
    has_outgoing = {str(c.get("source")) for c in connections}

    def _make_executor(block: dict[str, Any]) -> Any:
        node_id = str(block["id"])
        ntype = str(block.get("type") or "")
        timeout = node_timeout(block)
        terminal = node_id not in has_outgoing

        @executor(id=node_id)
        async def _run(token: _Token, ctx: WorkflowContext[_Token, Any]) -> None:
            # Resume replay: a node that already ran passes its stored output
            # through without re-executing (no repeated side effects).
            if node_id in precomputed:
                output = precomputed[node_id]
                _replay_into(state, node_id, ntype, output)
                node_results[node_id] = {"status": "ok", "output": output, "cached": True}
                emit(node_id, "ok", {"output": output, "cached": True})
                await _forward_cached(ctx, ntype, output, outputs)
                return

            # The stop (STU-J3c-1): after the replay, so a replayed node reads
            # nothing, and before the gate, so a stop wins over a pause. A run
            # that another branch stopped starts no new node either.
            if await _stop_here(stopped_nodes, services):
                stopped_nodes.append(node_id)
                node_results[node_id] = {"status": "skipped", "stopped": True}
                emit(node_id, "skipped", {"stopped": True})
                raise _RunStopped(node_id)

            # A safe test (FO-61a) runs only the data steps. This comes before
            # the pause check, so a safe test never pauses.
            stub = stand_in(block) if services.safe else None

            # Gate nodes halt their branch: an approval waits for a human, a
            # long wait waits for its deadline. Nothing downstream runs.
            gate = None if stub is not None else _gate_pause(
                ntype, node_id, block, state, resolved_approvals, elapsed_waits,
                set(done_human_steps),
                waits_for_message=services.conversation and node_id not in received_messages,
            )
            if gate is not None:
                paused_nodes.append(node_id)
                if gate.get("resume_at") is not None:
                    wait_until[node_id] = gate["resume_at"]
                node_results[node_id] = {"status": "waiting", **gate}
                emit(node_id, "waiting", {"type": ntype, **gate})
                return

            emit(node_id, "running", {"type": ntype})
            started = time.monotonic()
            try:
                output = stub.output if stub is not None else await asyncio.wait_for(
                    execute_node(block, state, services),
                    timeout=timeout,
                )
            except TimeoutError:
                message = f"timed out after {timeout:.0f}s"
                node_results[node_id] = {"status": "error", "error": message}
                emit(node_id, "error", {"error": message})
                raise _NodeFailure(node_id, message) from None
            except NodeExecutionError as exc:
                node_results[node_id] = {"status": "error", "error": str(exc)}
                emit(node_id, "error", {"error": str(exc)})
                refused_nodes.extend([node_id] if isinstance(exc, NodeRefusedError) else [])
                raise _NodeFailure(node_id, str(exc)) from exc
            except _NodeFailure:
                raise
            except Exception as exc:  # unexpected — still a clean node failure
                message = f"{type(exc).__name__}: {exc}"
                node_results[node_id] = {"status": "error", "error": message[:500]}
                emit(node_id, "error", {"error": message[:500]})
                raise _NodeFailure(node_id, message[:500]) from exc

            duration_ms = int((time.monotonic() - started) * 1000)
            if node_id in gate_facts:
                output = {**output, **gate_facts[node_id]}
            state[node_id] = output
            done = {"output": output, "duration_ms": duration_ms,
                    **({SAMPLE_KEY if stub.sample else STAND_IN_KEY: True} if stub is not None else {})}
            node_results[node_id] = {"status": "ok", **done}
            emit(node_id, "ok", done)
            if ntype == "output":
                outputs.append(output.get("value"))
                await ctx.yield_output(output.get("value"))
            # Sample data (FO-61b) is data only: a ``branch`` in it steers no edge.
            branch = _branch_of(output) if stub is None else None
            await ctx.send_message(_Token(branch=branch))
            if terminal and ntype != "output":
                await ctx.yield_output(output)

        return _run

    executors = {str(b["id"]): _make_executor(b) for b in blocks}
    workflow = _build_maf_workflow(executors, blocks, connections, entry_id, has_outgoing)

    error = await _run_compiled(workflow, run_timeout)
    status, error = _outcome_status(
        error, bool(stopped_nodes), bool(paused_nodes), _only_refused(refused_nodes, node_results))
    # Nodes that never ran: "pending" while paused (they run on resume),
    # "skipped" on a finished run (untaken branch / after a failure / a stop).
    _mark_unrun(by_id, node_results, emit, "pending" if status == "paused" else "skipped")
    mark_no_data(services, blocks, state, node_results)
    return RunOutcome(
        status=status,
        state=state,
        node_results=node_results,
        outputs=outputs,
        error=error,
        paused_nodes=paused_nodes,
        wait_until=wait_until,
    )


def _replay_into(state: dict[str, Any], node_id: str, ntype: str, output: Any) -> None:
    """Put the stored output of a replayed node on the state bus. A ``set``
    node also wrote ``vars``, and no snapshot holds them, so its stored output
    writes them again (WB-46b-1)."""
    state[node_id] = output
    if ntype == "set" and isinstance(output, dict):
        state["vars"].update(output)


def _only_refused(refused: list[str], node_results: dict[str, Any]) -> bool:
    """True when a refusal of the platform ended the walk, and no other step
    broke (BRAIN-5b). A fault of another branch keeps the run ``failed``."""
    broken = {nid for nid, r in node_results.items() if r.get("status") == "error"}
    return bool(refused) and broken <= set(refused)


async def _stop_here(stopped_nodes: list[str], services: NodeServices) -> bool:
    """True when this node must not start (STU-J3c-1): another branch already
    stopped the run, or the injected ``is_stopped`` says the workflow is
    disabled. With no seam, nothing is read."""
    if stopped_nodes:
        return True
    return services.is_stopped is not None and await services.is_stopped()


def _outcome_status(
    error: str | None, stopped: bool, paused: bool, refused: bool = False
) -> tuple[str, str | None]:
    """The status and the error of a finished walk.

    A stop wins over a pause and over the error that the stop raised, so the
    run reads ``cancelled`` with ``WORKFLOW_STOPPED`` (STU-J3c-1). A walk that
    only a refusal ended (:func:`_only_refused`) reads ``cancelled`` too."""
    if stopped or error == WORKFLOW_STOPPED:
        return "cancelled", WORKFLOW_STOPPED
    if error:
        return ("cancelled" if refused else "failed"), error
    return ("paused" if paused else "succeeded"), None


def _build_maf_workflow(
    executors: dict[str, Any],
    blocks: list[dict[str, Any]],
    connections: list[dict[str, Any]],
    entry_id: str,
    has_outgoing: set[str],
) -> Any:
    """Wire the per-node executors into a MAF workflow: edges from the
    connections, conditional edges for condition branches.

    Only output-type and terminal blocks ever ``yield_output``, so they are
    designated explicitly (MAF's implicit mode is deprecated).
    """
    yielding = [
        executors[str(b["id"])]
        for b in blocks
        if str(b.get("type")) == "output" or str(b["id"]) not in has_outgoing
    ]
    builder = WorkflowBuilder(
        start_executor=executors[entry_id],
        output_from=yielding or [executors[entry_id]],
    )
    for conn in connections:
        src, tgt = str(conn.get("source")), str(conn.get("target"))
        if src not in executors or tgt not in executors:
            continue
        handle = conn.get("handle")
        if handle in ("true", "false"):
            builder.add_edge(
                executors[src], executors[tgt], condition=_branch_condition(handle)
            )
        else:
            builder.add_edge(executors[src], executors[tgt])
    return builder.build()


def _branch_of(output: Any) -> str | None:
    """The edge handle a node's output routes to ("true"/"false"), if any.
    Shared by the live and replay paths so both route identically."""
    branch = output.get("branch") if isinstance(output, dict) else None
    return branch if isinstance(branch, str) else None


def _gate_pause(
    ntype: str,
    node_id: str,
    block: dict[str, Any],
    state: dict[str, Any],
    resolved_approvals: set[str],
    elapsed_waits: set[str],
    done_human_steps: set[str] | None = None,
    *,
    waits_for_message: bool = False,
) -> dict[str, Any] | None:
    """Extra node-result fields when this gate node must PAUSE, else ``None``.

    Approval (spec F11) → ``{}``: a human resumes it from the approvals inbox.
    Long wait (spec F3) → ``{"resume_at": epoch}``: the schedule scanner does.
    Human step (STU-E4) → ``{"human_step": True}``: the task scan resumes it
    when its task is done.
    Wait for a message (WB-46b-1) → ``{"message": True}``: the next message of
    the chat resumes it. Outside a conversation it is no gate, and its handler
    fails the run with plain words.
    A gate already cleared for this pass — and every non-gate node type —
    returns ``None`` and runs normally.
    """
    if ntype == "approval":
        return None if node_id in resolved_approvals else {}
    if ntype == "human_step":
        return None if node_id in (done_human_steps or set()) else {"human_step": True}
    if ntype == "wait_for_message":
        return {"message": True} if waits_for_message else None
    if ntype == "wait" and node_id not in elapsed_waits:
        deadline = _long_wait_deadline(block.get("config") or {}, state)
        if deadline is not None:
            return {"resume_at": deadline}
    return None


def _long_wait_deadline(config: dict[str, Any], state: dict[str, Any]) -> float | None:
    """Unix deadline for a wait too long to run inline, else ``None``.

    ``None`` also covers an unresolvable duration ("{{trigger.delay}}" with no
    such field): that is a node ERROR, and letting it fall through to the
    handler produces exactly the same clean failure every other node type
    gets — no duplicate error plumbing here.
    """
    try:
        seconds = resolve_wait_seconds(config, state)
    except NodeExecutionError:
        return None
    return time.time() + seconds if seconds > WAIT_INLINE_MAX_SECONDS else None


async def _forward_cached(
    ctx: Any, ntype: str, output: Any, outputs: list[Any]
) -> None:
    """Route a replayed node's stored output onward (yield + branch token)."""
    if ntype == "output":
        value = output.get("value") if isinstance(output, dict) else output
        outputs.append(value)
        await ctx.yield_output(value)
    await ctx.send_message(_Token(branch=_branch_of(output)))


async def _run_compiled(workflow: Any, run_timeout: float) -> str | None:
    """Run the built MAF workflow; classify any failure into a message."""
    try:
        await asyncio.wait_for(workflow.run(_Token()), timeout=run_timeout)
        return None
    except TimeoutError:
        return f"run exceeded the {run_timeout:.0f}s budget"
    except _RunStopped:
        return WORKFLOW_STOPPED
    except _NodeFailure as failure:
        return f"node '{failure.node_id}' failed: {failure.message}"
    except Exception as exc:
        # MAF wraps executor exceptions. A stop anywhere in the chain is a
        # stop, never a failure (STU-J3c-1). Else surface the innermost
        # _NodeFailure.
        if _find_exception(exc, _RunStopped) is not None:
            return WORKFLOW_STOPPED
        failure = _find_node_failure(exc)
        if failure is not None:
            return f"node '{failure.node_id}' failed: {failure.message}"
        return f"{type(exc).__name__}: {exc}"[:500]


def _branch_condition(handle: str) -> Callable[[Any], bool]:
    def _check(message: Any) -> bool:
        return getattr(message, "branch", None) == handle

    return _check


def _find_node_failure(exc: BaseException) -> _NodeFailure | None:
    found = _find_exception(exc, _NodeFailure)
    return found if isinstance(found, _NodeFailure) else None


def _find_exception(
    exc: BaseException, kind: type[BaseException]
) -> BaseException | None:
    """The first *kind* in the chain of *exc*: ``__cause__``, ``__context__``
    and the members of an exception group."""
    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    while stack:
        current = stack.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, kind):
            return current
        for nxt in (current.__cause__, current.__context__):
            if nxt is not None:
                stack.append(nxt)
        if isinstance(current, BaseExceptionGroup):
            stack.extend(current.exceptions)
    return None


def _mark_unrun(
    by_id: dict[str, dict[str, Any]],
    node_results: dict[str, Any],
    emit: EmitFn,
    status: str,
) -> None:
    """Blocks that never ran — "skipped" on a finished run, "pending" while
    the run is paused for approval (they execute on resume)."""
    for node_id in by_id:
        if node_id not in node_results:
            node_results[node_id] = {"status": status}
            emit(node_id, status, {})

"""Agent executor — runs a dynamically loaded agent's MAF agent list.

Flow (ADR-013, ADR-016, ADR-018, WBS 0.7):

1. Delegate to :func:`load_agent` to clone repos + import ``agents.py``.
2. Call ``loaded.build_agents()`` to get the agent's MAF ``list[Agent]``.
3. Run ``_run_with_maf_agent`` — calls ``agents[0].run(message)`` via MAF.
   No PostgresSaver / LangGraph checkpointer needed; MAF AgentSession is
   in-memory for background runs; RedisHistoryProvider handles chat persistence.
4. On any unhandled exception, call :func:`~orchestrator.mutation.attempt_self_mutation`
   (ADR-006, ADR-021) which enforces ``max_mutation_attempts = 1``.
5. Cleanup happens in the :class:`~acb_skills.loader.LoadedAgent` context manager.

Usage::

    from orchestrator.executor import run_agent, run_agent_stream

    # Batch (existing):
    result = await run_agent("task-manager", {"task_event": {...}})

    # Streaming SSE (new — for /agent/run/stream endpoint):
    async for line in run_agent_stream("task-manager", payload, run_id=..., thread_id=...):
        yield line  # each line is a complete "data: {...}\\n\\n" SSE frame
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import contextvars
import copy
import dataclasses
import functools
import json
import os
import re
import time
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Iterator

from acb_audit import AuditEvent, record
from acb_common import failure_log, get_logger, get_settings
from acb_common.child_env import child_env, copilot_env
from acb_common.no_person import no_person_present
from acb_common.settings import internal_auth_headers, internal_service_token
from acb_llm.context import MAX_HISTORY_TURNS as _MAX_HISTORY_TURNS
from acb_llm import budget_stop as _budget_stop
from acb_llm.run_errors import budget_code, classify_run_error, run_error_event
from acb_skills import run_phase as _run_phase
from acb_skills import step_narration as _step_narration
from acb_skills.ask_tools import QUESTION_HEADER_MAX as _QUESTION_HEADER_MAX
from acb_skills.ask_tools import QUESTION_TEXT_MAX as _QUESTION_TEXT_MAX
from acb_skills.ask_tools import clip_words as _clip_words
from acb_skills.ask_tools import is_hitl_blocking_tool as _is_hitl_blocking_tool
from acb_skills.integrations import build_integrations
from acb_skills.loader import (
    AgentDepsRefused,
    AgentLoadError,
    AgentRuntimeUnsupported,
    is_copilot_agent,
    load_agent,
    refuse_copilot_specialist,
)
from acb_common.brand import branded, product_name

from orchestrator.answer_cap import CODE as _ANSWER_CAP
from orchestrator.answer_cap import RunSteps as _RunSteps
from orchestrator.answer_cap import stop_line as _stop_line


def _is_internal_agent(agent_name: object) -> bool:
    """True for an internal agent (the spawn worker), by name."""
    from acb_skills.subagent_contract import INTERNAL_AGENTS

    return str(agent_name or "") in INTERNAL_AGENTS


# Max self-anneal retries before giving up and falling back to LLM recovery.
_MAX_ANNEAL_ATTEMPTS = 2

# ── Tool execution timeout ────────────────────────────────────────────────
# When the agent calls a tool (shell command, sub-agent, web fetch, etc.),
# the tool runs inside the agent's async event loop.  If the tool hangs
# (infinite loop, waiting for stdin, network partition), the stream blocks
# until the HTTP-level abort.  This bounds individual ASYNC tool execution in
# the Tier-2 batch shim (the native MAF path has its own per-tool idle
# watchdog) so a hung tool is surfaced as an error instead of a silent hang.
#
# The watchdog VALUES + the native tier-selection rule now live in ONE place —
# orchestrator/watchdog.py (core_module_map A1/A2 "unified watchdog policy") —
# instead of being read via os.environ.get() at three call sites. Env knob
# names are unchanged (COPILOT_TOOL_TIMEOUT_SECONDS etc.).
from orchestrator.watchdog import (
    LoopDetector as _LoopDetector,
    default_watchdog,
)

_WATCHDOG = default_watchdog()


# Copilot-SDK session tuning (permission handler + infinite-session policy)
# extracted to orchestrator/_copilot_session.py (maintainability refactor).
# Re-exported so existing bare-name call sites + the copilot-infinite-sessions
# tests (which reach them as ``executor.<name>``) keep resolving unchanged.
from orchestrator._copilot_session import (
    _apply_copilot_infinite_sessions,
    _copilot_infinite_session_config,
    _copilot_permission_handler,  # noqa: F401 — re-exported for tests
    _install_copilot_permission_handler,
)


# Platform tool injection extracted to orchestrator/_tool_injection.py
# (maintainability refactor). Re-exported so bare-name call sites in the run
# paths + external importers (tests, tool-addendum eval) keep resolving.
from orchestrator._tool_injection import (
    _add_crm_facts_block,
    _apply_own_tool_scope,
    _drop_mirror_record_writes,
    _build_injected_tools_addendum,
    _count_agent_tools,
    _log_agent_tools_resolved,
    _build_registry_block,
    _chat_marked,
    _covered_chain,
    _gate_injected_tool,
    _held_tool_names,
    _host_shell_refused,
    _inject_agent_tools,
    _narrow_to_held,
    _close_mcp_tools,
    _inject_api_connections,
    _inject_job_api_tools,
    _inject_mcp_servers,
    NoEgressRefused,
    _run_covered,
    _run_no_egress,
    _tool_name,
    _withheld_shell_tools,
    materialize_skill_bodies_for_agent,
)


def _tier2_copilot_client(agent_settings: dict[str, Any]) -> Any:
    """The CopilotClient of a Tier 2 Copilot agent that has none yet.

    D85 (fix round 1 of PR #598): the CLI shell is ALWAYS denied on Tier 2.
    Tier 1.5 returns for every Copilot-shaped agent, so Tier 2 never serves
    the ``github-copilot`` label. SDK 1.0 (H-181): ``cli_path`` and the args
    are one stdio ``RuntimeConnection``, and the client takes keywords.

    Headless auth: the token comes from ``COPILOT_GITHUB_TOKEN``, then
    ``GITHUB_COPILOT_TOKEN``, then the canonical ``GITHUB_TOKEN``. A server has
    no logged-in CLI user, so with no token the CLI answers "Authorization
    error, run /login".

    WS-49 BH-1: the CLI gets ``copilot_env()`` and no gateway secret. The SDK
    adds ``COPILOT_SDK_AUTH_TOKEN`` from ``github_token`` itself.
    """
    from copilot import CopilotClient as _CopilotClient
    from copilot import RuntimeConnection as _RuntimeConnection

    from orchestrator.copilot_agent import copilot_token

    cli_opts: dict[str, Any] = {
        "connection": _RuntimeConnection.for_stdio(
            path=agent_settings.get("cli_path") or None,
            args=["--deny-tool", "shell"],
        ),
    }
    log_level = agent_settings.get("log_level")
    if log_level:
        cli_opts["log_level"] = log_level
    token = copilot_token()
    if token:
        cli_opts["github_token"] = token
    return _CopilotClient(**cli_opts, env=copilot_env())


def _tier2_tool_view(agent: Any, make_shim: Callable[[Any, str], Any]) -> Any:
    """*agent*, or a per-run copy whose ``default_options`` tools are shimmed.

    The Tier 2 batch path shows a tool row only for a tool it wrapped in
    ``make_shim``. MAF 1.19 holds a native ``Agent``'s tools in
    ``default_options["tools"]`` as ``FunctionTool`` objects, which the older
    ``agent.tools`` and ``@tool`` lookups never reach. Each one is cloned with
    its ``func`` replaced by the shim, so the name, description, schema and
    approval mode stay the tool's own. Neither the agent nor a tool object is
    changed, because another run may hold them. No such tools: *agent* itself.
    """
    import copy as _copy

    from acb_skills.egress import _register_platform_wrapper

    opts = getattr(agent, "default_options", None)
    if not isinstance(opts, dict):
        return agent
    tools = opts.get("tools")
    if not isinstance(tools, (list, tuple)) or not tools:
        return agent
    shimmed: list[Any] = []
    changed = False
    for item in tools:
        func = getattr(item, "func", None)
        name = getattr(item, "name", None) or getattr(func, "__name__", None)
        if (
            callable(func)
            and isinstance(name, str)
            and name
            and not getattr(func, "__cc_tier2_shim__", False)
        ):
            # The egress rule (H-236) trusts a platform tool by the IDENTITY of
            # its callable. A new shim is a new callable, so it must inherit
            # that trust. Without this, a covered run on this path loses every
            # platform tool (manage_todo_list, write_artifact, run_command, …).
            # This module is in `orchestrator.*`, so the registry accepts it.
            shim = _register_platform_wrapper(func, make_shim(func, name))
            try:
                shim.__cc_tier2_shim__ = True
            except (AttributeError, TypeError):
                pass
            clone = _copy.copy(item)
            try:
                clone.func = shim
            except (AttributeError, TypeError):
                shimmed.append(item)
                continue
            shimmed.append(clone)
            changed = True
        else:
            shimmed.append(item)
    if not changed:
        return agent
    view = _copy.copy(agent)
    view.default_options = {**opts, "tools": shimmed}
    return view


def _missing_module_name(exc: BaseException) -> str | None:
    """Best-effort top-level module name from an ImportError/ModuleNotFoundError.

    Prefers ``exc.name`` (set by ModuleNotFoundError); falls back to parsing
    "No module named 'pkg.sub'" → "pkg". Returns None if it can't tell — the
    caller then surfaces a clear error instead of installing a guess.
    """
    name = getattr(exc, "name", None)
    if not name:
        import re as _re
        m = _re.search(r"No module named ['\"]([^'\"]+)['\"]", str(exc))
        name = m.group(1) if m else None
    # Install the TOP-LEVEL distribution name (submodule installs never work).
    return name.split(".")[0] if name else None


def _run_may_install_dependency() -> bool:
    """True when the run on this frame may install a package on the host.

    The TOOL half of D85: the executor binds ``shell_tools_withheld`` and
    ``agent_name`` for each run. The install opens only when both agree: an
    explicit ``False``, and a name that ``_d85_leaves_alone`` (the root
    ``metorite`` agent). A shared or a personal agent reads ``True`` (D129).
    A run that the broker covers (D130) reads ``False``, but D85 does not
    leave it alone, so it installs nothing on the host (task 3856). The
    broker must run its install, not the host. A frame with no binding, no
    agent name, or a reader that fails, reads ``False``, so it fails closed.
    The self-heal and its error text both ask this one function (task 3848).
    """
    try:
        from acb_skills.write_artifact import artifact_context

        from orchestrator._tool_injection import _d85_leaves_alone

        ctx = artifact_context()
        name = ctx.get("agent_name")
        return (
            ctx.get("shell_tools_withheld", True) is False
            and isinstance(name, str)
            and _d85_leaves_alone(name, None)
        )
    except Exception:
        return False


def _missing_dependency_message(tool_name: str, exc: BaseException, module: str | None) -> str:
    """The tool result when the dependency self-heal could not install *module*.

    It suggests ``install_dependency`` only to a run that may install on the
    host (:func:`_run_may_install_dependency`). Every other run is told to ask
    an admin. That includes a covered run (task 3856): its install must go
    to the broker, and the host self-heal does not offer it.
    """
    if not _run_may_install_dependency():
        return (
            f"Error: tool '{tool_name}' needs a package that isn't installed "
            f"({exc}). This run may not install packages; "
            "ask an admin to install the package, then retry."
        )
    head = (
        f"Error: tool '{tool_name}' needs a package that isn't installed "
        f"({exc}). Auto-install "
        f"{'failed' if module else 'could not identify the module'}"
    )
    return head + "; call install_dependency('<package>') and retry."
_TOOL_EXECUTION_TIMEOUT: float = _WATCHDOG.tool_execution

# ── Elicitation bridge: track which tool_call_id maps to a pending
# ask_questions Future so cleanup only fires for the matching result.
_elicitation_tc_ids: dict[str, str] = {}

_log = get_logger("orchestrator.executor")


# ── agent_framework OpenTelemetry instrumentation kill switch ────────────────
# MAF's telemetry is enabled-by-default but exports NOWHERE in this deployment
# (no OTLP / App Insights backend is configured), and its streaming-telemetry
# cleanup hook (_finalize_stream) resets a ContextVar in a DIFFERENT async
# context than the one it set it in — its reset runs in the asyncio.ensure_future
# child context used to pull each stream chunk — so CPython raises
# "Token was created in a different Context" at the END of a streamed run, after
# the full answer already streamed, turning a successful run into a RUN_ERROR.
# Disabling the dead instrumentation removes the cause (the wrapper is bypassed
# entirely when OBSERVABILITY_SETTINGS.ENABLED is False). Re-enable by setting
# ENABLE_INSTRUMENTATION=1 once an actual trace backend is wired up.
_telemetry_disabled = False


def _disable_agent_telemetry_once() -> None:
    """Disable agent_framework instrumentation process-wide (idempotent, sticky).

    Called at the top of every agent entry point so it runs before the first
    ``agent.run(stream=True)``. No-op when the operator opted in via
    ``ENABLE_INSTRUMENTATION``."""
    global _telemetry_disabled
    if _telemetry_disabled:
        return
    _telemetry_disabled = True
    if os.getenv("ENABLE_INSTRUMENTATION", "").strip().lower() in (
        "1", "true", "yes", "on",
    ):
        return  # operator explicitly wants tracing — leave it on
    try:
        from agent_framework.observability import (
            disable_instrumentation,
        )
        disable_instrumentation()
        _log.info("executor.agent_telemetry_disabled")
    except Exception as exc:
        # Best-effort — the executor's ValueError guard still catches the symptom.
        _log.warning(
            "executor.agent_telemetry_disable_failed", error=str(exc)[:160])


# Pre-compiled regex for tool result clearing (technique #1).
# Matches tool-result code blocks embedded in assistant messages so they can
# be stripped from old history turns — avoids re-sending 5k-token API dumps.
_TOOL_RESULT_RE = re.compile(
    r"\n?(?:Tool call|\[tool\]|```json)[^`]*```", re.S
)

# ContextVar that holds the active SSE queue for the current agent run.
# Set by run_agent_stream so that call_agent (injected as a tool) can push
# SUB_AGENT_* events into the parent stream, making sub-agent progress visible
# in the UI in real time.
_active_run_queue: contextvars.ContextVar["asyncio.Queue[dict[str, Any] | None] | None"] = (
    contextvars.ContextVar("_active_run_queue", default=None)
)

# Plain (non-ContextVar) registry of the active run's event queue, keyed by
# session/thread id. The GitHub-Copilot SDK dispatches tool callables from its
# JSON-RPC read thread via ``asyncio.run_coroutine_threadsafe`` (see
# copilot/_jsonrpc.py), which schedules the coroutine with a FRESH context —
# so ``_active_run_queue`` (a ContextVar) is NOT visible inside a tool invoked
# by a Copilot agent. Tools that must push CUSTOM events into the live chat
# stream (write_artifact, emit_generative_ui) resolve the queue from HERE first
# (survives the thread hop), then fall back to the ContextVar for native-MAF
# runs. Set/cleared alongside _active_run_queue by every run path.
_RUN_QUEUES: dict[str, "asyncio.Queue[dict[str, Any] | None]"] = {}

# Plain (non-ContextVar) registry of the active run's tenant (organization_id),
# keyed by session/thread id — the tenant twin of ``_RUN_QUEUES`` above, and it
# exists for the SAME reason. The core agent run writes tenant tables through the
# SYNC ``acb_graph`` engine inside ``loop.run_in_executor(...)`` worker threads,
# and Python contextvars are NOT copied across ``run_in_executor`` — so the
# request's ambient tenant binding (a ContextVar) is already gone by the time
# those worker-thread writes run, and the detached run outlives the request
# scope anyway. Later slices' worker-thread writes read the org from HERE
# (captured into the closure BEFORE the ``run_in_executor`` hop) to open
# ``acb_graph.tenant_session(org)``. Set at the top of ``run_agent_stream`` and
# deleted in its ``finally``. WS-29 MT-1d (H4), slice 2 — DARK: nothing reads it
# yet (no write is converted this slice).
_RUN_ORG: dict[str, str] = {}

#: H-236: the run ids of the streamed runs that bound ``no_egress=True``. The
#: gateway reads it after a run ends, to skip the memory extraction of a
#: covered conversation (``gateway/routes/agent.py``). It is bounded, and a
#: read never removes an entry, so a run id that a client reused can only
#: make one more extraction skip, never let one through. Process-local, as
#: the run and its end callback share the gateway process.
_NO_EGRESS_RUNS: dict[str, None] = {}
_NO_EGRESS_RUNS_MAX = 4096


def _remember_no_egress_run(run_id: str | None) -> None:
    """Record that the streamed run *run_id* bound ``no_egress=True``."""
    if not run_id:
        return
    _NO_EGRESS_RUNS.pop(run_id, None)
    _NO_EGRESS_RUNS[run_id] = None
    while len(_NO_EGRESS_RUNS) > _NO_EGRESS_RUNS_MAX:
        _NO_EGRESS_RUNS.pop(next(iter(_NO_EGRESS_RUNS)))


async def _mark_untrusted_session(agent_name: str, parent_ctx: Any) -> None:
    """``acb_skills.egress.mark_untrusted_session`` for a run that starts now,
    with the context of the run that started it. Never raises: the write
    logs its own failure, and each reader fails closed on a fault."""
    try:
        from acb_skills.egress import mark_untrusted_session

        await mark_untrusted_session(agent_name, parent_ctx)
    except Exception:  # noqa: BLE001 — the mark must never kill the run
        _log.warning("executor.untrusted_session_mark_failed", agent=agent_name)


def run_was_no_egress(run_id: str | None) -> bool:
    """True when the streamed run *run_id* bound ``no_egress=True`` (H-236).

    The server decided it at the run's start. Nothing in a request reaches it.
    """
    return bool(run_id) and run_id in _NO_EGRESS_RUNS


def _opener_for_org(org: str | None):
    """Map an already-resolved tenant to the ``acb_graph`` session opener.

    The ONE opener-construction shared by :func:`_graph_session_opener` (which
    resolves the org from ``_RUN_ORG`` keyed by an explicit thread id, for the
    worker-thread writes) and :func:`_graph_session_opener_current` (which
    resolves it from the ambient run frame, for reads with no thread id in hand).
    Extracting it keeps a single flag/opener doctrine — not a second one — as the
    read conversions land (WS-29 acb_graph slice 7). Behind
    ``ACB_GRAPH_TENANT_BIND``:

    * flag OFF → :func:`acb_graph.get_session` (unbound) — byte-identical runtime.
    * flag ON + a resolvable tenant → ``lambda: acb_graph.tenant_session(org)``.
    * flag ON + NO resolvable tenant → ``None``: the caller MUST fail closed
      (skip a best-effort write / fall back / return empty on a read) rather than
      touch a FORCE-RLS'd table with an unbound tenant.
    """
    from acb_graph import tenant_bind_enabled
    if not tenant_bind_enabled():
        from acb_graph import get_session
        return get_session
    if not org:
        return None
    from acb_graph import tenant_session
    return lambda: tenant_session(org)


def _graph_session_opener(thread_id: str | None):
    """Pick the ``acb_graph`` session context-manager factory for a converted
    read/write, resolving the run's tenant on the CURRENT (event-loop) frame.

    Returns a **zero-arg callable** that opens the session — so a worker-thread
    write can close over it and open the session AFTER the ``run_in_executor``
    hop WITHOUT reading ``_RUN_ORG`` (a plain dict) or any ContextVar from the
    worker thread (contextvars are not copied across the hop). Behind
    ``ACB_GRAPH_TENANT_BIND`` (WS-29 acb_graph slice 3):

    * flag OFF → :func:`acb_graph.get_session` (unbound) — byte-identical runtime.
    * flag ON + a resolvable tenant → ``lambda: acb_graph.tenant_session(org)``.
    * flag ON + NO resolvable tenant → ``None``: the caller MUST fail closed
      (skip a best-effort write / fall back on a read) rather than touch a
      FORCE-RLS'd table with an unbound tenant.

    ``_RUN_ORG`` is read HERE, on the caller's frame — for the worker-thread
    writes that is the event loop BEFORE the hop, which is the whole reason this
    resolution is separated from the write closure.
    """
    return _opener_for_org(_RUN_ORG.get(thread_id) if thread_id else None)


def _graph_session_opener_current():
    """:func:`_graph_session_opener` for a converted READ that has NO thread id
    in hand — an agent tool (``retrieve_entity_context``) or the per-run tool
    injection (``_granted_live_apps`` / ``_load_disabled_skill_families``).

    Resolves the CURRENT run's tenant on the caller's (event-loop) frame via
    :func:`_current_run_org`, then hands it to :func:`_opener_for_org` — the SAME
    flag/opener doctrine as the thread-keyed opener. WS-29 acb_graph slice 7. The
    read site MUST call this BEFORE any ``asyncio.to_thread`` / ``run_in_executor``
    hop and close the returned opener over the worker-thread body, exactly like
    the slice 3-5 writes: ``_RUN_ORG`` is a plain dict and contextvars do not
    cross the hop, so the tenant must be captured on this frame.

    * flag OFF → the unbound ``get_session`` — byte-identical.
    * flag ON + the run's tenant → ``lambda: tenant_session(org)`` (returns rows).
    * flag ON + no resolvable tenant → ``None``: the caller fails closed (returns
      empty / no tools) rather than read a FORCE-RLS'd table unbound (0 rows).
    """
    return _opener_for_org(_current_run_org())


class RunTenantConflict(RuntimeError):
    """This thread id already carries a live run of ANOTHER tenant.

    H-201 part 3, the verifier's blocker. ``thread_id`` is client input on
    ``/agent/run`` and ``/agent/run/async``. Writing ``_RUN_ORG[thread_id]``
    over a live entry of another org would hand that org's run this run's
    tenant, and this run's end would pop the entry out from under it. So the
    write refuses instead.
    """


def _claim_run_org(thread_id: str, organization_id: str) -> str | None:
    """Record *organization_id* as this run's tenant in ``_RUN_ORG``.

    Returns the org this run SET, which is the only entry its ``finally`` may
    pop. ``None`` when a live entry of the SAME org was already there: this
    run leaves it to the run that set it. A live entry of a DIFFERENT org
    raises :class:`RunTenantConflict` and is never overwritten.
    """
    held = _RUN_ORG.get(thread_id)
    if held and held != organization_id:
        raise RunTenantConflict(
            f"Thread {str(thread_id)[:40]!r} has a live run of another "
            "organization, so this run cannot start on it."
        )
    if held == organization_id:
        return None
    _RUN_ORG[thread_id] = organization_id
    return organization_id


def _guarded_pop_run_org(
    thread_id: str | None, organization_id: str | None,
) -> None:
    """Drop this run's ``_RUN_ORG`` record ONLY if it is STILL this run's org.

    Mirrors the ``_DETACHED_TASKS.pop`` identity guard in ``stream_relay`` (WS-29
    slice 3, P2): a superseded run's late ``finally`` — it lost the thread to a
    newer run that already overwrote ``_RUN_ORG[thread_id]`` — must NOT delete the
    NEWER run's org, or that run's worker-thread writes would fail-closed-skip. A
    run that carried no org never set the key, so it never pops. Reverting this to
    an unconditional ``_RUN_ORG.pop(thread_id, None)`` reintroduces the bug (and
    turns ``run-org-guarded-pop`` RED).
    """
    if (
        organization_id is not None
        and _RUN_ORG.get(thread_id) == organization_id
    ):
        _RUN_ORG.pop(thread_id, None)


def _current_run_org() -> str | None:
    """The tenant of the run executing on THIS event-loop frame, resolved
    SERVER-SIDE from the run boundary — NEVER from tool arguments / the event
    payload (R11, which is why this takes no argument).

    WS-29 acb_graph slice 7. This is the ambient-frame twin of
    :func:`_graph_session_opener`'s ``_RUN_ORG[thread_id]`` lookup, for a
    converted READ that has no thread id in hand (an agent tool, per-run tool
    injection). Read on the CALLER's (event-loop) frame, BEFORE any worker-thread
    hop, in this order:

    1. ``_RUN_ORG`` keyed by this run's thread id — the ``_stream_relay_thread_id``
       ContextVar (set by ``run_agent_stream``), or, failing that, the bound run
       context's ``thread_id``. This is the primary path for a stream/batch run.
    2. the async bound tenant (:func:`acb_common.db.current_tenant`) — the
       fallback for the ``/copilot/chat`` path, which binds the tenant on its
       detached drain task (slice 6a) but runs the MAF orchestrator directly and
       so sets no ``_RUN_ORG`` entry.

    Returns ``None`` when no tenant is resolvable (a truly untenanted background
    run); the caller fails closed.
    """
    tid = _stream_relay_thread_id.get(None)
    if not tid:
        try:
            from acb_common import get_run_context
            tid = (get_run_context() or {}).get("thread_id")
        except Exception:
            tid = None
    org = _RUN_ORG.get(tid) if tid else None
    if org:
        return org
    try:
        from acb_common.db import current_tenant
        return current_tenant()
    except Exception:
        return None


def run_org_for_thread(thread_id: str | None) -> str | None:
    """The org of the run of *thread_id*, for a caller that may run with no
    ContextVar of the run (MT-1e slice 2b-2b, task 4923).

    The ambient answer of :func:`_current_run_org` comes first. Then the
    run's own record ``_RUN_ORG[thread_id]``, which ``run_agent_stream``
    writes from its server-side argument at the run start. A callback of the
    Copilot SDK (its JSON-RPC reader thread, ``run_coroutine_threadsafe``)
    has an empty context, and since slice 2b-2b a relay call with no org
    writes nothing. The thread id is the run's own, never a request field.
    """
    org = _current_run_org()
    if org:
        return org
    return _RUN_ORG.get(thread_id) if thread_id else None


#: The organisation's display name, by org id, with the time it was read.
#: Process-local, like ``_RUN_ORG``. A rename shows within the TTL.
_ORG_NAME_CACHE: dict[str, tuple[float, str]] = {}
_ORG_NAME_TTL_SECONDS = 600.0
_ORG_NAME_CACHE_MAX = 1024
#: The longest org name that reaches a prompt. A name is a member's words.
_ORG_NAME_MAX_CHARS = 120


def _clean_org_name(raw: str) -> str:
    """*raw* as one short line of plain text (review of #981, P2).

    An org owner sets the display name, and nothing checks it, so it is a
    member's words in every turn of every member. A newline would forge a
    context block, and a long name would cost its size on each turn. So:
    NFKC, then every control (Cc) and format (Cf) character goes (zero
    width and bidi marks), « and » go, all whitespace becomes one space, and
    the result stops at ``_ORG_NAME_MAX_CHARS``. The same folding as the
    gateway's ``chat_recovery._plain_unicode``, which the orchestrator
    cannot import (it is a gateway module).
    """
    import unicodedata  # noqa: PLC0415

    folded = unicodedata.normalize("NFKC", raw or "")
    folded = "".join(
        " " if unicodedata.category(ch) == "Cc"
        else "" if unicodedata.category(ch) == "Cf" or ch in "\u00ab\u00bb"
        else ch
        for ch in folded
    )
    return " ".join(folded.split())[:_ORG_NAME_MAX_CHARS].strip()


def _read_org_display_name(org: str) -> str:
    """``organization.display_name`` of *org*, or ``""``. One indexed read.

    *org* is the run's tenant, from :func:`_current_run_org`, never from a
    request. ``organization`` is the tenant registry and has no row policy,
    so the read works with or without the tenant bind. It never raises.
    """
    opener = _opener_for_org(org)
    if opener is None:
        return ""
    try:
        from sqlalchemy import text  # noqa: PLC0415

        with opener() as session:
            row = session.execute(
                text("SELECT display_name FROM organization WHERE id = CAST(:id AS uuid)"),
                {"id": org},
            ).first()
    except Exception:  # noqa: BLE001
        return ""
    return _clean_org_name(str(row[0] or "")) if row else ""


def _run_org_display_name() -> str:
    """The display name of the run's organisation, or ``""`` when unknown.

    The run's tenant comes from :func:`_current_run_org`, on this frame and
    from the run boundary (R5). The name is cached per org for
    ``_ORG_NAME_TTL_SECONDS``, so a turn pays at most one read. It goes into
    the per-turn context (:func:`_context_preamble_parts`), after the cache
    break, so the static prompt of every agent names no tenant
    (``tests/unit/test_orchestrator_one_source.py``).
    """
    import time  # noqa: PLC0415

    org = _current_run_org()
    if not org:
        return ""
    now = time.monotonic()
    hit = _ORG_NAME_CACHE.get(org)
    if hit and now - hit[0] < _ORG_NAME_TTL_SECONDS:
        return hit[1]
    name = _read_org_display_name(org)
    _ORG_NAME_CACHE.pop(org, None)
    _ORG_NAME_CACHE[org] = (now, name)
    while len(_ORG_NAME_CACHE) > _ORG_NAME_CACHE_MAX:
        _ORG_NAME_CACHE.pop(next(iter(_ORG_NAME_CACHE)))
    return name


# ── The member's own name (owner report of 2026-10-19) ──────────────────────

#: The agents whose per-turn context names the member. Each one writes mail
#: that the member signs. The email assistant signed a draft "[your name]",
#: because no context named the member.
_MEMBER_NAME_AGENTS = frozenset({"email-assistant", "orchestrator"})
#: The member's display name by ``(org, member)``, with the time it was read.
_MEMBER_NAME_CACHE: dict[tuple[str, str], tuple[float, str]] = {}
_MEMBER_NAME_TTL_SECONDS = 600.0
_MEMBER_NAME_CACHE_MAX = 4096
#: The same read as ``gateway.reach.whatsapp._NAME_SQL``: the member's display
#: name in this org. The orchestrator cannot import a gateway module.
_MEMBER_NAME_SQL = (
    "SELECT NULLIF(btrim(display_name), '') FROM app_user "
    "WHERE organization_id = CAST(:org AS uuid) AND lower(email) = lower(:m) "
    "LIMIT 1"
)


def _read_member_display_name(org: str, member: str) -> str:
    """``app_user.display_name`` of *member* in *org*, or ``""``. One read.

    *org* is the run's tenant and *member* the run's verified member, both
    from the run boundary and never from the payload (R5). It never raises.
    The name is the member's own words, so it is folded to one short line
    (:func:`_clean_org_name`) before it reaches a prompt.
    """
    opener = _opener_for_org(org)
    if opener is None:
        return ""
    try:
        from sqlalchemy import text  # noqa: PLC0415

        with opener() as session:
            row = session.execute(
                text(_MEMBER_NAME_SQL), {"org": org, "m": member},
            ).first()
    except Exception:  # noqa: BLE001
        return ""
    return _clean_org_name(str(row[0] or "")) if row and row[0] else ""


def _run_member_display_name() -> str:
    """The display name of the run's verified member, or ``""``. Cached per
    org and member for ``_MEMBER_NAME_TTL_SECONDS``, so a turn pays at most
    one read."""
    import time  # noqa: PLC0415

    org = _current_run_org()
    member = _verified_run_member()
    if not (org and member):
        return ""
    key = (str(org), member)
    now = time.monotonic()
    hit = _MEMBER_NAME_CACHE.get(key)
    if hit and now - hit[0] < _MEMBER_NAME_TTL_SECONDS:
        return hit[1]
    name = _read_member_display_name(str(org), member)
    _MEMBER_NAME_CACHE.pop(key, None)
    _MEMBER_NAME_CACHE[key] = (now, name)
    while len(_MEMBER_NAME_CACHE) > _MEMBER_NAME_CACHE_MAX:
        _MEMBER_NAME_CACHE.pop(next(iter(_MEMBER_NAME_CACHE)))
    return name


#: The two lines of :func:`_member_name_line`. A placeholder in a draft is
#: the bug of the owner report, so each line forbids one by example.
MEMBER_NAME_LINE = (
    "The member: {name}. When you write an email or a message for the member, "
    "sign it with this name. Never write a placeholder such as [your name]. A "
    "mailbox that has a signature adds it when the mail is saved or sent, so "
    "do not write a signature block."
)
MEMBER_NO_NAME_LINE = (
    branded("The member has no display name in Metorite. When you write an email for "
    "the member, end with a plain close and no name. Never write a placeholder "
    "such as [your name].")
)


# ── The member's own assistant profile (WS-63 PZ-2) ─────────────────────────

#: The one agent whose per-turn context carries the profile block. The
#: WhatsApp run uses it too (personalization.md §5.1, point 2).
_PROFILE_AGENT = "orchestrator"
#: The rendered block by ``(org, member)``, with the time it was read, the
#: member's write count (``assistant_profile.generation``), the member's zone
#: (``people.timezone``), the greeting of the block and the stored interview
#: (PZ-26), so the due line is computed per turn with the clock. A miss is cached
#: too, so a member with no profile costs one read a minute. A write in this
#: process moves the count, so the next turn reads again.
#: The last field says whether the stored profile holds something (PZ-20b).
_PROFILE_CACHE: dict[tuple[str, str], tuple[float, int, str, str, str, Any, bool, str]] = {}
_PROFILE_TTL_SECONDS = 60.0
_PROFILE_CACHE_MAX = 4096
#: PZ-43: by ``(org, member)``, whether the stored ``celebrations`` key sets
#: anything, as of the last profile read. The celebration prime asks it first,
#: so a member with nothing set costs no query.
_CELEBRATIONS_SET: dict[tuple[str, str], bool] = {}


def _read_member_profile(org: str, member: str) -> tuple[Any, str, str, str] | None:
    """What the block of *member* in *org* needs, or ``None`` on a fault.

    One session and two statements: ``READ_SQL`` gives the stored
    ``user_settings.assistant_profile``, and ``ADDRESS_SQL`` gives
    ``people.preferred_name``, ``people.timezone`` and
    ``app_user.display_name`` (PZ-4, ``personalization.md`` §5.2). The
    answer is ``(profile, preferred, zone, display)``, with ``None`` for no
    profile and ``""`` for each value that is absent. A fault in either
    statement gives ``None``, so there is one failure path. It never raises.

    *org* is the run's tenant and *member* the run's verified member, both
    from the run boundary and never from the payload (R5). With
    ``ACB_GRAPH_TENANT_BIND`` off the opener binds no tenant, so FORCE RLS
    gives no row and the block is empty, as the name read is
    (:func:`_read_member_display_name`).
    """
    opener = _opener_for_org(org)
    if opener is None:
        return None
    try:
        from acb_common.assistant_profile import ADDRESS_SQL, READ_SQL
        from sqlalchemy import text

        with opener() as session:
            row = session.execute(text(READ_SQL), {"org": org, "m": member}).first()
            names = session.execute(text(ADDRESS_SQL), {"org": org, "m": member}).first()
        preferred, zone, display = (
            (str(v or "") for v in names) if names else ("", "", ""))
        return (row[0] if row else None, preferred, zone, display)
    except Exception:
        return None


def _member_profile_entry(agent_name: str) -> tuple[str, str, str]:
    """``(block, zone, greeting)`` of this turn, or ``("", "", "")``.

    ``personalization.md`` §5.1. The block reaches a run only when all hold:
    the agent is ``orchestrator``, the run has an org,
    ``assistant_profile.enabled_for`` is true for that org (PZ-25), the
    run has a verified member (:func:`_verified_run_member`), the run
    boundary says the room is solo (:data:`_RUN_SOLO_ROOM`). Each check comes before the read, so a run that fails one reads
    nothing.

    The name follows §5.2 (``assistant_profile.resolve_address_name``). The
    entry is cached per ``(org, member)`` for ``_PROFILE_TTL_SECONDS``, and
    a profile write in this process ends it early
    (``assistant_profile.mark_changed``). An edit of
    ``people.preferred_name`` or ``app_user.display_name`` moves no count,
    so it shows after the TTL, within a minute. No exception escapes.
    Fence: ``tests/unit/test_executor_profile_block.py``.
    """
    import time

    from acb_common import assistant_profile

    if agent_name != _PROFILE_AGENT:
        return ("", "", "")
    # PZ-25 (§14.2): the switch is per organization, so read the run's org
    # first. The org comes from the run boundary, never from the payload.
    org = _current_run_org()
    if not org or not assistant_profile.enabled_for(str(org)):
        return ("", "", "")
    member = _verified_run_member()
    if not member or _RUN_SOLO_ROOM.get() is not True:
        return ("", "", "")
    key = (str(org), member)
    now = time.monotonic()
    gen = assistant_profile.generation(member)
    hit = _PROFILE_CACHE.get(key)
    if hit and now - hit[0] < _PROFILE_TTL_SECONDS and hit[1] == gen:
        return (_with_interview_line(hit[2], hit[5], key, hit[7]), hit[3], hit[4])
    block, zone, greeting, interview = "", "", "", None
    has_stored = False
    forms_line = ""
    try:
        read = _read_member_profile(str(org), member)
        if read is not None:
            raw, preferred, zone, display = read
            stored = assistant_profile.stored_profile(raw)
            _CELEBRATIONS_SET.pop(key, None)
            _CELEBRATIONS_SET[key] = "celebrations" in stored
            while len(_CELEBRATIONS_SET) > _PROFILE_CACHE_MAX:
                _CELEBRATIONS_SET.pop(next(iter(_CELEBRATIONS_SET)))
            has_stored = assistant_profile.has_stored_content(raw)
            block = assistant_profile.member_block(raw, preferred, display, str(org))
            if block and assistant_profile.address_forms_for(str(org)):
                # PZ-40: the offer for the name question. The language is the
                # stored one, never a guess.
                from acb_common import honorifics

                forms_line = honorifics.offer_line(stored["style"].get("language"))
            greeting = assistant_profile.effective_greeting(raw) if block else ""
            if stored["learning"] is True:
                interview = stored.get("interview")
    except Exception:
        block, zone, greeting, interview, has_stored = "", "", "", None, False
        forms_line = ""
    if not block:
        zone, greeting, interview, has_stored, forms_line = "", "", None, False, ""
    _PROFILE_CACHE.pop(key, None)
    _PROFILE_CACHE[key] = (now, gen, block, zone, greeting, interview, has_stored, forms_line)
    while len(_PROFILE_CACHE) > _PROFILE_CACHE_MAX:
        _PROFILE_CACHE.pop(next(iter(_PROFILE_CACHE)))
    return (_with_interview_line(block, interview, key, forms_line), zone, greeting)


def _interview_now() -> Any:
    """The clock of the due line. A seam for the tests."""
    from datetime import UTC, datetime

    return datetime.now(UTC)


#: When the due line was last shown, by ``(org, member)``, in this process.
#: If the model asks and never marks the area ``asked``, the stored
#: ``last_asked_at`` stays old. This map keeps the line to one for each
#: ``DUE_HOURS``. ADVISORY across processes (R7): a second process has its
#: own map, so a rare second line can come after a restart or on another box.
_INTERVIEW_SHOWN: dict[tuple[str, str], Any] = {}

#: True while a build of the context only measures it, as the token count of
#: a native session does (PZ-32, P1-4). The due line then goes into the text,
#: so the count is right, and :data:`_INTERVIEW_SHOWN` does not change, so
#: the build that the model reads still gets the line.
_INTERVIEW_PEEK: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "_interview_peek", default=False)


@contextlib.contextmanager
def _interview_peek() -> Iterator[None]:
    """A scope in which a context build leaves :data:`_INTERVIEW_SHOWN` as
    it found it. Closing restores the value it found."""
    token = _INTERVIEW_PEEK.set(True)
    try:
        yield
    finally:
        _INTERVIEW_PEEK.reset(token)


def _with_interview_line(block: str, interview: Any, key: tuple[str, str] | None = None,
                         forms_line: str = "") -> str:
    """*block* with the due line of the interview (PZ-26, §14.4), or *block*.

    *interview* is the stored value of a member whose ``learning`` is on,
    else None. The line comes only in a run where the member can write from
    the chat: the room is solo, ``WRITES_OPEN`` is open and the channel's
    writes are on. It comes at most once for each ``DUE_HOURS`` in this
    process (:data:`_INTERVIEW_SHOWN`). A line that would push the block over
    ``RENDER_MAX`` is left out. No exception escapes."""
    if not block or not interview:
        return block
    try:
        from datetime import timedelta

        from acb_common import assistant_profile

        if _RUN_SOLO_ROOM.get() is not True:
            return block
        if not (assistant_profile.writes_open() and assistant_profile.channel_writes()):
            return block
        now = _interview_now()
        shown = _INTERVIEW_SHOWN.get(key) if key is not None else None
        if shown is not None and now - shown <= timedelta(hours=assistant_profile.DUE_HOURS):
            return block
        line = assistant_profile.interview_due_line(interview, now, forms_line)
        if not line or len(block) + 1 + len(line) > assistant_profile.RENDER_MAX:
            return block
        if key is not None and not _INTERVIEW_PEEK.get():
            _INTERVIEW_SHOWN.pop(key, None)
            _INTERVIEW_SHOWN[key] = now
            while len(_INTERVIEW_SHOWN) > _PROFILE_CACHE_MAX:
                _INTERVIEW_SHOWN.pop(next(iter(_INTERVIEW_SHOWN)))
        return f"{block}\n{line}"
    except Exception:
        return block


def _profile_used_event(agent_name: str) -> dict[str, Any] | None:
    """The CUSTOM event of the "used your profile" mark, or ``None`` (PZ-20b).

    ``personalization.md`` §13.3 item 1 and §13.4. The mark shows when the
    turn holds a block from a stored profile that is not empty. A block of the
    directory name only draws none. The four conditions of §5.1 stay in
    :func:`_member_profile_entry`, so this helper adds none of its own. The
    call runs inside :func:`_interview_peek`, so it does not use up the due
    line of the interview. The stream calls it after the compose step, so
    the cache serves it. The value holds no profile text. It builds the
    event only: :class:`_ProfileMarkHold` sends it. No exception escapes.
    Fence: ``tests/unit/test_profile_used_event.py``."""
    try:
        from acb_common import assistant_profile

        with _interview_peek():
            block = _member_profile_entry(agent_name)[0]
        if not block:
            return None
        key = (str(_current_run_org()), _verified_run_member())
        hit = _PROFILE_CACHE.get(key)
        if not hit or not hit[6]:
            return None
        return {"type": "CUSTOM", "name": assistant_profile.PROFILE_USED_EVENT,
                "value": {"v": 1}}
    except Exception:
        return None


class _ProfileMarkHold:
    """The mark of PZ-20b, held until the run gives its first output.

    The fold saves an answer row for a run that sends a CUSTOM event, so a
    mark that went out before the first output gave a row with no answer to
    a turn that never answered (a model timeout, a 402, a 429, a fault, a
    Stop). The hold sends the mark once, right after the first event that
    alone makes the fold save a row (:func:`_is_answer_event`). A run that
    gives no output sends no mark. A Tier 1 run that falls back to Tier 2
    keeps the same hold. The event goes through :func:`_sse` only when it
    leaves, so the relay never gets a mark that the stream did not send.
    Fence: ``tests/unit/test_profile_used_event.py``."""

    __slots__ = ("_event", "_more")

    def __init__(self, event: dict[str, Any] | None = None) -> None:
        self._event = event
        self._more: list[dict[str, Any]] = []

    def add(self, event: dict[str, Any] | None) -> None:
        """Hold one more event for the same release (WT-4: the pack switch)."""
        if event is not None:
            self._more.append(event)

    def after(self, event: Any) -> tuple[str, ...]:
        """The SSE lines of the held events when *event* is the first output,
        else ()."""
        if (self._event is None and not self._more) or not _is_answer_event(event):
            return ()
        marks = ([self._event] if self._event is not None else []) + self._more
        self._event, self._more = None, []
        return tuple(_sse(mark) for mark in marks)


def _member_profile_block(agent_name: str) -> str:
    """The member's profile block for this turn, or ``""``. The block of
    :func:`_member_profile_entry`, which holds the rules."""
    return _member_profile_entry(agent_name)[0]


def _member_name_line(agent_name: str) -> str:
    """The per-turn line that names the member, or ``""``.

    Only for :data:`_MEMBER_NAME_AGENTS`, and only for a run with a verified
    member (:func:`_verified_run_member`), so a webhook or a batch run with no
    member gets no line. Fence: ``tests/unit/test_no_egress_tool_audit.py``.
    """
    if agent_name not in _MEMBER_NAME_AGENTS or not _verified_run_member():
        return ""
    name = _run_member_display_name()
    return MEMBER_NAME_LINE.format(name=name) if name else MEMBER_NO_NAME_LINE


# ── The member's number system (whatsapp_assistant_channel.md §13.10) ────────


def _read_number_system(org: str, member: str) -> str:
    """The resolved system of *member* in *org*. One read. It never raises.

    *org* is the run's tenant (:func:`_current_run_org`) and *member* the
    run's verified member (:func:`_verified_run_member`), never request input
    (R5). A failed read is the default, "indian".
    """
    from acb_common import number_system as ns

    opener = _opener_for_org(org)
    if opener is None:
        return ns.DEFAULT
    try:
        from sqlalchemy import text

        with opener() as session:
            row = session.execute(text(ns.READ_SQL), {"org": org, "uid": member}).first()
    except Exception:
        return ns.DEFAULT
    return ns.resolve(row[0], row[1]) if row else ns.DEFAULT


def run_number_system() -> str:
    """The number system of the run on this frame: the member's override,
    then the org's value, then "indian".

    The ONE reader of the run's preference. The per-turn context line
    (:func:`_context_preamble_parts`) and the chart stamp
    (``write_artifact.emit_generative_ui``, ``whatsapp_ui._chart``,
    ``reports.make_report``) all call it. Cached for a minute per org and
    member (``acb_common.number_system``), and a settings save drops the
    cache, so a turn pays at most one read.
    """
    from acb_common import number_system as ns

    org = _current_run_org()
    if not org:
        return ns.DEFAULT
    member = _verified_run_member()
    hit = ns.cached(org, member)
    if hit is not None:
        return hit
    system = ns.resolve(None, _read_number_system(str(org), member))
    ns.remember(org, member, system)
    return system


# ── WS-61 KB-4a: the Knowledge index block (knowledge_base.md §6.5) ─────────

#: The one agent whose per-turn context carries the block.
_KB_INDEX_AGENT = "orchestrator"
#: The block by ``(org, member)``, with the time it was read. Process-local,
#: like ``_ORG_NAME_CACHE``. A new page shows within the TTL.
_KB_INDEX_CACHE: dict[tuple[str, str], tuple[float, str]] = {}
_KB_INDEX_TTL_SECONDS = 300.0
#: After a failed read, the next turn asks again after this many seconds.
_KB_INDEX_RETRY_SECONDS = 30.0
_KB_INDEX_CACHE_MAX = 1024
#: The longest wait for the read. A slow gateway costs the block, never the turn.
_KB_INDEX_TIMEOUT_SECONDS = 3.0


def _knowledge_org_allowed(org: str) -> bool:
    """``KNOWLEDGE_ENABLED`` and ``KNOWLEDGE_ORGS`` for *org*, through their ONE
    reader (``gateway.routes.knowledge.flags``). Fails closed."""
    try:
        from gateway.routes.knowledge.flags import knowledge_org_allowed
    except ImportError:
        return False
    try:
        return knowledge_org_allowed(org) is True
    except Exception:
        return False


def _kb_index_key(agent_name: str) -> tuple[str, str] | None:
    """The cache key of the block for this run, or ``None`` for no block.

    No block unless the agent is the orchestrator, ``COMPANY_SEARCH_ENABLED``
    is on, and the run's org is on ``KNOWLEDGE_ENABLED`` and
    ``KNOWLEDGE_ORGS``. The org is :func:`_current_run_org` and the member is
    :func:`_verified_run_member`, both from the run boundary and never from
    the payload or the model (R5).

    The run boundary must also say the room is solo (:data:`_RUN_SOLO_ROOM`,
    WS-63 PZ-2, fails closed). In a shared room the chat route binds the
    member who typed as the verified member. That member's spaces must not
    reach the room, so a room gets no block (review of KB-4a, P1-a).

    H-406: the memory id is NOT the signal. ``_bind_run_identity`` can rebind
    it from ``payload.user_email``, a client field, so a member in a shared
    room could send their own email and match. Fence:
    ``tests/unit/test_knowledge_index_block.py``.
    """
    if agent_name != _KB_INDEX_AGENT:
        return None
    try:
        from acb_skills.company_search_tools import company_search_enabled
    except ImportError:
        return None
    if not company_search_enabled():
        return None
    org = _current_run_org()
    member = _verified_run_member()
    if not org or not member:
        return None
    if _RUN_SOLO_ROOM.get() is not True:
        return None
    if not _knowledge_org_allowed(org):
        return None
    return (str(org).strip().lower(), member)


async def _prime_knowledge_index(agent_name: str) -> None:
    """Read the block of this run's member into the cache. Never raises.

    ``run_agent_stream`` and the batch path (``_run_agent_inner``, which the
    WhatsApp channel uses) each await it once, before the agent loads, so the
    sync :func:`_context_preamble_parts` only reads the cache. The read is
    ``GET /knowledge/spaces`` as the member (``knowledge_tools.index_block``),
    at most once each ``_KB_INDEX_TTL_SECONDS`` for each org and member. A
    failed read keeps the last block, or none, and asks again after
    ``_KB_INDEX_RETRY_SECONDS``.
    """
    key = _kb_index_key(agent_name)
    if key is None:
        return
    import time

    now = time.monotonic()
    hit = _KB_INDEX_CACHE.get(key)
    if hit and now - hit[0] < _KB_INDEX_TTL_SECONDS:
        return
    try:
        from acb_skills.knowledge_tools import index_block

        block = await asyncio.wait_for(index_block(key[1]), timeout=_KB_INDEX_TIMEOUT_SECONDS)
        stamp = now
    except Exception as exc:
        _log.warning("executor.knowledge_index_failed", error=type(exc).__name__)
        block = hit[1] if hit else ""
        stamp = now - _KB_INDEX_TTL_SECONDS + _KB_INDEX_RETRY_SECONDS
    _KB_INDEX_CACHE.pop(key, None)
    _KB_INDEX_CACHE[key] = (stamp, block)
    while len(_KB_INDEX_CACHE) > _KB_INDEX_CACHE_MAX:
        _KB_INDEX_CACHE.pop(next(iter(_KB_INDEX_CACHE)))


def _knowledge_index_block(agent_name: str) -> str:
    """The cached block of this run's org and member, or ``""``.

    It reads no database and no gateway, so a turn pays nothing here. The
    flags are checked again on each call, so a flag turned off drops the
    block at once.
    """
    key = _kb_index_key(agent_name)
    if key is None:
        return ""
    hit = _KB_INDEX_CACHE.get(key)
    return hit[1] if hit else ""


# ── The one assistant's email context (navigation_shell.md §7.1.1) ─────────
#: The agent whose per-turn context names the member's mailboxes and the
#: email working set of the chat.
_EMAIL_CTX_AGENT = "orchestrator"


def _email_ctx_member() -> str:
    """The member whose mail the email context may name, or ``""``.

    The run's verified member, and only when the run boundary says the room
    is solo (:data:`_RUN_SOLO_ROOM`, fails closed). A shared room gets no
    mailbox list and no working set (the KB-4a rule, P1-a). From the run
    boundary, never from the payload or the model (R5). The memory id is not
    the signal, because a client field can rebind it (H-406).
    """
    member = _verified_run_member()
    if not member or _RUN_SOLO_ROOM.get() is not True:
        return ""
    return member


async def _prime_email_context(agent_name: str) -> None:
    """Read the member's mailboxes and this chat's working set into their
    process caches, so the sync :func:`_context_preamble_parts` reads them.
    Never raises. Awaited once per turn, after the artifact context binds."""
    if agent_name != _EMAIL_CTX_AGENT:
        return
    member = _email_ctx_member()
    org = _current_run_org()
    if not (member and org):
        return
    try:
        from acb_skills import email_chat_context as ecc

        await ecc.prime_mailboxes(str(org), member)
        await ecc.load_working_set()
    except Exception as exc:  # a block, never the turn
        _log.warning("executor.email_context_failed", error=type(exc).__name__)


def _email_context_block(agent_name: str) -> str:
    """The orchestrator's block of the member's mailboxes and of this chat's
    email working set, from the caches, or ``""``. It reads no gateway and
    no Redis.

    RSA-2: in a run whose record of the packs retires the email assistant
    (``tool_packs.PackRun.retired``), the two blocks name no agent. Any
    other run keeps the text of before."""
    if agent_name != _EMAIL_CTX_AGENT:
        return ""
    member = _email_ctx_member()
    org = _current_run_org()
    if not (member and org):
        return ""
    try:
        from acb_skills import email_chat_context as ecc

        boxes = ecc.cached_mailboxes(str(org), member)
        if _email_retired():
            parts = [ecc.mailboxes_block(boxes, retired=True),
                     ecc.orchestrator_block(ecc.cached_working_set(), boxes, retired=True)]
        else:
            parts = [ecc.mailboxes_block(boxes),
                     ecc.orchestrator_block(ecc.cached_working_set(), boxes)]
    except Exception:
        return ""
    return "\n\n".join(p for p in parts if p)


def _email_retired() -> bool:
    """True when the record of the packs of this run retires the email
    assistant (RSA-2). It reads the run binding only. Never raises."""
    try:
        from acb_skills.tool_packs import PACKS_KEY
        from acb_skills.write_artifact import artifact_context

        run = artifact_context().get(PACKS_KEY)
    except Exception:
        return False
    return "email-assistant" in (getattr(run, "retired", None) or ())


# ── The member's corrections and limits in a chat (WS-67 OA-4) ─────────────


async def _prime_chat_constraints(agent_name: str) -> None:
    """Read this chat's kept corrections into the run, and open the two tools.

    ``one_assistant_context.md`` §4 OA-4. Only an orchestrator run with
    ``CHAT_CONSTRAINTS`` on, in a solo room, with a verified member who is
    the member of the run binding, and with an org. Such a run binds the
    list (``chat_constraints.CONSTRAINTS``) and opens the tools
    (``chat_constraints.OPEN``), so the sync :func:`_context_preamble_parts`
    and each delegated task read it. All of it comes from the run boundary,
    never from the payload or the model (R5). Never raises. Awaited once per
    turn, after the artifact context binds.
    """
    if agent_name != _EMAIL_CTX_AGENT:
        return
    try:
        from acb_skills import chat_constraints as cc
        from acb_skills.write_artifact import (
            artifact_context,
            derive_artifact_context,
        )
    except ImportError:
        return
    if not cc.chat_constraints_enabled():
        return
    member = _email_ctx_member()
    if not (member and _current_run_org()):
        return
    if str(artifact_context().get("member") or "").strip().lower() != member:
        return
    try:
        # `fresh`: Redis answers, so a decision that the member took back
        # through the gateway (HRD-12b, another process) is gone this turn.
        items = await cc.load_constraints(fresh=True)
    except Exception as exc:  # a block, never the turn
        _log.warning("executor.chat_constraints_failed", error=type(exc).__name__)
        items = []
    derive_artifact_context(**{cc.CONSTRAINTS: tuple(items), cc.OPEN: True})


def _chat_constraints_block(agent_name: str) -> str:
    """The orchestrator's block of this chat's corrections and limits, or
    ``""``. It reads the run binding and the process cache, never Redis."""
    if agent_name != _EMAIL_CTX_AGENT:
        return ""
    try:
        from acb_skills import chat_constraints as cc

        return cc.orchestrator_block(cc.kept_for_run())
    except Exception:
        return ""


def _inherited_chat_constraints(parent: Any) -> dict[str, Any]:
    """The parent's kept corrections, for a DELEGATED run's own binding.

    WS-67 OA-4, as ``member_turns`` (OA-1). *parent* is the run context read
    BEFORE this run sets its own. A top-level run binds none here, because
    :func:`_prime_chat_constraints` reads its own. With the flag off or none
    kept, ``{}``, so the binding stays as it was.
    """
    if not (parent or {}).get("run_id"):
        return {}
    try:
        from acb_skills import chat_constraints as cc

        items = cc.kept_for_run(parent)
    except Exception:
        return {}
    return {cc.CONSTRAINTS: tuple(items)} if items else {}


# ── The item in focus of a chat (HRD-11a, chat_failure_modes.md §4.5 E1) ───
# ``acb_skills.chat_focus`` keeps the email or the Projects task that the chat
# read or acted on last. The read of the stored item starts beside the load
# (:class:`_EarlyReads`), the prime binds it into THIS run, and the sync
# builder shows it after the OA-4 block. Dark behind ``CHAT_FOCUS_ORGS``.
# Fences: ``tests/unit/test_focus_item.py`` and
# ``evals/trajectories/test_focus_item_trajectory.py``.


def _chat_focus_slot(
    agent_name: str,
    *,
    organization_id: str | None,
    thread_id: str | None,
    delegated: bool,
    shows_cards: bool,
    batch_thread: bool,
) -> tuple[str, str, str] | None:
    """``(org, session, member)`` of a run that may read and write the item
    in focus, or None.

    The gates of the briefing (:func:`_briefing_slot`): only the
    orchestrator, in the member's own web chat. Not a delegated run, not a
    batch run (WhatsApp, Q5), and a run that shows cards. The org is the run's
    tenant and must be the bound one, and ``CHAT_FOCUS_ORGS`` must name it.
    The member is the verified member of a solo room (:func:`_email_ctx_member`).
    Each input comes from the run boundary, never from the payload (R5).
    """
    if agent_name != _EMAIL_CTX_AGENT or delegated or batch_thread or not shows_cards:
        return None
    org = str(organization_id or "").strip()
    session = str(thread_id or "").strip()
    if not org or not session or org != str(_current_run_org() or "").strip():
        return None
    try:
        from acb_skills import chat_focus
    except ImportError:
        return None
    if not chat_focus.focus_on(org):
        return None
    member = _email_ctx_member()
    if not member:
        return None
    return org, session, member


async def _prime_chat_focus(
    slot: tuple[str, str, str] | None, read: asyncio.Future[Any] | None,
) -> None:
    """Bind the item in focus of this chat into the run, or bind nothing.

    *slot* is :func:`_chat_focus_slot` of this run, and *read* is the read
    that :class:`_EarlyReads` started with it. The run binding must name the
    verified member and this chat. The binding holds this run's id
    (``chat_focus.binding``), so :func:`_chat_focus_block` and each write
    of this turn read it, and a delegated run never does. A run with no
    stored item still binds, so its tool calls can write one. Awaited once
    per turn, after the artifact context binds. Never raises, apart from a
    cancel of the turn.
    """
    if slot is None:
        return
    try:
        from acb_skills import chat_focus
        from acb_skills.write_artifact import artifact_context, derive_artifact_context
    except ImportError:
        return
    org, session, member = slot
    ctx = artifact_context()
    run_id = str(ctx.get("run_id") or "")
    if not run_id or ctx.get("batch_thread") is True:
        return
    if str(ctx.get("member") or "").strip().lower() != member:
        return
    if str(ctx.get("session_id") or "") != session:
        return
    item = None
    if read is not None:
        with contextlib.suppress(Exception):
            item = await read
    derive_artifact_context(**chat_focus.binding(run_id, org, session, member, item))


def _chat_focus_block(agent_name: str) -> str:
    """The orchestrator's block of the item in focus, or ``""``.

    It reads the run binding that :func:`_prime_chat_focus` set, and no
    Redis. It checks the gates again: the agent, the flag of the run's org,
    the verified member of a solo room, and the run id of the binding. So a
    flag turned off drops the block at once. No exception escapes."""
    if agent_name != _EMAIL_CTX_AGENT:
        return ""
    try:
        from acb_skills import chat_focus
        from acb_skills.write_artifact import artifact_context

        org = str(_current_run_org() or "").strip()
        member = _email_ctx_member()
        if not org or not member or not chat_focus.focus_on(org):
            return ""
        ctx = artifact_context()
        return chat_focus.orchestrator_block(
            chat_focus.bound_focus(ctx, member), chat_focus.bound_list(ctx, member))
    except Exception:
        return ""


async def _prime_chat_guidance(agent_name: str) -> None:
    """Bind the guidance of the task in focus into the run, or bind nothing.

    MEM-11 (``memory_architecture.md`` §11.2). Only the orchestrator, and only
    after :func:`_prime_chat_focus`, because the task is the item in focus of
    THIS run. The org and the member come from the run boundary, never from
    the payload (R5). With ``CHAT_GUIDANCE_ORGS`` off, nothing is read or
    bound. Never raises, apart from a cancel of the turn.
    """
    if agent_name != _EMAIL_CTX_AGENT:
        return
    try:
        from orchestrator import chat_guidance
    except ImportError:
        return
    await chat_guidance.prime(str(_current_run_org() or ""), _email_ctx_member())


def _chat_guidance_block(agent_name: str) -> str:
    """The orchestrator's block of the guidance of the task in focus, or ``""``.

    It reads the run binding that :func:`_prime_chat_guidance` set, and no
    database. ``chat_guidance.block`` checks each gate again. No exception
    escapes."""
    if agent_name != _EMAIL_CTX_AGENT:
        return ""
    try:
        from orchestrator import chat_guidance

        return chat_guidance.block(str(_current_run_org() or ""), _email_ctx_member())
    except Exception:
        return ""


async def _prime_chat_glossary(agent_name: str) -> None:
    """Bind the member's glossary terms of the run's org into the run, or bind nothing.

    MEM-10 (``memory_architecture.md`` §11.2). Only the orchestrator, and only
    for the verified member of a solo room. The org and the member come from
    the run boundary, never from the payload (R5). With ``CHAT_GLOSSARY_ORGS``
    off, nothing is read or bound. Never raises, apart from a cancel of the
    turn.
    """
    if agent_name != _EMAIL_CTX_AGENT:
        return
    try:
        from orchestrator import chat_glossary
    except ImportError:
        return
    await chat_glossary.prime(str(_current_run_org() or ""), _email_ctx_member())


def _chat_glossary_block(agent_name: str) -> str:
    """The orchestrator's block of the member's glossary terms, or ``""``.

    It reads the run binding that :func:`_prime_chat_glossary` set, and no
    database. ``chat_glossary.block`` checks each gate again. No exception
    escapes."""
    if agent_name != _EMAIL_CTX_AGENT:
        return ""
    try:
        from orchestrator import chat_glossary

        return chat_glossary.block(str(_current_run_org() or ""), _email_ctx_member())
    except Exception:
        return ""


async def _prime_chat_concerns(
    agent_name: str, *, delegated: bool, shows_cards: bool, batch_thread: bool,
) -> None:
    """Bind the topics that the member watches into the run, or bind nothing.

    PZ-57b (``personalization.md`` §20.1 item 3). Only the orchestrator, in
    the member's own web chat: a run that shows cards, not a batch run and
    not a delegated run, for the verified member of a solo room. The org and
    the member come from the run boundary, never from the payload (R5). With
    ``ASSISTANT_PROFILE_CONCERNS_ORGS`` off, nothing is read or bound. Never
    raises, apart from a cancel of the turn.
    """
    if agent_name != _PROFILE_AGENT or delegated or batch_thread or not shows_cards:
        return
    try:
        from orchestrator import chat_concern
    except ImportError:
        return
    await chat_concern.prime(str(_current_run_org() or ""), _email_ctx_member())


def _chat_concern_block(agent_name: str) -> str:
    """The orchestrator's block of the topics that the member watches, or ``""``.

    It reads the run binding that :func:`_prime_chat_concerns` set, and no
    database. ``chat_concern.block`` checks each gate again. No exception
    escapes."""
    if agent_name != _PROFILE_AGENT:
        return ""
    try:
        from orchestrator import chat_concern

        return chat_concern.block(str(_current_run_org() or ""), _email_ctx_member())
    except Exception:
        return ""


async def _record_chat_focus(owner: str, ctx: Any, calls: list[dict[str, Any]]) -> None:
    """Write the item in focus after the tool *calls* of *owner* (HRD-11a).

    Only the calls write it, never the model's text. *ctx* is the context of
    the run of the chat: the pack call's own, or the parent of a hand-off.
    Only a run that holds its own binding writes (``chat_focus.open_binding``).
    Never raises."""
    if not calls:
        return
    try:
        from acb_skills import chat_focus

        await chat_focus.record_calls(owner, calls, ctx)
    except Exception as exc:  # the item never costs the call
        _log.warning("executor.chat_focus_unwritten", error=type(exc).__name__)


def _without_focus_key() -> dict[str, Any]:
    """The change that takes the binding of the item in focus out of a
    derived run context, so a delegated run reads and writes none (HRD-11a,
    done-when 7). A context with no binding needs no change, so a run with
    the flag off keeps its context as it was."""
    try:
        from acb_skills.chat_focus import FOCUS_KEY
        from acb_skills.write_artifact import artifact_context
    except ImportError:
        return {}
    return {FOCUS_KEY: None} if artifact_context().get(FOCUS_KEY) is not None else {}


# ── The briefing at the start of a chat (WS-63 PZ-34) ───────────────────────
# ``personalization.md`` §15.4. The async prime builds the block, or reads the
# stored copy, and binds it for THIS run only. The sync builder reads the run
# binding and checks each gate again. Fences:
# ``tests/unit/test_executor_briefing_block.py`` and
# ``tests/unit/test_executor_briefing_block_r8.py`` (R8).

#: The Redis namespace of the stored block, through the tenant wrapper (R5).
_BRIEFING_NAMESPACE = "chat-briefing"
#: The life of a stored block. Each turn of the chat in this time reads the
#: same bytes, so the block stays stable in the cached prefix (D-PZ-29).
#: A Forget, a Delete or the switch does not clear a stored block, so one
#: chat can keep a deleted summary for up to this long (D-PZ-38).
_BRIEFING_TTL_S = 24 * 3600
#: The longest wait of a turn for the block: the Redis read, the build and
#: the store. A slower turn gets no block, and the turn goes on at once.
_BRIEFING_TIMEOUT_S = 1.0
#: The run-binding key of the block of THIS run: ``(run_id, org, member,
#: text)``. A delegated run binds its own context and its own run id, so the
#: sync builder never gives it the block of its parent.
_BRIEFING_KEY = "member_briefing"
#: The version of the stored value.
_BRIEFING_VERSION = 1


def _briefing_now() -> Any:
    """The clock of the time line. A seam for the tests."""
    from datetime import UTC, datetime

    return datetime.now(UTC)


def _briefing_redis() -> Any:
    """The tenant Redis client. A seam, so a test passes a fake client."""
    from acb_common.tenant_redis import get_tenant_redis

    return get_tenant_redis()


def _briefing_member_part(member: str) -> str:
    """A hash of the member, so the key holds no address."""
    import hashlib

    return hashlib.sha256(member.encode("utf-8")).hexdigest()[:24]


def _briefing_slot(
    agent_name: str,
    *,
    organization_id: str | None,
    thread_id: str | None,
    delegated: bool,
    shows_cards: bool,
    batch_thread: bool,
) -> tuple[str, str, str] | None:
    """``(org, session, member)`` of a run that may get the block, or None.

    Only the orchestrator, in the member's own chat on the web: a run that is
    not delegated, not a batch run, and that shows cards (a WhatsApp run shows
    none, D115). The org is the run's tenant and must be the bound one. The
    flag must name it (``assistant_profile.briefing_for``, which needs
    ``enabled_for`` too). The run needs a verified member and a solo room
    from the run boundary. Each input comes from the run boundary, never from
    the payload (R5).
    """
    if agent_name != _PROFILE_AGENT or delegated or batch_thread or not shows_cards:
        return None
    org = str(organization_id or "").strip()
    session = str(thread_id or "").strip()
    if not org or not session or org != str(_current_run_org() or "").strip():
        return None
    from acb_common import assistant_profile

    if not assistant_profile.briefing_for(org):
        return None
    member = _verified_run_member()
    if not member or _RUN_SOLO_ROOM.get() is not True:
        return None
    return org, session, member


def _briefing_aware(value: Any) -> Any:
    """A stored time as an aware datetime in UTC, or None."""
    from datetime import UTC, datetime

    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value.strip():
        try:
            at = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return at if at.tzinfo is not None else at.replace(tzinfo=UTC)
    return None


async def _briefing_chats(org: str, session: str, member: str) -> tuple[list[Any], str]:
    """The member's recent chats for the block, and the member's zone.

    One short session of the run's tenant. ``assistant_summaries.recent`` is
    the one reader of the summaries, and it holds the flag, the switch and the
    rules of a chat. The zone is the member's own, read by
    ``personal.stored_zone``, the one read that the due tasks use too. The
    current chat never shows: ``recent`` leaves it out, and so does this.
    """
    from zoneinfo import ZoneInfo

    from acb_common import assistant_profile as ap
    from acb_common.db import tenant_session
    from gateway.assistant_summaries import recent
    from gateway.routes.projects.due_day import zone_name
    from gateway.routes.projects.personal import stored_zone

    async with tenant_session(org) as db:
        found = await recent(db, member, exclude=session)
        zone = zone_name(await stored_zone(db, member))
    tz = ZoneInfo(zone)
    chats: list[Any] = []
    for item in found:
        if item.session_id == session:
            continue
        at = _briefing_aware(item.updated_at)
        chats.append(ap.BriefingChat(
            day=at.astimezone(tz).date() if at is not None else None,
            title=item.title, text=item.text, follow_ups=tuple(item.follow_ups)))
    return chats, zone


class _BriefingReadFailed(RuntimeError):
    """The identity read or the role read of the member failed. The build
    stops, so the store keeps nothing, and the next turn tries again."""


async def _briefing_tasks(org: str, member: str, zone: str) -> list[Any]:
    """At most three of the member's tasks that are due today or overdue.

    ``personal.my_due_tasks`` is the one reader (D-PZ-30), the reader of the
    needs feed. Like the feed, it runs only for a member with
    ``feature:projects``. The member's context comes from
    ``acb_auth.deps.member_context``, as the My Day loop takes it. ⚠️ That
    call binds the member's org as a side effect, so it runs in the task of
    :func:`_briefing_within_budget`, and the run's own binding never changes.
    A context of another org reads nothing.

    ⚠️ A failed read is not "no tasks" (repair round 1, P2-1). The identity
    read gives ``(None, None)`` and sets ``identity_read_failed()``, and the
    role read degrades and sets ``role_read_failed()``. Either one raises
    :class:`_BriefingReadFailed`, so the turn gets no block and the store
    keeps nothing, as ``my_day_loop.departed`` treats the same flag.
    """
    from acb_auth.access import identity_read_failed, role_read_failed
    from acb_auth.deps import member_context
    from acb_common import assistant_profile as ap
    from gateway.routes.projects.due_day import local_date
    from gateway.routes.projects.personal import my_due_tasks

    user = await member_context(member)
    if identity_read_failed() or role_read_failed():
        raise _BriefingReadFailed("the identity or the role read of the member failed")
    if str(getattr(user, "organization_id", "") or "").strip().lower() != org.lower():
        return []
    if not user.has_permission("feature:projects"):
        return []
    answer = await my_due_tasks(user, limit=ap.BRIEFING_TASKS_MAX)
    task_zone = answer.get("timezone") or zone
    tasks: list[Any] = []
    for row in answer.get("rows") or []:
        due = _briefing_aware(row.get("due_at"))
        tasks.append(ap.BriefingTask(
            title=str(row.get("title") or ""),
            due=local_date(task_zone, due) if due is not None else None))
    return tasks


async def _build_member_briefing(org: str, session: str, member: str) -> str:
    """The text of the block, or ``""`` when it holds no item. One build."""
    from zoneinfo import ZoneInfo

    from acb_common import assistant_profile as ap

    chats, zone = await _briefing_chats(org, session, member)
    tasks = await _briefing_tasks(org, member, zone)
    return ap.render_briefing(chats, tasks, at=_briefing_now().astimezone(ZoneInfo(zone)))


async def _briefing_text(org: str, session: str, member: str) -> str:
    """The stored block of this chat and member, else a new build.

    The key is ``tenant_redis.key("chat-briefing", session, member hash)``
    under the run's org. A stored value wins, the empty marker too, so a turn
    after the first runs no read of the database and the bytes stay the
    same. A build stores its text, or the empty marker, for 24 hours. A
    Redis fault raises, so the turn gets no block (§15.4).
    """
    from acb_common.tenant_redis import key, organization_scope

    redis = _briefing_redis()
    with organization_scope(org):
        slot = key(_BRIEFING_NAMESPACE, session, _briefing_member_part(member))
        raw = await redis.get(slot)
    if raw is not None:
        try:
            stored = json.loads(raw)
        except (TypeError, ValueError):
            return ""
        text = stored.get("text") if isinstance(stored, dict) else None
        return text if isinstance(text, str) else ""
    text = await _build_member_briefing(org, session, member)
    value = json.dumps({"v": _BRIEFING_VERSION, "text": text}, ensure_ascii=False)
    with organization_scope(org):
        await redis.setex(slot, _BRIEFING_TTL_S, value)
    return text


def _drop_briefing_result(task: asyncio.Future[Any]) -> None:
    """Read the end of a build that the turn left, so no warning names it."""
    if not task.cancelled():
        task.exception()


async def _briefing_within_budget(org: str, session: str, member: str) -> str:
    """:func:`_briefing_text` within :data:`_BRIEFING_TIMEOUT_S`, else ``""``.

    The work runs in its own task, so a value that it binds (the org of
    ``member_context``) stays in that task. The turn waits for the budget at
    most, and never for a cancel. A slow build, a Redis fault and any other
    fault give ``""`` and a log line with the class only. A cancel of the
    turn cancels the work too.
    """
    task = asyncio.ensure_future(_briefing_text(org, session, member))
    try:
        done, _pending = await asyncio.wait({task}, timeout=_BRIEFING_TIMEOUT_S)
    finally:
        if not task.done():
            task.cancel()
            task.add_done_callback(_drop_briefing_result)
    if task not in done:
        _log.warning("executor.briefing_slow", timeout_s=_BRIEFING_TIMEOUT_S)
        return ""
    if task.cancelled():
        return ""
    exc = task.exception()
    if exc is not None:
        _log.warning("executor.briefing_failed", error=type(exc).__name__)
        return ""
    text = task.result()
    return text if isinstance(text, str) else ""


async def _prime_member_briefing(
    agent_name: str,
    *,
    organization_id: str | None,
    thread_id: str | None,
    delegated: bool,
    shows_cards: bool,
    batch_thread: bool,
) -> None:
    """Bind the briefing block of this turn into the run, or bind nothing.

    ``personalization.md`` §15.4. The gates are :func:`_briefing_slot`. The
    run binding must name the verified member and this chat. The block goes
    into the run binding with this run's id, after ``bind_artifact_context``,
    so :func:`_member_briefing_block` reads it. A delegated run binds its own
    context, so it never inherits the block. Awaited once per turn, after the
    artifact context binds. Never raises, apart from a cancel of the turn.
    """
    slot = _briefing_slot(
        agent_name, organization_id=organization_id, thread_id=thread_id,
        delegated=delegated, shows_cards=shows_cards, batch_thread=batch_thread)
    if slot is None:
        return
    try:
        from acb_skills.write_artifact import artifact_context, derive_artifact_context
    except ImportError:
        return
    org, session, member = slot
    ctx = artifact_context()
    run_id = str(ctx.get("run_id") or "")
    if not run_id or ctx.get("batch_thread") is True:
        return
    if str(ctx.get("member") or "").strip().lower() != member:
        return
    if str(ctx.get("session_id") or "") != session:
        return
    text = await _briefing_within_budget(org, session, member)
    if text:
        derive_artifact_context(**{_BRIEFING_KEY: (run_id, org, member, text)})


def _member_briefing_block(agent_name: str) -> str:
    """The briefing block of this run, or ``""``.

    It reads the run binding that :func:`_prime_member_briefing` set, and no
    database and no Redis. It checks each gate again: the agent, the flag of
    the run's org, the verified member, the solo room, and the run id of the
    binding. So a run whose parent had a block gets none, and a flag turned
    off drops the block at once. No exception escapes.
    """
    if agent_name != _PROFILE_AGENT:
        return ""
    try:
        from acb_common import assistant_profile
        from acb_skills.write_artifact import artifact_context

        org = str(_current_run_org() or "").strip()
        if not org or not assistant_profile.briefing_for(org):
            return ""
        member = _verified_run_member()
        if not member or _RUN_SOLO_ROOM.get() is not True:
            return ""
        ctx = artifact_context()
        entry = ctx.get(_BRIEFING_KEY)
        if not isinstance(entry, tuple) or len(entry) != 4:
            return ""
        run_id, bound_org, bound_member, text = entry
        if not run_id or run_id != ctx.get("run_id") or ctx.get("batch_thread") is True:
            return ""
        if bound_org != org or bound_member != member:
            return ""
        return text if isinstance(text, str) else ""
    except Exception:
        return ""


# ── When to greet (PZ-39, owner 2026-11-06) ─────────────────────────────────
# The chat greets in the first reply of a chat and in the first reply after
# ``today.GREET_GAP_HOURS`` with no message in it. The answer comes from the
# STORED rows of this chat (``chat_message``) in a tenant session, never from
# ``event_payload["messages"]``, which the client sends (R5). An async prime
# step binds the answer into the run, and the sync context builder reads it,
# as the briefing does. A fault, a timeout and an unknown result all give
# "do not greet": a missed hello is harmless and a hello mid-conversation is
# the defect. A run without cards (WhatsApp) has no reachable chat rows of its
# own, so it never greets. Fences: ``tests/unit/test_executor_greet_due.py``
# and ``tests/unit/test_executor_greet_due_r8.py`` (R8).

#: The run-binding key of the answer of THIS run: ``(run_id, org, member,
#: due)``. ``due`` is True or False. A run with NO entry has no decision.
_GREET_KEY = "greet_due"
#: The longest wait of a turn for the read. A slower turn does not greet.
_GREET_TIMEOUT_S = 1.0
#: One read, two answers. First: the server-set time (``created_at``, never the
#: browser's ``timestamp_ms``) of the newest row of this chat that has content,
#: leaving out the rows of THIS turn BY ID: the minted reply (``:rid``) and the
#: member's prompt (``:pid``). Never "the newest user row": a failed prompt
#: write would then hide the previous prompt (PZ-39 repair F1). Second: the
#: server time of the prompt row itself, when it exists. An old prompt row is a
#: re-send, not a new message (F2).
_GREET_READ_SQL = (
    "SELECT "
    "(SELECT (EXTRACT(EPOCH FROM max(created_at)) * 1000)::bigint "
    " FROM chat_message WHERE session_id = :sid AND content <> '' "
    " AND id NOT IN (:rid, :pid)), "
    "(SELECT (EXTRACT(EPOCH FROM created_at) * 1000)::bigint "
    " FROM chat_message WHERE session_id = :sid AND id = :pid AND :pid <> '')"
)


async def _greet_read(
    org: str, session: str, reply_id: str = "", prompt_id: str = "",
) -> tuple[int | None, int | None]:
    """``(last_ms, prompt_ms)``: the server time of the newest earlier row with
    content, and of this turn's prompt row. Each is None when absent."""
    from acb_common.db import tenant_session
    from sqlalchemy import text

    async with tenant_session(org) as db:
        row = (await db.execute(text(_GREET_READ_SQL), {
            "sid": session, "rid": reply_id or "", "pid": prompt_id or ""})).first()
    last, prompt = (row[0], row[1]) if row else (None, None)
    return (None if last is None else int(last), None if prompt is None else int(prompt))


async def _greet_decision(
    org: str, session: str, turn_ids: tuple[str, ...] = (),
) -> bool:
    """True when this turn opens a conversation. False on any fault.

    *turn_ids* is ``(reply_id, prompt_id)``. The gateway route passes them, and
    the request supplies both ids. The read skips those rows only. It stays
    bound to the run's org, member and session (R5), so a client can change
    only its own greeting: naming older rows of its chat can add one
    greeting, and nothing else. A turn with no new member message (no
    prompt id, or a prompt row older than the gap: a regenerate or a retry)
    never greets (F2). The gap is measured on ``chat_message.created_at``,
    which the database sets for EVERY row (``DEFAULT now()``, and no writer
    sets it). So a browser clock cannot move it (F3). A row that a bulk
    import wrote reads as the time of the import."""
    from acb_common.today import GREET_GAP_HOURS, greet_due

    reply_id = turn_ids[0] if len(turn_ids) > 0 else ""
    prompt_id = turn_ids[1] if len(turn_ids) > 1 else ""
    if not prompt_id:
        return False
    try:
        last_ms, prompt_ms = await asyncio.wait_for(
            _greet_read(org, session, reply_id, prompt_id),
            timeout=_GREET_TIMEOUT_S)
        now_ms = int(_briefing_now().timestamp() * 1000)
        if prompt_ms is not None and now_ms - prompt_ms >= GREET_GAP_HOURS * 3600 * 1000:
            return False
        return greet_due(last_ms, now_ms, first_reply=last_ms is None)
    except Exception as exc:
        _log.warning("executor.greet_read_failed", error=type(exc).__name__)
        return False


async def _prime_greet_due(
    agent_name: str,
    *,
    organization_id: str | None,
    thread_id: str | None,
    delegated: bool,
    shows_cards: bool,
    batch_thread: bool,
    turn_ids: tuple[str, ...] = (),
) -> None:
    """Bind the greeting decision of this turn into the run, or bind nothing.

    Same gates as the briefing without its flag: the orchestrator, a run that
    is not delegated, not batch and that shows cards, the run's own org, a
    verified member and a solo room. All from the run boundary (R5). A run
    that fails a gate gets NO decision, and its part-of-day line keeps the old
    rule (first reply of the conversation only). A decided run binds True or
    False. Never raises, apart from a cancel of the turn."""
    if agent_name != _PROFILE_AGENT or delegated or batch_thread or not shows_cards:
        return
    org = str(organization_id or "").strip()
    session = str(thread_id or "").strip()
    if not org or not session or org != str(_current_run_org() or "").strip():
        return
    member = _verified_run_member()
    if not member or _RUN_SOLO_ROOM.get() is not True:
        return
    try:
        from acb_common import assistant_profile
        from acb_skills.write_artifact import artifact_context, derive_artifact_context

        if not assistant_profile.enabled_for(org):
            return
        ctx = artifact_context()
        run_id = str(ctx.get("run_id") or "")
        if not run_id or ctx.get("batch_thread") is True:
            return
        if str(ctx.get("session_id") or "") != session:
            return
        due = await _greet_decision(org, session, tuple(turn_ids))
        derive_artifact_context(**{_GREET_KEY: (run_id, org, member, due)})
    except ImportError:
        return


def _greet_due_now() -> bool | None:
    """The decision of this run: True, False, or None when none was made.
    Reads no database."""
    try:
        from acb_skills.write_artifact import artifact_context

        org = str(_current_run_org() or "").strip()
        member = _verified_run_member()
        if not org or not member or _RUN_SOLO_ROOM.get() is not True:
            return None
        ctx = artifact_context()
        entry = ctx.get(_GREET_KEY)
        if not isinstance(entry, tuple) or len(entry) != 4:
            return None
        run_id, bound_org, bound_member, due = entry
        if not run_id or run_id != ctx.get("run_id") or ctx.get("batch_thread") is True:
            return None
        if bound_org != org or bound_member != member or not isinstance(due, bool):
            return None
        return due
    except Exception:
        return None


# ── Celebrations (WS-63 PZ-43, personalization.md §16.6) ────────────────────
# The birthday, the festival picks and the work anniversary of the member. The
# async prime step reads ONE row in a tenant session (``celebrations.READ_SQL``)
# and binds it into the run. The sync context builder reads the binding and
# asks the pure ``celebrations.celebration_line`` for the line, at the member's
# zone. The line appears in the first reply of the member's local day only,
# because it needs no assistant reply since local midnight. A fault, a timeout
# and the flag off all give no line. Fence: ``tests/unit/test_celebrations.py``.

_CELEBRATION_KEY = "celebration_state"
_CELEBRATION_TIMEOUT_S = 1.0


async def _celebration_read(org: str, member: str) -> tuple[Any, Any, Any]:
    """``(celebrations, last_reply_at, join_date)`` of *member* in *org*."""
    from acb_common import celebrations
    from acb_common.db import tenant_session
    from sqlalchemy import text

    since = celebrations.lookback_since(_briefing_now())
    async with tenant_session(org) as db:
        row = (await db.execute(text(celebrations.READ_SQL), {
            "org": org, "m": member, "since": since})).first()
    return (row[0], row[1], row[2]) if row else (None, None, None)


async def _prime_celebrations(
    agent_name: str,
    *,
    organization_id: str | None,
    thread_id: str | None,
    delegated: bool,
    shows_cards: bool,
    batch_thread: bool,
) -> None:
    """Bind the celebration state of this turn into the run, or bind nothing.

    The gates are those of the briefing: the orchestrator, a run that is not
    delegated, not batch and that shows cards, the run's own org, a verified
    member and a solo room, all from the run boundary (R5). The flag
    ``CELEBRATIONS_ORGS`` must name the org. Never raises, apart from a cancel."""
    if agent_name != _PROFILE_AGENT or delegated or batch_thread or not shows_cards:
        return
    org = str(organization_id or "").strip()
    session = str(thread_id or "").strip()
    if not org or not session or org != str(_current_run_org() or "").strip():
        return
    member = _verified_run_member()
    if not member or _RUN_SOLO_ROOM.get() is not True:
        return
    try:
        from acb_common import celebrations
        from acb_skills.write_artifact import artifact_context, derive_artifact_context

        if not celebrations.celebrations_for(org):
            return
        # The profile of this run (cached, one read a minute) says whether
        # anything is set. Nothing set: no query. Unknown: ask the database.
        _member_profile_entry(agent_name)
        if _CELEBRATIONS_SET.get((org, member)) is False:
            return
        ctx = artifact_context()
        run_id = str(ctx.get("run_id") or "")
        if not run_id or ctx.get("batch_thread") is True:
            return
        if str(ctx.get("session_id") or "") != session:
            return
        state = await asyncio.wait_for(
            _celebration_read(org, member.strip().lower()), timeout=_CELEBRATION_TIMEOUT_S)
        derive_artifact_context(**{_CELEBRATION_KEY: (run_id, org, member, state)})
    except ImportError:
        return
    except Exception as exc:
        _log.warning("executor.celebration_read_failed", error=type(exc).__name__)


def _celebration_line(agent_name: str, zone: str | None) -> str:
    """The celebration line of this run, or ``""``. Reads the binding that
    :func:`_prime_celebrations` set, and no database. It checks each gate
    again, so a flag turned off drops the line at once. No exception escapes."""
    if agent_name != _PROFILE_AGENT:
        return ""
    try:
        from acb_common import celebrations
        from acb_skills.write_artifact import artifact_context

        org = str(_current_run_org() or "").strip()
        member = _verified_run_member()
        if not org or not member or _RUN_SOLO_ROOM.get() is not True:
            return ""
        if not celebrations.celebrations_for(org):
            return ""
        ctx = artifact_context()
        entry = ctx.get(_CELEBRATION_KEY)
        if not isinstance(entry, tuple) or len(entry) != 4:
            return ""
        run_id, bound_org, bound_member, state = entry
        if not run_id or run_id != ctx.get("run_id") or ctx.get("batch_thread") is True:
            return ""
        if bound_org != org or bound_member != member:
            return ""
        raw, last_reply_at, join_date = state
        from acb_common.assistant_profile import _as_dict

        return celebrations.celebration_line(
            _as_dict(raw),
            now=_briefing_now(), zone=zone, join_date=join_date, last_reply_at=last_reply_at)
    except Exception:
        return ""


# ── The sent acts of this chat (task 3594, chat_organization.md §16.3) ──────
# Run a8ad07f3 (2026-11-16): turn 2 did not see that turn 1 sent a mail, sent
# it again, and then said that neither mail went. The async prime step reads
# the last sent acts of this chat from the card record (``card_record.
# sent_acts``), as the member, and binds them into the run. The sync context
# builder states them, one fact line each, then one rule line. The block rides
# the run context (instructions), never a stored message, and the persona
# does not change. A fault, a timeout and the flag off all give no line, and
# the turn runs as before. Fence: ``tests/unit/test_sent_record.py``.

_SENT_ACTS_KEY = "sent_acts"
#: The longest wait of a turn for the read. A slower read gives no line.
_SENT_ACTS_TIMEOUT_S = 1.0


async def _prime_sent_acts(
    agent_name: str,
    *,
    organization_id: str | None,
    thread_id: str | None,
    delegated: bool,
    batch_thread: bool,
) -> None:
    """Bind the sent acts of this chat into the run, or bind nothing.

    Gates: a run that is not delegated and not batch, the run's own org, a
    verified member, and ``CHAT_CARD_RECORD_ORGS`` for the org
    (``card_record.record_allowed``). The run binding must name the member and
    this chat. All of it comes from the run boundary, never from input (R5). A
    chat that holds untrusted input still gets the line. Never raises, apart
    from a cancel of the turn."""
    _ = agent_name  # each agent of the member's own chat gets the line
    if delegated or batch_thread:
        return
    org = str(organization_id or "").strip()
    session = str(thread_id or "").strip()
    if not org or not session or org != str(_current_run_org() or "").strip():
        return
    member = _verified_run_member()
    if not member:
        return
    try:
        from acb_skills.write_artifact import artifact_context, derive_artifact_context

        from orchestrator import card_record

        if not card_record.record_allowed(org):
            return
        ctx = artifact_context()
        run_id = str(ctx.get("run_id") or "")
        if not run_id or ctx.get("batch_thread") is True:
            return
        if str(ctx.get("session_id") or "") != session:
            return
        if str(ctx.get("member") or "").strip().lower() != member:
            return
        acts = await card_record.sent_acts(org, session, member,
                                           timeout_s=_SENT_ACTS_TIMEOUT_S)
        if acts:
            derive_artifact_context(**{_SENT_ACTS_KEY: (run_id, org, member, tuple(acts))})
    except ImportError:
        return
    except Exception as exc:  # fail open: no line, the turn runs as before
        _log.warning("executor.sent_acts_read_failed", error=type(exc).__name__)


def _sent_acts_block(agent_name: str) -> str:
    """The sent acts of this run, or ``""``. It reads the binding that
    :func:`_prime_sent_acts` set, and no database. It checks the flag, the
    org, the member and the run id again, so a delegated run never gets the
    block of its parent, and a flag turned off drops it at once. No exception
    escapes."""
    _ = agent_name
    try:
        from acb_skills.write_artifact import artifact_context

        from orchestrator import card_record

        org = str(_current_run_org() or "").strip()
        member = _verified_run_member()
        if not org or not member or not card_record.record_allowed(org):
            return ""
        ctx = artifact_context()
        entry = ctx.get(_SENT_ACTS_KEY)
        if not isinstance(entry, tuple) or len(entry) != 4:
            return ""
        run_id, bound_org, bound_member, acts = entry
        if not run_id or run_id != ctx.get("run_id") or ctx.get("batch_thread") is True:
            return ""
        if bound_org != org or bound_member != member:
            return ""
        return card_record.sent_acts_text(list(acts))
    except Exception:
        return ""


# ── The tool packs of the one assistant (WS-67 OA-7c) ───────────────────────
# ``one_assistant_context.md`` §4.2.2 and §4.2.8. Layer (a) in a live run.
# The read starts beside the load (:func:`_start_pack_turn`), the apply runs
# after ``_apply_agent_md_overrides`` and before ``_inject_agent_tools``
# (``_tool_injection._apply_tool_packs``), and the run key and the record go
# into the run binding after ``bind_artifact_context``. With the flag off the
# read never starts, so no pack state is read or written. Fences:
# ``tests/unit/test_tool_packs_choice.py`` and ``tests/unit/test_tool_packs_off.py``.

#: The agent whose own chat runs load tool packs.
_PACK_AGENT = "orchestrator"


async def _named_packs(
    organization_id: str, member: str, words: str, allowed: frozenset[str],
) -> frozenset[str]:
    """The packs that *words* name by a name that only this member knows (TC-3b,
    ``team_chats.md`` §7.4): the pack of the team chats, for the title of a
    group that the member reads.

    It reads nothing for an org or a member that has no such pack, and for
    words that load the pack already. The org and the member come from the run
    boundary (R5). It never raises: a fault names no pack."""
    from acb_skills import tool_packs

    slug = tool_packs.TEAM_CHATS_PACK
    if slug not in allowed or not words or tool_packs.matched_layer(slug, words) is not None:
        return frozenset()
    try:
        from gateway.team_chat_words import names_a_group

        return frozenset({slug}) if await names_a_group(
            organization_id, member, words) else frozenset()
    except Exception as exc:  # the class only
        _log.warning("executor.team_chat_titles_unread", error=type(exc).__name__)
        return frozenset()


def _start_pack_turn(
    agent_name: str,
    organization_id: str | None,
    thread_id: str | None,
    *,
    member: str,
    delegated: bool,
    solo_room: bool | None,
    batch_thread: bool,
    shows_cards: bool,
    resume_tool: str = "",
    whatsapp: bool = False,
) -> asyncio.Future[Any] | None:
    """Start the read of layer (a) beside the load, or None (§4.2.2).

    G2 (task 3494): *whatsapp* is the member's own WhatsApp turn of the batch
    path (:func:`_whatsapp_pack_turn_due`). It needs the same gates but a card
    channel: the orchestrator, no delegation, a solo room, a chat thread, a
    bound org and the verified member. Its packs are the read packs of
    ``tool_packs.batch_allowed``, only while ``packs_batch_on`` names the org.
    It reads no surface and no resume tool, and its sticky state lives in
    ``tool_packs.BATCH_NAMESPACE``.

    Packs act only in the stream run of the orchestrator, in the member's own
    chat on the web, with a verified member and an org that the flag names.
    So a delegated run, a shared room, a batch run (the WhatsApp path, D115,
    and each run with no chat) and a run that shows no card load no pack.
    Each input comes from the run boundary, never from the payload (R5).

    It is the ONE caller of ``tool_packs.packs_on``. With no pack on for the
    org it starts nothing, so it reads and writes no pack state. The task
    counts the turn and reads the sticky packs (``tool_packs.begin_turn``),
    and it gives that turn and the allowed slugs.

    RESUME-2a review, P1-B: *resume_tool* is the tool name of the stored call
    of a continuation run, from the server's ``resume_call`` kwarg only
    (R11). The pack that holds it, and a code-first pack that follows it
    (``tool_packs.resume_packs``, within the allowed packs), go into the turn as packs used now
    (``tool_packs.with_resume_pack``), so the run holds the stored tool. It
    lifts no guard above, and an admin toggle still drops the pack.
    """
    if agent_name != _PACK_AGENT or delegated or solo_room is not True:
        return None
    if whatsapp:
        # G2: a WhatsApp turn shows no card by design (D115). It never resumes.
        if batch_thread or not thread_id or not organization_id or resume_tool:
            return None
    elif batch_thread or not shows_cards or not thread_id or not organization_id:
        return None
    verified = _verified_run_member()
    if not verified or str(member or "").strip().lower() != verified:
        return None
    try:
        from acb_common.assistant_profile import sent_words
        from acb_skills import tool_packs
    except ImportError:
        return None
    allowed = tool_packs.packs_on(organization_id)
    if whatsapp:
        # RSA-3 row E: the apply decides for a mail pack (``_batch_mail_open``).
        allowed = (tool_packs.batch_allowed(
                       allowed, mail=tool_packs.specialists_retired_on(organization_id))
                   if tool_packs.packs_batch_on(organization_id) else frozenset())
    if not allowed:
        return None
    # WS-63 D-PZ-37: the words that the member SENT, typed or tapped. A tapped
    # pill "Draft a reply to the email from Acme" holds no typed words, and it
    # must still load the email pack. These words only choose tools, and they
    # change no guard. The typed words stay the one value that grounds a write.
    words = sent_words()
    # OA-7d: the app of the dock. The gateway cleaned it and bound it for this
    # run, and begin_turn cleans it again. It adds the core pack of that app
    # only when the flag allows it, and it changes no guard.
    surface = "" if whatsapp else tool_packs.current_surface()
    holds = tool_packs.resume_packs(resume_tool, allowed, organization_id) if resume_tool else ()

    async def _read() -> tuple[Any, frozenset[str]]:
        if whatsapp:  # G2: the sticky state of the WhatsApp channel only
            turn = await tool_packs.begin_turn(
                organization_id, thread_id, verified, words, surface,
                namespace=tool_packs.BATCH_NAMESPACE)
        else:
            turn, named = await asyncio.gather(
                tool_packs.begin_turn(organization_id, thread_id, verified, words, surface),
                _named_packs(organization_id, verified, words, allowed))
            if named:
                turn = dataclasses.replace(turn, named=named)
        for hold in holds:
            turn = tool_packs.with_resume_pack(turn, hold)
        return turn, allowed

    return asyncio.ensure_future(_read())


async def _open_build_scope(
    stack: contextlib.ExitStack,
    pack_apply: Any,
    caller_thread_id: str | None,
    *,
    delegated: bool,
) -> str | None:
    """Open ``acb_llm.attribution.build_scope`` for a Studio turn (STU-J3b-2a).

    Returns the key that it bound, or None. ``ai_studio_rows/J3b.md``
    decisions 2 to 4. It binds a key only when each of these is true:

    * the run is not delegated, so a child run keeps the key of its parent;
    * the chat route named the thread, so a batch run binds nothing;
    * ``"studio"`` is in the packs of this turn (``pack_apply.record.slugs``);
    * :func:`_tool_injection._studio_member_open` is True. The slug alone is
      not proof: ``_drop_pack_unless_studio`` loads it as an empty pack for
      an org that ``STUDIO_ORGS`` lacks.

    🔴 **The key is derived on the server** (R5): the bound tenant and the
    thread id that the chat route already checked (``build_key``). It never
    reads the request body, the page facts or a header. *stack* closes the
    scope in the generator's ``finally``. It never raises.
    """
    try:
        if delegated or not str(caller_thread_id or "").strip():
            return None
        slugs = getattr(getattr(pack_apply, "record", None), "slugs", None) or ()
        if "studio" not in slugs:
            return None
        from orchestrator._tool_injection import _studio_member_open

        if not await _studio_member_open():
            return None
        from acb_llm.attribution import build_key, build_scope

        key = build_key(caller_thread_id)
        if not key:
            return None
        stack.enter_context(build_scope(key))
        return key
    except Exception as exc:  # the run ceiling still covers the turn
        _log.info("executor.build_scope_unbound", error_type=type(exc).__name__)
        return None


async def _apply_pack_turn(
    task: asyncio.Future[Any] | None,
    agents: list[Any],
    run_ctx: dict[str, Any],
    *,
    agent_name: str,
    tool_scope: list[str] | None,
    agent_config: dict[str, Any] | None,
    is_authorized: Any = None,
    read_only: bool = False,
    batch_mail: bool | None = None,
) -> Any:
    """Await the read of :func:`_start_pack_turn` and apply layer (a).

    Returns the ``_tool_injection.PackApply`` of the run, or None when no pack
    loads and no pack is left to offer. A fault loads no pack and never fails
    the turn: the run then has the tools and the persona of a run with the
    flag off.

    WS-67 OA-7e: it offers layer (b) too (``offer_loader``). The run then
    holds ``load_skill_tools`` for each allowed pack that layer (a) did not
    load. This is the one caller that passes it, so only the run that layer
    (a) serves gets the tool. WS-67 OA-7i: *is_authorized* is the run's grant
    check, which the MCP lookahead of the loader plan reads.

    G2 (task 3494): *read_only* is the WhatsApp turn of the batch path. It
    offers no ``find_tools``, and the apply keeps the read tools of each pack
    only. RSA-3 row E: where the turn retires its specialists, the apply
    itself offers the loader and adds the acts that park behind Confirm.
    """
    if task is None:
        return None
    try:
        turn, allowed = await task
        from orchestrator._tool_injection import _apply_tool_packs
        from orchestrator.agents import PACK_DELEGATION_BULLETS

        if read_only:
            return await _apply_tool_packs(
                agents, turn, run_ctx, allowed=allowed, agent_name=agent_name,
                tool_scope=tool_scope, agent_config=agent_config,
                bullets=PACK_DELEGATION_BULLETS, offer_loader=False,
                is_authorized=is_authorized, read_only=True, batch_mail=batch_mail,
            )
        return await _apply_tool_packs(
            agents, turn, run_ctx, allowed=allowed, agent_name=agent_name,
            tool_scope=tool_scope, agent_config=agent_config,
            bullets=PACK_DELEGATION_BULLETS, offer_loader=True,
            is_authorized=is_authorized,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # a pack never costs the turn
        _log.error("executor.packs_refused", reason="apply_failed",
                   error_type=type(exc).__name__)
        return None


async def _pack_switch_event(
    task: asyncio.Future[Any] | None, applied: Any, run_ctx: dict[str, Any],
    *, agent_name: str,
) -> dict[str, Any] | None:
    """The CUSTOM event ``chat_pack_switched`` for this turn, or None (WT-4,
    ``one_assistant_context.md`` §9.4).

    It is a signal beside layer (a), not a router: it compares the sticky set
    that ``begin_turn`` read with the packs that the apply loaded
    (``tool_packs.pack_switch_label``). The flag off gives no task, so None.
    A held chat gets None. The hold is READ through ``_tool_injection._pack_held``
    and never written, cleared or re-keyed, and a Redis fault reads as held
    (it fails closed). The org is the bound tenant, never request input (R5).
    The event rides ``_ProfileMarkHold``, so a turn that never answers sends
    none. It never raises.

    STL-7 (``one_assistant_context.md`` §11.5.5, D244): an org on
    ``tool_packs.seamless_on`` gets None. The member reads no line about packs.
    Fence: ``tests/unit/test_seamless_tools.py::test_no_switch_event``."""
    if task is None or applied is None or not task.done() or task.cancelled():
        return None
    try:
        turn, _allowed = task.result()
        from acb_skills import tool_packs

        if tool_packs.seamless_on(getattr(applied.record, "org", "")):
            return None
        label = tool_packs.pack_switch_label(turn, applied.record.slugs)
        if label is None:
            return None
        from orchestrator._tool_injection import _pack_held

        if await _pack_held(agent_name, run_ctx):
            return None
        return {"type": "CUSTOM", "name": tool_packs.PACK_SWITCH_EVENT,
                "value": {"label": label}}
    except Exception:  # a line never costs the turn
        return None


def _quiet_names() -> frozenset[str]:
    """The tool names whose step rows this run drops from the stream. Empty
    means that each row shows.

    Two flags add names, and the union is the set. STL-7: an org on
    ``tool_packs.seamless_on`` drops ``load_skill_tools`` and ``find_tools``.
    SBX-21b (``agent_sandbox.md`` §12.11 decision 2): an org on
    ``user_tool_build.inline_on`` drops ``build_tool``, ``run_tool`` and
    ``find_tools``, through ``tool_gap_path.inline_quiet_names``, because the
    executor never imports the engine. Both read the bound tenant, never
    request input (R5). A fault in one reader reads as off for that flag
    only."""
    names: set[str] = set()
    try:
        from acb_common.db import current_tenant

        org = current_tenant()
    except Exception:  # no bound tenant reads as off
        return frozenset()
    try:
        from acb_skills.tool_packs import FIND_TOOL, LOAD_TOOL, seamless_on

        if seamless_on(org):
            names |= {LOAD_TOOL, FIND_TOOL}
    except Exception:  # the stream of today after a fault
        pass
    try:
        from orchestrator.tool_gap_path import inline_quiet_names

        names |= inline_quiet_names(org)
    except Exception:  # the stream of today after a fault
        pass
    return frozenset(names)


def _quiet_pack_calls(names: frozenset[str]) -> Callable[[Any], bool]:
    """The ONE step filter of the stream (STL-7, ``one_assistant_context.md``
    §11.5.5, and SBX-21b, ``agent_sandbox.md`` §12.11 decision 2). It drops
    the step rows of the tools in *names*, which :func:`_quiet_names` gives.

    It gives ``hides(event)``. A ``TOOL_CALL_START`` of one of the tools
    marks its call id, and each ``TOOL_CALL_*`` frame of a marked id is
    hidden: the start, the arguments, a partial, the end and the result. Any
    other event shows, so a ``confirmation_requested`` card of a write always
    reaches the member. The caller calls it on EVERY event, in order, and
    hides an event only at the point where it sends it. So the idle watchdog
    and the loop guard still count the frames before the filter, and a slow
    ``find_tools`` or ``build_tool`` still parks the watchdog. With *names*
    empty each event shows, so the stream keeps its bytes. Fence:
    ``tests/unit/test_seamless_tools.py``."""
    if not names:
        return lambda _event: False
    quiet: set[str] = set()

    def hides(event: Any) -> bool:
        if not isinstance(event, dict):
            return False
        kind = str(event.get("type") or "")
        if not kind.startswith("TOOL_CALL_"):
            return False
        cid = str(event.get("toolCallId") or "")
        if kind == "TOOL_CALL_START" and cid:
            # A provider can use a call id again. The newest start decides, so
            # the row of a later write with the same id shows.
            if event.get("toolCallName") in names:
                quiet.add(cid)
            else:
                quiet.discard(cid)
        return bool(cid) and cid in quiet

    return hides


def _pack_loader(agent: Any) -> Any | None:
    """The ``LoadSkillTools`` of the run's view of *agent*, or None."""
    try:
        from acb_skills.tool_packs import LoadSkillToolsProvider
    except ImportError:
        return None
    for provider in getattr(agent, "context_providers", None) or []:
        if isinstance(provider, LoadSkillToolsProvider):
            return provider.loader
    return None


def _pack_finder(agent: Any) -> Any | None:
    """The ``FindTools`` of the run's view of *agent* (WS-67 TS-2a), or None.
    Only a run with ``TOOL_SEARCH_ORGS`` on for its org holds one."""
    try:
        from acb_skills.tool_packs import FindToolsProvider
    except ImportError:
        return None
    for provider in getattr(agent, "context_providers", None) or []:
        if isinstance(provider, FindToolsProvider):
            return provider.finder
    return None


def _pack_loader_offer(agent: Any) -> tuple[str, ...]:
    """The packs that the run still offers to load (layer (b)), for the pack
    items of the turn-kind request (WS-67 OA-7f). Empty when the run has no
    loader, so a room and a run with the flag off send none.
    Each pack is one that layer (a) did not load and that fits the caps."""
    loader = _pack_loader(agent)
    return tuple(loader.offered) if loader is not None else ()


def _apply_turn_pack_items(agents: list[Any], tier_run: Any) -> None:
    """Hand the packs of the turn-kind answer to the loader of the run
    (WS-67 OA-7f). The provider loads them in ``before_run``, so the first
    model request holds them and no request is added. Never raises."""
    slugs = tuple(getattr(tier_run, "packs", ()) or ())
    if not slugs or not agents:
        return
    try:
        loader = _pack_loader(agents[0])
        if loader is not None:
            kept = loader.set_early(slugs)
            _log.info("executor.packs_turn_kind", asked=list(slugs), kept=list(kept))
    except Exception as exc:  # a pack never costs the turn
        _log.error("executor.packs_refused", reason="turn_kind_items",
                   error_type=type(exc).__name__)


def _log_request_tools_view(agents: list[Any], agent_name: str) -> list[Any]:
    """*agents*, with the first one on the per-run views of the stream run.
    Never raises. Each view comes from ``agent_with_providers``, as the
    loader's does.

    WS-67 OA-8f: for the orchestrator only, a view that logs the tools of
    each model request (``executor.request_tools``): the count actually sent
    and a short hash of the names, with the tools of a context provider and
    of an MCP server.

    HRD-1: the next view carries ``acb_skills.unknown_tool.UnknownToolProvider``,
    the one answer to a call of a tool that the run did not load, through the
    one hook :func:`_unknown_tool_view`. It goes after each seam of
    ``_inject_agent_tools``, so its chat middleware runs inside the hold,
    steer and number-check middleware, and rewrites the messages that they
    pass on. Only the tier policy view comes later.

    HRD-1c: the stream run of EVERY agent gets that view, not only the
    orchestrator. A member chats with the email assistant or the Projects
    assistant directly, or names an agent in a room, and the member can quote
    the model's text from any agent. The stream run is never a step: its one
    caller is the chat route of the gateway, which always names a chat. An
    agent that is not the orchestrator holds no loader, so its answer names
    only a tool of its own request and never loads a pack."""
    if not agents:
        return agents
    # Task 6391: the Gemini adapter, for each agent, before the two views
    # below. The HRD-1 view stays last.
    agents = _gemini_view(agents, agent_name)
    if agent_name == _PACK_AGENT:
        try:
            from agent_framework import Agent

            if isinstance(agents[0], Agent):
                from acb_skills.tool_guard import LogRequestToolsProvider

                from orchestrator._native_run_context import agent_with_providers

                agents[0] = agent_with_providers(
                    agents[0], [LogRequestToolsProvider(agent_name)])
        except Exception as exc:  # a log never costs the turn
            _log.warning("executor.request_tools_log_off", error_type=type(exc).__name__)
    # HRD-1 and HRD-1c: the answer to an unknown tool name, last, for each agent.
    return _unknown_tool_view(agents, step=False)


def _unknown_tool_view(agents: list[Any], *, step: bool) -> list[Any]:
    """*agents*, with the first one on a per-run view that carries
    ``acb_skills.unknown_tool.UnknownToolProvider`` (HRD-1, HRD-1b).

    The ONE hook of the answer to a call of an unknown tool name. The stream
    run of each agent (:func:`_log_request_tools_view`, HRD-1c) and each batch
    run (:func:`_assemble_batch_agents`) call it. A delegated agent, a worker
    and a self-anneal retry run through the batch run, so they get it there.
    The model then reads the HRD-1 text, and never MAF's own text. *step* is
    True for a delegated run or a run with no chat: its text names no pack,
    and it never asks a loader. A Copilot SDK agent is not a MAF ``Agent``,
    so it gets no view. Never raises: a fault leaves MAF's text, as before."""
    if not agents:
        return agents
    try:
        from agent_framework import Agent

        if not isinstance(agents[0], Agent):
            return agents
        from acb_skills.unknown_tool import UnknownToolProvider

        from orchestrator._native_run_context import agent_with_providers

        provider = UnknownToolProvider(step=step)
        view = agent_with_providers(agents[0], [provider])
        if provider.autoload is not None:
            # Task 6983: FIRST, so it reads the run's live tool list. The view is a
            # copy with a new list, so the agent of another run never changes.
            view.middleware = [provider.autoload, *list(getattr(view, "middleware", None) or [])]
        agents[0] = view
    except Exception as exc:  # the better text never costs the turn
        _log.warning("executor.unknown_tool_view_off", error_type=type(exc).__name__)
    return agents


def _gemini_view(agents: list[Any], agent_name: str) -> list[Any]:
    """*agents*, with the first one on a per-run view that carries
    ``acb_skills.gemini_adapter.GeminiAdapterProvider`` (task 6391).

    The ONE hook of the Gemini request shape. The stream run of each agent
    (:func:`_log_request_tools_view`) and each batch run
    (:func:`_assemble_batch_agents`) call it. The adapter changes a model
    step only when a Gemini model serves it, so a Claude run sends the same
    bytes as before (fence: ``tests/unit/test_gemini_adapter.py``). A
    Copilot SDK agent is not a MAF ``Agent``, so it gets no view. Never
    raises: a fault leaves the run as before."""
    if not agents:
        return agents
    try:
        from agent_framework import Agent

        if not isinstance(agents[0], Agent):
            return agents
        from acb_skills.gemini_adapter import GeminiAdapterProvider

        from orchestrator._native_run_context import agent_with_providers

        agents[0] = agent_with_providers(agents[0], [GeminiAdapterProvider(agent_name)])
    except Exception as exc:  # the request shape never costs the turn
        _log.warning("executor.gemini_view_off", error_type=type(exc).__name__)
    return agents


def _log_pack_request_tools(agents: list[Any]) -> None:
    """Log the tool count of a run that loaded packs, after the injection.

    The cap of layer (a) reads an estimate before the injection
    (``_tool_injection._pack_base_count``), and this line gives the true
    count, so OA-8e can measure the gap. STL-1: the cap is the guard of the
    bound tenant (``tool_packs.tool_cap``), 128 with seamless tools on."""
    try:
        from acb_common.db import current_tenant
        from acb_skills.tool_packs import seamless_on, tool_cap
    except ImportError:
        return
    cap = tool_cap(seamless_on(current_tenant()))
    count = len(_agent_tool_names(agents[0])) if agents else 0
    # OA-8f: the load tool rides in a context provider, so no pool holds it.
    # The estimate counts it (``_apply_tool_packs``), so the true count does too.
    # STL-3: count it when it is on the run, also with an empty offer (seamless
    # tools on, each allowed pack held). With seamless off, the loader is on
    # the run only with an offer, so the count does not change.
    if agents and _pack_loader(agents[0]) is not None:
        count += 1
    # WS-67 TS-2a: ``find_tools`` rides in a context provider too, and the
    # estimate counts it when the search is on (D222 decision 13).
    if agents and _pack_finder(agents[0]) is not None:
        count += 1
    log = _log.warning if count > cap else _log.info
    log("executor.pack_request_tools", tools=count, cap=cap)


def _pack_left_block(agent_name: str) -> str:
    """Task 1747: the line that names the sticky packs that left this chat
    at the start of the turn (``tool_packs.left_line``), or "".

    It reads the record of the packs from the run binding, which
    ``_apply_tool_packs`` built and the run bound after
    ``bind_artifact_context``. A delegated run drops the record, so it gets no
    line. The line is part of the context of the turn, after the cache break,
    so the persona keeps its bytes. Never raises.

    RSA-2 (B4): beside it, ``tool_packs.retired_off_line`` names the packs of
    a retired owner that an admin turned off. ``left_line`` gives "" when no
    sticky pack left, so the off line is a second call, not a branch of it."""
    if agent_name != _PACK_AGENT:
        return ""
    try:
        from acb_skills.tool_packs import PACKS_KEY, left_line, retired_off_line
        from acb_skills.write_artifact import artifact_context

        run = artifact_context().get(PACKS_KEY)
        return " ".join(filter(None, (left_line(run), retired_off_line(run))))
    except Exception:
        return ""


def _skill_reconnect_block(agent_name: str) -> str:
    """WS-STU I10c-1: the line that names each skill that a broken connection
    of the member kept out of this turn, and the provider to reconnect
    (``_tool_injection.skill_reconnect_line``), or "".

    It reads the run binding, which the stream path derived after
    ``bind_artifact_context``, never the payload (R5). A delegated run drops
    the key, so it gets no line. After the cache break, as
    :func:`_pack_left_block`. Never raises."""
    if agent_name != _PACK_AGENT:
        return ""
    try:
        from acb_skills.write_artifact import artifact_context

        from orchestrator._tool_injection import SKILL_RECONNECT_KEY, skill_reconnect_line

        return skill_reconnect_line(artifact_context().get(SKILL_RECONNECT_KEY))
    except Exception:
        return ""


def _app_index_block(agent_name: str) -> str:
    """WS-STU BRAIN-1: the index of the Studio apps that the member can open
    (``_app_index.render``), or "".

    It reads the run binding, never the payload (R5). A delegated run drops
    the key, so it gets no block. After the cache break, as
    :func:`_skill_reconnect_block`. Never raises."""
    if agent_name != _PACK_AGENT:
        return ""
    try:
        from acb_skills.write_artifact import artifact_context

        from orchestrator import _app_index

        return _app_index.block(artifact_context())
    except Exception:
        return ""


def _connected_systems_block() -> str:
    """CSY-1 (``chat_connected_systems.md`` §3.2): the "Connected systems" block of
    the servers that THIS run attached, or "". Only for an org in
    ``CONNECTED_SYSTEMS_ORGS``. The org comes from the run binding, never the
    payload (R5). With no server or the flag off it is "", so the context keeps
    its bytes. Never raises."""
    try:
        from acb_skills.server_brief import attached_block

        from orchestrator._maf_mcp import answer_rules_org_allowed, connected_systems_org_allowed

        org = _current_run_org()
        if not connected_systems_org_allowed(org):
            return ""
        # Task 7226: how to use an answer, for each kind of connected system.
        return attached_block(answer_rules=answer_rules_org_allowed(org))
    except Exception:
        return ""


class _SetupLaps:
    """Chat speed SPD-1: the ms of each setup step of a streamed run, up to
    its first model request.

    Each lap is the time since the lap before, so the laps add up to the
    whole setup, and a step that logs nothing still shows. A name that laps
    twice adds up. :meth:`log` writes ONE ``executor.setup_steps_ms`` line.
    The class logs nothing else. Fence: ``tests/unit/test_setup_laps.py``.
    """

    __slots__ = ("_last", "steps")

    def __init__(self, started: float) -> None:
        self._last = started
        self.steps: dict[str, int] = {}

    def lap(self, step: str) -> None:
        now = time.monotonic()
        self.steps[step] = self.steps.get(step, 0) + round((now - self._last) * 1000)
        self._last = now

    def log(self, agent_name: str, run_id: str) -> None:
        with contextlib.suppress(Exception):  # a timing line never ends a run
            _log.info(
                "executor.setup_steps_ms", agent=agent_name, run_id=run_id,
                total_ms=sum(self.steps.values()), **self.steps,
            )


class _RunPhases:
    """CS-3a (task 3438): the ``run_phase`` events of ONE streamed run.

    ``acb_skills.run_phase`` holds the vocabulary, the event shape and the
    flag. This class holds the glue only. :meth:`line` gives the SSE line of
    a phase once, through :func:`_sse`, and only when the flag named the
    run's org at the start. The caller yields the line at once. It never puts
    the event on ``_nq``, so the event is no output: ``_n_emitted`` stays
    False and nothing seals the tier of the turn. A fault gives no line and
    never ends the run. Fence: ``tests/unit/test_run_phase_event.py``.
    """

    __slots__ = ("_on", "_sent")

    def __init__(self, on: bool) -> None:
        self._on = on
        self._sent: set[str] = set()

    @classmethod
    def for_run(cls) -> _RunPhases:
        """The phases of the run on this frame. The org is the run binding's
        (:func:`_current_run_org`), never request input (R11)."""
        try:
            return cls(_run_phase.run_phase_on(_current_run_org()))
        except Exception:
            return cls(False)

    def line(self, phase: str) -> str | None:
        """The SSE line of *phase*, the first time only. Else None."""
        if not self._on or phase in self._sent:
            return None
        try:
            event = _run_phase.phase_event(phase)
        except Exception:
            return None
        self._sent.add(phase)
        return _sse(event)


# ── The step lines of a long chat turn (task 5843, projects_ai_chat.md §24.13)
#: The key of the run binding that names the run with step lines. Its value
#: is the run id, so a delegated run never reads its parent's rule.
_STEP_NARRATION_KEY = "step_narration"


def _step_narration_slot(
    agent_name: str,
    *,
    organization_id: str | None,
    delegated: bool,
    shows_cards: bool,
    batch_thread: bool,
) -> bool:
    """True when this run gets the step lines. ONE decision per run.

    The gates of :func:`_chat_focus_slot`: only the orchestrator, in the
    member's own web chat (a run that shows cards). Not a delegated run, and
    not a batch run (WhatsApp). The org is the run's tenant and must be the
    bound one, and ``CHAT_STEP_NARRATION_ORGS`` must name it. Each input comes
    from the run boundary, never from the payload (R5). The same answer sends
    the event and binds the rule, so a run that reads the rule always carries
    the event. It never raises.
    """
    if agent_name != _EMAIL_CTX_AGENT or delegated or batch_thread or not shows_cards:
        return False
    try:
        org = str(organization_id or "").strip()
        if not org or org != str(_current_run_org() or "").strip():
            return False
        return _step_narration.step_narration_on(org)
    except Exception:
        return False


def _step_narration_block(agent_name: str) -> str:
    """The rule of the step lines for this turn, or ``""``.

    It reads the run binding that ``run_agent_stream`` set from
    :func:`_step_narration_slot`, and no database. It checks the agent, the
    flag of the run's org, the run id and the batch bit again, so a flag
    turned off drops the rule at once, and a delegated or WhatsApp run never
    reads it. No exception escapes.
    """
    if agent_name != _EMAIL_CTX_AGENT:
        return ""
    try:
        from acb_llm.voice import STEP_NARRATION_RULE
        from acb_skills.write_artifact import artifact_context

        ctx = artifact_context()
        run_id = str(ctx.get("run_id") or "")
        if not run_id or ctx.get(_STEP_NARRATION_KEY) != run_id:
            return ""
        if ctx.get("batch_thread") is True:
            return ""
        org = str(_current_run_org() or "").strip()
        if not org or not _step_narration.step_narration_on(org):
            return ""
        return STEP_NARRATION_RULE
    except Exception:
        return ""


async def _early_crm_facts() -> list[Any]:
    """The CRM facts of this run, read as the member. Never raises."""
    from acb_skills.org_facts_tools import crm_facts_for_run

    return await crm_facts_for_run()


class _EarlyReads:
    """Chat speed SPD-1 part 2: three reads of a streamed run's setup that
    need only the run binding. They start beside the agent load, so they no
    longer run one after another before the first model request.

    Production, 2026-10-30: 53% of chat turns came more than 5 minutes after
    the one before, so the caches of these reads were cold. The knowledge
    index (about 270 ms cold), the mailbox list (part of a 1.1 s cold email
    context) and the CRM facts (283 ms median) each waited in turn.

    * ``knowledge`` fills the cache of :func:`_prime_knowledge_index`.
    * ``mailboxes`` fills the mailbox cache that :func:`_prime_email_context`
      reads, under that function's own rule (:func:`_email_ctx_member`).
    * ``crm_facts`` is the value that :func:`_add_crm_facts_block` would read.
      That function keeps its own rule and only takes this value in place of
      its own read. It starts only for the orchestrator, outside a
      ``no_egress`` run, for an org on ``CRM_QUESTIONS_ORGS``. That gate is
      WIDER than the rule of the block: the early read cannot see whether the
      run will hold a CRM tool (an admin can turn the ``crm`` skill family
      off). In that case the read still goes out, as the member, and the
      block drops its value, so the model sees nothing of it. Reading the
      toggle first would cost a sync DB read on the loop, which costs more
      than the read it saves (review of SPD-1 part 2, P2).
    * ``focus`` is the stored item in focus of the chat (HRD-11a), one Redis
      read. It starts only for a *focus_slot* (:func:`_chat_focus_slot`),
      and :func:`_prime_chat_focus` awaits it. With ``CHAT_FOCUS_ORGS`` off
      there is no slot, so no read starts.

    Each task copies the run's context when it starts, so it reads as the
    run's member and org, never a request field (R5). Nothing here writes
    the run's context. :meth:`settle` awaits the two cache fills before the
    first reader of the caches. :meth:`close` cancels what the run did not
    await. Fence: ``tests/unit/test_early_reads.py``.
    """

    __slots__ = ("crm_facts", "focus", "knowledge", "mailboxes")

    def __init__(
        self, knowledge: asyncio.Future[Any] | None = None,
        mailboxes: asyncio.Future[Any] | None = None,
        crm_facts: asyncio.Future[Any] | None = None,
        focus: asyncio.Future[Any] | None = None,
    ) -> None:
        self.knowledge = knowledge
        self.mailboxes = mailboxes
        self.crm_facts = crm_facts
        self.focus = focus

    @classmethod
    def start(
        cls, agent_name: str, *, no_egress: bool,
        focus_slot: tuple[str, str, str] | None = None,
    ) -> _EarlyReads:
        knowledge = asyncio.ensure_future(_prime_knowledge_index(agent_name))
        mailboxes = crm_facts = None
        if agent_name == _EMAIL_CTX_AGENT:
            member = _email_ctx_member()
            org = _current_run_org()
            if member and org:
                try:
                    from acb_skills import email_chat_context as ecc
                except ImportError:  # as _prime_email_context: no block, never the turn
                    ecc = None
                if ecc is not None:
                    mailboxes = asyncio.ensure_future(ecc.prime_mailboxes(str(org), member))
            if not no_egress and _crm_questions_on(org):
                crm_facts = asyncio.ensure_future(_early_crm_facts())
        return cls(knowledge, mailboxes, crm_facts, _start_focus_read(focus_slot))

    async def settle(self) -> None:
        """Await the two cache fills. Each one never raises, and a fault
        here leaves the cache as the read left it."""
        for task in (self.knowledge, self.mailboxes):
            if task is not None:
                with contextlib.suppress(Exception):
                    await task

    def close(self) -> None:
        """Cancel each read that is still running, and read the outcome of
        each one that ended, so asyncio logs no unread exception."""
        for task in (self.knowledge, self.mailboxes, self.crm_facts, self.focus):
            if task is None:
                continue
            if not task.done():
                task.cancel()
            elif not task.cancelled():
                task.exception()


def _start_focus_read(slot: tuple[str, str, str] | None) -> asyncio.Future[Any] | None:
    """The read of the stored item in focus of *slot* (HRD-11a), with the
    last list of the chat (HRD-11b), or None.

    ``chat_focus.read_record`` never raises, and it reads nothing when its org
    is not the bound tenant of the run."""
    if slot is None:
        return None
    try:
        from acb_skills import chat_focus
    except ImportError:  # no item, never the turn
        return None
    return asyncio.ensure_future(chat_focus.read_record(*slot))


def _crm_questions_on(org: Any) -> bool:
    """``CRM_QUESTIONS_ORGS`` names *org*. Fails closed."""
    try:
        from acb_skills.crm_tools import questions_org_on

        return bool(org) and bool(questions_org_on(org))
    except Exception:
        return False


def _pack_delegation_refusal(agent_name: str, run_id: str = "") -> str | None:
    """The pack refusal of a hand-off to *agent_name* from this frame, or None.

    The rule is ``tool_packs.delegation_refusal``: the chat run holds a pack
    that replaces the agent. It reads the run binding of the CALLING run,
    never a tool argument. Never raises. Its one caller starts the hand-off
    when the answer is None, so it asks with ``starts=True`` (WS-67 OA-8i):
    a pack write of the owner later in this run then refuses. Task 1533:
    *run_id* is the sub-run, so a start that ``call_agent`` recorded for the
    same run is not counted twice."""
    try:
        from acb_skills.tool_packs import delegation_refusal

        refused = delegation_refusal(agent_name, starts=True, run_id=run_id)
    except Exception:
        return None
    if refused:
        _log.info("executor.pack_delegation_refused", agent=agent_name)
    return refused


def _pack_handoff_ended(
    agent_name: str, parent_ctx: Any, *, finished: bool, calls: Any = None,
    run_id: str = "",
) -> None:
    """Tell the calling run's pack record whether a hand-off finished (WS-67
    OA-8i review, P2). *parent_ctx* is the calling run's context, read before
    the sub-run derived its own. The rule is ``tool_packs.handoff_ended``.
    Task 1533: *run_id* closes that sub-run, and *calls* are the calls that
    it reported. Never raises."""
    try:
        from acb_skills.tool_packs import handoff_ended

        handoff_ended(
            agent_name, parent_ctx, finished=finished, run_id=run_id,
            tools=[str(c.get("name") or "") for c in (calls or []) if isinstance(c, dict)],
        )
    except Exception:
        return


def _without_pack_keys(agent_name: str = "") -> dict[str, Any]:
    """The changes that take the pack keys out of a derived run context, so a
    delegated run never inherits the run key or the record of its parent.

    WS-67 OA-9c: a spawn child (*agent_name* is the worker) gets the run key
    that the spawn minted for the pack tools of its job instead
    (:func:`_job_pack_keys`). It never gets the parent's key or the record.

    TOF-3a F12b: it drops the notes of the skill runs of the parent too
    (``_tool_injection.SKILL_RUN_NOTES_KEY``), so a call of a child never
    notes on the run of its parent.

    WS-STU F10b-1: it drops the mark of an app turn of the parent too
    (``_tool_injection._APP_RECORDS_KEY``). So a load and a search of a child
    keep the 13 tools of ``studio-more`` unless the child marks its own turn.
    WS-STU F10b-3: it drops the mark of a viewer turn too
    (``_tool_injection._APP_VIEWER_KEY``). WS-STU I10c-1: it drops the
    skills to reconnect of the parent too
    (``_tool_injection.SKILL_RECONNECT_KEY``). WS-STU BRAIN-1: it drops the
    index of the apps of the parent too (``_app_index.KEY``).

    SHARE-1c-5: ⚠️ it never drops ``shared_app_text.SHARED_APP_TEXT_KEY``. A
    delegated run keeps the object of its parent, so a mark of one shows in the
    other."""
    try:
        from acb_skills.tool_packs import PACK_RUN_KEY, PACKS_KEY

        from orchestrator import _app_index
        from orchestrator._tool_injection import (
            _APP_RECORDS_KEY,
            _APP_VIEWER_KEY,
            SKILL_RECONNECT_KEY,
            SKILL_RUN_NOTES_KEY,
        )
    except ImportError:
        return {}
    return {PACK_RUN_KEY: None, PACKS_KEY: None, SKILL_RUN_NOTES_KEY: None,
            _APP_RECORDS_KEY: None, _APP_VIEWER_KEY: None, SKILL_RECONNECT_KEY: None,
            _app_index.KEY: None,
            **_job_pack_keys(agent_name)}


def _job_pack_keys(agent_name: str, ctx: Any = None) -> dict[str, Any]:
    """The run key of the pack tools of a spawn child, for the child's own
    binding, or ``{}`` (WS-67 OA-9c).

    ``subagent_contract.job_pack_run`` reads the job of *ctx* (this frame
    when None). Only the worker, with a job that holds pack tools, gets a key.
    The streaming sub-run derives it, and the batch run binds it again after
    ``bind_artifact_context`` replaces the context. The key ends with the
    child's run."""
    try:
        from acb_skills.subagent_contract import job_pack_run
        from acb_skills.tool_packs import PACK_RUN_KEY
    except ImportError:
        return {}
    key = job_pack_run(agent_name, ctx)
    return {PACK_RUN_KEY: key} if key else {}


def _worker_refusal(agent_name: str) -> str | None:
    """Why the internal agent *agent_name* cannot run on this frame, or None.

    WS-67 OA-9a: the ``worker`` runs only for the job that ``spawn_subagents``
    binds. ``subagent_contract.worker_refusal`` is the rule. It is asked at
    run time, never at build time (the folder fences build every agent with no
    job). Never raises."""
    try:
        from acb_skills.subagent_contract import worker_refusal

        return worker_refusal(agent_name)
    except ImportError:
        return None


def _pack_only_refusal(agent_name: str) -> str | None:
    """Why *agent_name* never runs as an agent, or None (STU-G1).

    ``tool_packs.pack_only_refusal`` is the rule: a pack-only owner gives its
    tools to a pack and never runs. It reads no run state, so it holds in
    every run. Never raises."""
    try:
        from acb_skills.tool_packs import pack_only_refusal

        return pack_only_refusal(agent_name)
    except ImportError:
        return None


def _without_job_key(agent_name: str) -> dict[str, Any]:
    """The change that takes the job out of a derived run context, unless the
    run IS the worker. So a run that a child starts never inherits the job."""
    try:
        from acb_skills.subagent_contract import INTERNAL_AGENTS, JOB_KEY
    except ImportError:
        return {}
    return {} if agent_name in INTERNAL_AGENTS else {JOB_KEY: None}


def _job_tool_scope(agent_name: str, scope: list[str] | None) -> list[str] | None:
    """The injection scope of a run: the tools of the job for the worker,
    *scope* for any other agent (``subagent_contract.child_tool_scope``)."""
    try:
        from acb_skills.subagent_contract import child_tool_scope
    except ImportError:
        return scope
    return child_tool_scope(agent_name, scope)


def _registry_entries() -> list[dict[str, Any]]:
    """The agents that a lookup by name searches, the internal ones FIRST.

    So a dynamic agent that is named like an internal agent cannot take its
    place (WS-67 OA-9a, ``routes.agent._INTERNAL_AGENTS``)."""
    from gateway.routes.agent import _AGENT_REGISTRY, _INTERNAL_AGENTS, _load_dynamic_agents

    return [*_INTERNAL_AGENTS, *_load_dynamic_agents(), *_AGENT_REGISTRY]


def _resolve_sub_agent_org() -> str | None:
    """The tenant a delegated sub-run must act in: its PARENT run's org.

    WS-29 acb_graph slice 6a. A sub-agent acts in the SAME tenant as the run that
    delegated to it — and that run is precisely the one executing on THIS frame
    when the delegation call is made, so this is exactly :func:`_current_run_org`
    (slice 7 unified the two resolvers into one, rather than keeping a second
    copy of the ``_RUN_ORG`` → bound-tenant walk). Resolved SERVER-SIDE from the
    run boundary — NEVER from the delegated message / event payload (R11, which is
    why this, like ``_current_run_org``, takes no argument).

    Returns ``None`` when no parent tenant is resolvable (a truly untenanted
    background run); the sub-run then behaves like any org-less batch run.
    With the flag ON, its writes skip, and ``acb_audit.record`` refuses each
    unmarked tenant-less audit row (task 2221 slice 3). Only the refusal log
    line keeps the action and the actor.
    """
    return _current_run_org()


def _register_run_queue(
    key: str | None, queue: "asyncio.Queue[dict[str, Any] | None]",
) -> None:
    """Register the active run's event queue under *key* (session/thread id).

    A no-op when *key* is falsy. Idempotent — last writer for a key wins, which
    is correct because a given thread has exactly one live run at a time.
    """
    if key:
        _RUN_QUEUES[key] = queue


def _unregister_run_queue(key: str | None) -> None:
    """Drop the run-queue registration for *key* (best-effort)."""
    if key:
        _RUN_QUEUES.pop(key, None)


def resolve_run_queue(
    key: str | None = None,
) -> "asyncio.Queue[dict[str, Any] | None] | None":
    """Return the active run's event queue for pushing CUSTOM SSE events.

    Resolution order: the ContextVar (native-MAF, same-context tool calls) →
    the plain registry keyed by *key*. Tools pass the session id of their own
    run (``artifact_context()["session_id"]``) as *key*.

    H-201 (§21.16): no key and no ContextVar gives ``None``. The old last
    resort, "exactly one run is live, so it must be this one", sent the event
    of a frame with no run to whatever run was live. That is another run's
    stream, so the caller now emits nothing.
    """
    q = _active_run_queue.get(None)
    if q is not None:
        return q
    if key and key in _RUN_QUEUES:
        return _RUN_QUEUES[key]
    return None


def resolve_relay_thread_id() -> str | None:
    """Return the active run's stream-relay thread_id, surviving a thread hop.

    The blocking HITL tools (``ask_questions``, ``request_confirmation``) need the
    thread_id to push their card to the Redis relay and park on a Future. The
    natural source, ``_stream_relay_thread_id``, is a ContextVar — visible on the
    native-MAF path but RESET when the GitHub-Copilot SDK dispatches a tool from
    its JSON-RPC read thread (``run_coroutine_threadsafe`` schedules with a fresh
    context). So a Copilot agent's ask_questions saw ``None`` and fell through to
    the non-blocking path — the card looped and never accepted input.

    Resolution order (works for BOTH runtimes):
      1. ``_stream_relay_thread_id`` ContextVar — native-MAF, same-context tools.
      2. ``artifact_context()["session_id"]`` — the run's own artifact
         context. A Copilot tool reaches it because
         :func:`orchestrator.copilot_agent.carry_run_context` runs the SDK
         callbacks in the context of the run (H-201, §21.16).

    H-201: it was a process-global dict, so a Copilot tool of run A read the
    session of whatever run set the dict last. A third step also answered
    "the single live run" for a frame with no run. Both are gone. No context
    gives ``None``, and the caller parks nothing and pushes nothing.
    """
    tid = _stream_relay_thread_id.get(None)
    if tid:
        return tid
    try:
        from acb_skills.write_artifact import artifact_context
        sid = artifact_context().get("session_id")
        if sid:
            return str(sid)
    except Exception:
        pass
    return None

# ContextVar that bridges the executor's ask_questions detection with the
# ask_questions tool function.  When the executor sees the Copilot SDK about
# to call ask_questions, it generates a request_id, creates a
# _pending_user_input Future, and sets this ContextVar so the tool function
# can find the Future and block on it (instead of returning immediately via
# the non-blocking Path B which causes the chat to die without output).
_active_elicitation_request_id: contextvars.ContextVar[str | None] = (
    contextvars.ContextVar("_active_elicitation_request_id", default=None)
)

# ContextVar that holds the current thread_id for stream relay tee-ing.
# When set, every _sse() call automatically pushes the event to Redis Stream
# so the reconnect endpoint can replay missed events after a disconnect.
_stream_relay_thread_id: contextvars.ContextVar[str | None] = (
    contextvars.ContextVar("_stream_relay_thread_id", default=None)
)

# ContextVar that holds the resolved model/tier of the CURRENT agent run, so
# sub-agents spawned via call_agent / call_agents_parallel / delegate_to_agent
# inherit the parent's tier instead of silently falling back to their own
# config default. Set inside run_agent_stream once the model is resolved.
_active_run_model: contextvars.ContextVar[str | None] = (
    contextvars.ContextVar("_active_run_model", default=None)
)

# WS-63 PZ-2 (personalization.md §5.1, point 4): True only when the RUN
# BOUNDARY says this run is the member's own, not a shared room. The web chat
# route passes ``solo_room=room_is_solo(room)`` (``gateway/rooms.py``) and the
# WhatsApp run passes ``solo_room=not shared``. Every other caller passes nothing, so the default
# is False and the run gets no profile block (fail closed). A run that passes
# ``None`` keeps its parent's value, so a delegated run cannot widen it. It is
# never read from the payload, which is client input (R5).
_RUN_SOLO_ROOM: contextvars.ContextVar[bool] = (
    contextvars.ContextVar("_run_solo_room", default=False)
)


def _bind_solo_room(solo_room: bool | None) -> contextvars.Token[bool] | None:
    """Set :data:`_RUN_SOLO_ROOM` for this run, or keep the parent's value
    when *solo_room* is ``None``. Hand the token to :func:`_release_solo_room`."""
    if solo_room is None:
        return None
    return _RUN_SOLO_ROOM.set(solo_room is True)


def _release_solo_room(token: contextvars.Token[bool] | None) -> None:
    """Close a :func:`_bind_solo_room` scope. Never raises.

    ``Token.reset`` demands the context it was made in, and a stream's
    teardown does not always run there (see ``_unbind_memory_user_id``). A
    failed reset sets False, so it fails closed and never open.
    """
    if token is None:
        return
    try:
        _RUN_SOLO_ROOM.reset(token)
    except (ValueError, RuntimeError):
        _RUN_SOLO_ROOM.set(False)


def run_is_solo() -> bool:
    """True when the run on this frame is the member's own solo run.

    The one reader of :data:`_RUN_SOLO_ROOM` outside this module (WS-FIND
    HRD-21). ``search_company`` asks it before it names the current chat, so
    a member's past chats never print into a chat that another person can
    read: a room, or a room of one with visibility ``org`` or ``people``. The
    run boundary binds the value from the server's room
    (``rooms.room_is_solo``), never from the body, and a delegated run cannot
    widen it. A frame with no run reads False."""
    return _RUN_SOLO_ROOM.get() is True


# Task 6172: True only when the RUN BOUNDARY says that every member of the
# organization may read this chat (``rooms.room_is_org_readable``). A tool that
# writes into a store of the whole organization asks it. The same rules as
# :data:`_RUN_SOLO_ROOM`: default False, and never from the payload (R5).
_RUN_ORG_ROOM: contextvars.ContextVar[bool] = (
    contextvars.ContextVar("_run_org_room", default=False)
)


def _bind_org_room(
    solo_room: bool | None, org_room: bool = False,
) -> contextvars.Token[bool] | None:
    """Set :data:`_RUN_ORG_ROOM` for this run. A run that passes no
    *solo_room* keeps the value of its parent, as in :func:`_bind_solo_room`.
    Each other run states its own, so a task run or a workflow that starts in
    an open chat does not take the audience of that chat."""
    if solo_room is None:
        return None
    return _RUN_ORG_ROOM.set(org_room is True)


def _release_org_room(token: contextvars.Token[bool] | None) -> None:
    """Close a :func:`_bind_org_room` scope. Never raises, and a failed reset
    sets False, as in :func:`_release_solo_room`."""
    if token is None:
        return
    try:
        _RUN_ORG_ROOM.reset(token)
    except (ValueError, RuntimeError):
        _RUN_ORG_ROOM.set(False)


def run_is_org_readable() -> bool:
    """True when every member of the organization may read the chat of the run
    on this frame. A frame with no run, or a run with no chat, reads False.
    Fence: ``tests/unit/test_chat_episode_audience_r8.py``."""
    return _RUN_ORG_ROOM.get() is True


def _bind_profile_writes(open_: bool) -> Any:
    """WS-63 PZ-6a: open or close the profile writes of this run
    (``acb_common.assistant_profile.WRITES_OPEN``). Only a run whose
    boundary bound ``solo_room=True`` passes True, and only with a verified
    member and no ``no_egress``. Every other run, a delegated one too, binds
    False, so it never inherits its parent's True. Hand the token to
    :func:`_release_profile_writes`. Fence:
    ``tests/unit/test_profile_write_tools.py``."""
    from acb_common.assistant_profile import bind_writes

    return bind_writes(open_ is True)


def _release_profile_writes(token: Any) -> None:
    """Close a :func:`_bind_profile_writes` scope. Never raises."""
    try:
        from acb_common.assistant_profile import release_writes

        release_writes(token)
    except Exception:
        pass


def _close_profile_writes() -> None:
    """WS-63 PZ-6a fix round 1: close the profile writes of the run on this
    frame for the rest of that run. The end of a delegated or specialist run
    calls it in the parent's frame, because the parent's model reads the
    answer next. Never raises."""
    try:
        from acb_common.assistant_profile import close_writes

        close_writes()
    except Exception:
        pass


#: The card events (``orchestrator.pending_ask.KIND_BY_EVENT``), as they
#: appear in an SSE line. A plain substring test, so a token delta costs no
#: JSON parse.
_CARD_MARKERS = (
    '"user_input_requested"', '"elicitation_requested"',
    '"confirmation_requested"', '"generative_ui"',
)


def _may_hold_card(sse_line: str) -> bool:
    return '"CUSTOM"' in sse_line and any(m in sse_line for m in _CARD_MARKERS)


def _card_payload(sse_line: str) -> Any:
    for part in sse_line.split("\n"):
        part = part.strip()
        if part.startswith("data:"):
            try:
                return json.loads(part[5:].strip())
            except ValueError:
                return None
    return None


async def _push_sse_to_stream(
    thread_id: str, sse_line: str, *, organization_id: str | None = None,
) -> None:
    """Push an SSE line to the Redis stream for reconnection support.

    *organization_id* is the run's org when the caller captured it on the
    run's frame. Else :func:`run_org_for_thread` resolves it, so a callback
    with an empty context still writes the stream of its run (MT-1e slice
    2b-2b). Fence: ``tests/unit/test_hitl_both_runtimes.py``
    (``test_the_native_ask_user_card_reaches_the_stream_from_an_empty_context``).

    Best-effort: failures are silently swallowed so the SSE stream is never
    interrupted by Redis issues.

    WS-51 S2: every card reaches the member through here, so this is where
    its durable row starts (:func:`orchestrator.pending_ask.note_event`). The
    call is sync and runs before the push. Only a line that can hold a card
    is parsed.
    """
    if _may_hold_card(sse_line):
        try:
            from orchestrator.pending_ask import note_event

            note_event(thread_id, _card_payload(sse_line))
        except Exception:
            pass
    try:
        from orchestrator.stream_relay import push_sse_event
        # Task 4348 slice 2b-2b: the org of the run, from the run boundary
        # (R11). None writes nothing and logs ``stream_relay.no_org``.
        org = organization_id or run_org_for_thread(thread_id)
        await push_sse_event(thread_id, sse_line, organization_id=org)
    except Exception:
        pass


# Per-thread chains of in-flight Redis pushes.  Each new push awaits the
# previous one so events land in Redis in EXACT emission order (bare
# fire-and-forget create_task calls can interleave under load).
_push_chains: dict[str, "asyncio.Task[None]"] = {}


def _tee_sse_line(line: str) -> None:
    """Schedule an ordered, best-effort push of an SSE line to the Redis
    stream for the current relay thread (no-op when relay is unset)."""
    tid = _stream_relay_thread_id.get(None)
    if tid is None:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return  # No running event loop — skip relay
    prev = _push_chains.get(tid)

    async def _chained() -> None:
        if prev is not None:
            try:
                await prev
            except Exception:
                pass
        await _push_sse_to_stream(tid, line)

    task = loop.create_task(_chained())
    _push_chains[tid] = task
    task.add_done_callback(
        lambda t, _tid=tid: (
            _push_chains.pop(_tid, None)
            if _push_chains.get(_tid) is t
            else None
        )
    )


# ── Native HITL (Copilot SDK ask_user) ─────────────────────────────────────
# The Copilot SDK's built-in ``ask_user`` tool is enabled by registering an
# ``on_user_input_request`` handler.  The handler is awaited by the SDK and
# BLOCKS the agent turn until it returns the user's answer — this is the
# correct way to pause/resume a run (unlike the fire-and-forget custom
# ``ask_questions`` tool, which forced the user's reply to queue as a new
# message).  The handler emits a ``user_input_requested`` SSE frame to the
# live stream and parks on an asyncio.Future until the frontend POSTs the
# answer to ``/agent/respond-input`` (which calls :func:`resolve_user_input`).
class _PendingUserInput(dict[str, Any]):
    """The parked HITL futures, keyed by request id, with each OWNER thread.

    H-201 fix round 1 (P2). A request id travels in the run's own stream, so
    a viewer of that room sees it. Before, the answer path resolved by the
    request id alone, and such a viewer could answer the question from any
    room. Now each park records the thread whose stream carries the card,
    and :func:`resolve_user_input` answers only for that thread.

    The owner is recorded here, at the one write point, so the seven parking
    sites need no change. A plain ``d[rid] = fut`` records the thread from
    :func:`resolve_relay_thread_id`, which is the resolver those sites use to
    push their card. :meth:`park` takes the thread explicitly.
    """

    def __init__(self) -> None:
        super().__init__()
        self._owner: dict[str, str | None] = {}

    def __setitem__(self, request_id: str, fut: Any) -> None:
        self._owner[request_id] = resolve_relay_thread_id()
        super().__setitem__(request_id, fut)

    def park(self, request_id: str, fut: Any, thread_id: str | None) -> None:
        super().__setitem__(request_id, fut)
        self._owner[request_id] = thread_id or resolve_relay_thread_id()

    def owner_of(self, request_id: str) -> str | None:
        return self._owner.get(request_id)

    def pop(self, request_id: Any, *default: Any) -> Any:
        self._owner.pop(request_id, None)
        return super().pop(request_id, *default)

    def __delitem__(self, request_id: Any) -> None:
        self._owner.pop(request_id, None)
        super().__delitem__(request_id)

    def clear(self) -> None:
        self._owner.clear()
        super().clear()


_pending_user_input: _PendingUserInput = _PendingUserInput()


def threads_waiting_on_a_person() -> set[str]:
    """The threads whose run is parked on a question or an approval card.

    Such a run can wait an hour (``_USER_INPUT_TIMEOUT``), so the gateway's
    stop step must not wait for it (``GET /internal/drain``). A restart ends
    it either way.
    """
    out: set[str] = set()
    for request_id, fut in list(_pending_user_input.items()):
        owner = _pending_user_input.owner_of(request_id)
        if owner and not fut.done():
            out.add(owner)
    return out

# How long the agent waits for a human answer before giving up (seconds).
_USER_INPUT_TIMEOUT = int(os.environ.get("ASK_USER_TIMEOUT", "3600"))


def resolve_user_input(
    request_id: str, answer: str, was_freeform: bool = True,
    *, thread_id: str | None, responder: str | None = None, declined: bool = False,
    taken: concurrent.futures.Future[bool] | None = None,
) -> bool:
    """Resolve a pending ``ask_user`` request with the user's answer.

    Called by the gateway ``/agent/respond-input`` route.  Returns True when
    a matching pending request was found and resolved, False otherwise.

    H-201 fix round 1 (P2): *thread_id* is required, and it must be the
    thread that owns the request (:class:`_PendingUserInput`). A missing
    thread, an unknown owner or another thread resolves nothing. The route
    checks ``can_send`` in that thread's room first.

    *declined* is the member's "Not now" (owner request, 2026-10-18). The
    Future resolves with ``{"answer": "", "declined": True}`` and the run
    goes on: each parking site reads it with ``ask_tools.is_declined``. The
    key goes only on a decline, so every answer is exactly as before.

    AUTO-7a: a run with no person present answers no card and no question,
    of its own run or of a live chat, so it resolves nothing.

    *taken* (task 4036): a Future that the caller may pass. A run on another
    event loop takes the answer later, in a callback on its own loop. Then
    this sets *taken* running, returns True, and the callback sets it to
    whether the answer reached the Future. A Future that ``pending_ask.park``
    popped first takes nothing, so the caller must not mark the answer as
    taken. On the same loop this leaves *taken* pending, because the bool
    is final.
    """
    if no_person_present():
        _log.warning("executor.user_input_no_person", request_id=request_id[:12])
        return False
    fut = _pending_user_input.get(request_id)
    if fut is None or fut.done():
        return False
    owner = _pending_user_input.owner_of(request_id)
    if not thread_id or not owner or thread_id != owner:
        _log.warning(
            "executor.user_input_thread_mismatch",
            request_id=request_id[:12], has_thread=bool(thread_id),
            has_owner=bool(owner),
        )
        return False
    payload: dict[str, Any] = {"answer": answer, "wasFreeform": was_freeform}
    if declined:
        payload = {"answer": "", "wasFreeform": False, "declined": True}
    # WS-53 CRM-Q33 fix round 2: who answered, from the gateway's session. A
    # CRM card counts a pick only of the run's own member.
    if responder:
        payload["responder"] = str(responder).strip().lower()
    try:
        loop = fut.get_loop()
    except Exception:
        if not fut.done():
            fut.set_result(payload)
        return True
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        # Same loop: set it NOW, so ``fut.done()`` is true before this returns.
        # WS-51 S2 (review of #813): ``pending_ask.park`` reads ``done()`` to
        # tell an answer that arrived from no answer. A result still queued by
        # ``call_soon`` read as "no answer", and the run was parked over it.
        fut.set_result(payload)
        return True
    def _apply_on_run_loop() -> None:
        # The same rule as the check above, read again on the run's loop: a
        # Future that left ``_pending_user_input`` has no waiter. The park pops
        # it with no await after its last check, so an answer either reaches
        # the run, or it reaches nothing and the caller takes the late path.
        took = not fut.done() and _pending_user_input.get(request_id) is fut
        if took:
            fut.set_result(payload)
        if taken is not None:
            with contextlib.suppress(Exception):
                taken.set_result(took)

    if taken is not None:
        taken.set_running_or_notify_cancel()
    loop.call_soon_threadsafe(_apply_on_run_loop)
    return True


def _respond_input_applier(thread_id: str) -> Callable[[dict[str, Any]], bool]:
    """The ``respond_input`` applier for the control channel of *thread_id*.

    H-201 fix round 2. The bus delivers a command on ONE run's channel, so
    that run's thread is the only thread it may answer for. The applier
    passes the channel's thread, and never the request's recorded owner.
    Passing the owner would let a command on thread X's channel answer a
    question that thread Y asked.
    """

    def _apply(command: dict[str, Any]) -> bool:
        return resolve_user_input(
            str(command.get("request_id", "")),
            str(command.get("answer", "")),
            bool(command.get("was_freeform", True)),
            thread_id=thread_id,
            responder=str(command.get("responder") or "") or None,
            # Only a JSON true declines, never a truthy string.
            declined=command.get("declined") is True,
        )

    return _apply


async def wait_user_future(
    fut: "asyncio.Future[dict[str, Any]]",
    timeout: float,
    thread_id: str | None = None,
    slice_seconds: float = 60.0,
    park_after: float | None = None,
    organization_id: str | None = None,
) -> dict[str, Any]:
    """Await a parked HITL future, heartbeating the relay while waiting.

    *organization_id* is the run's org when the caller captured it on the
    run's frame. Else :func:`run_org_for_thread` resolves it for the
    heartbeat (MT-1e slice 2b-2b), so the heartbeat of a wait in an empty
    context still keeps the run's flag alive.

    A parked question pushes no events, so the ``cc:active`` flag's TTL
    (refreshed only by ``push_event``) lapsed during long waits — live
    subscribers terminated and reconnect reported the still-parked run as
    finished, clearing the question card (audit R3). Waiting in 60s slices
    and touching the flag between them keeps the run visibly alive for the
    whole HITL budget. Raises ``asyncio.TimeoutError`` when *timeout*
    elapses, like the ``asyncio.wait_for`` it replaces; the future itself is
    left to the caller to clean up.

    WS-51 S2 (``CHAT_DURABLE_ASKS``, default OFF). This is the one wait of
    every parking site, so it settles the card's durable row when the wait
    ends (:func:`orchestrator.pending_ask.settle`). After
    ``CHAT_ASK_PARK_SECONDS`` with no answer it PARKS the run: the row stays
    open as ``parked``, the run ends, and this raises ``CancelledError``.
    Fence: ``tests/unit/test_pending_ask_flow.py``.

    WS-53 §18.16 part 2: *park_after* parks sooner. The follow-up card of a
    CRM answer (``crm_tools.follow_up_park_after``) comes AFTER the answer,
    so the run has nothing left to wait for. Run b38bcd38 (2026-10-19) held
    the run 419 s on that card. A refused early park tries again at the
    normal window, so a card is never lost. With ``CHAT_DURABLE_ASKS`` off
    there is no late path, and the wait is as before.

    RESUME-5 (``chat_run_continuity.md`` §4.12.5): where both resume flags
    name the run's org, the gateway's stop wakes this wait once
    (``pending_ask.stop_wait``), and the run parks here, in its own task
    (``pending_ask.park_for_stop``). A refused park keeps waiting. Fences:
    ``tests/unit/test_pending_ask_flow.py``, ``tests/unit/test_gateway_drain.py``.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    tid = thread_id or resolve_relay_thread_id() or ""
    from orchestrator import pending_ask  # noqa: PLC0415

    durable = pending_ask.durable_asks_enabled()
    rid = _request_id_of(fut) if durable else None
    normal = pending_ask.park_after_seconds()
    early = park_after is not None and park_after < normal
    window = park_after if early else normal
    park_at = loop.time() + window if rid else None
    # RESUME-5 (chat_run_continuity.md §4.12.5): the gateway's stop can wake
    # this wait, and the run then parks HERE, in its own task, so the park
    # reads the run's ContextVars. None unless both resume flags name the
    # run's org, and with no request id: then each slice is as before.
    stop = pending_ask.stop_wait(rid or "", tid)
    answer: str | None = None
    try:
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise asyncio.TimeoutError
            wait = min(slice_seconds, remaining)
            if park_at is not None:
                wait = max(0.0, min(wait, park_at - loop.time()))
            try:
                if await _wait_slice(fut, stop, wait):
                    # The stop woke the wait. One attempt: a refusal keeps
                    # waiting, as before.
                    woken, stop = stop, None
                    if await _park_at_stop(rid or "", tid, fut, woken):
                        raise asyncio.CancelledError
                    continue
                result = fut.result()
                answer = _settled_answer(result)
                return result
            except asyncio.TimeoutError:
                if fut.done():
                    result = fut.result()
                    answer = _settled_answer(result)
                    return result
                if (
                    park_at is not None and rid and tid
                    and loop.time() >= park_at
                ):
                    park_at = None  # one attempt; a refusal keeps waiting
                    if await pending_ask.park(rid, tid, fut):
                        raise asyncio.CancelledError
                    if early:
                        # §18.16 part 2: the early park found no row yet.
                        # Try once more at the normal window.
                        early = False
                        park_at = loop.time() + max(0.0, normal - window)
                if tid:
                    try:
                        from orchestrator.stream_relay import touch_active
                        await touch_active(
                            tid,
                            organization_id=organization_id or run_org_for_thread(tid),
                        )
                    except Exception:
                        pass
    finally:
        if rid:
            # RESUME-5: sync, before the first await, so a cancel cannot skip
            # it. The stop reads True only when this run parked.
            pending_ask.end_stop_wait(rid)
            with contextlib.suppress(BaseException):
                await asyncio.shield(pending_ask.settle(rid, answer=answer))


async def _wait_slice(
    fut: "asyncio.Future[dict[str, Any]]", stop: "asyncio.Future[None] | None",
    wait: float,
) -> bool:
    """One slice of :func:`wait_user_future`. False when *fut* is done, and
    True when the stop woke the wait first (RESUME-5). Raises
    ``asyncio.TimeoutError`` when the slice ends.

    With no *stop*, the slice is the slice of before. Neither awaitable is
    cancelled when the slice ends: the next slice waits on the same ones."""
    if stop is None:
        # Shield: a slice timeout must not cancel the shared future.
        await asyncio.wait_for(asyncio.shield(fut), timeout=wait)
        return False
    await asyncio.wait((fut, stop), timeout=wait, return_when=asyncio.FIRST_COMPLETED)
    if fut.done():
        return False
    if stop.done():
        return True
    raise asyncio.TimeoutError


async def _park_at_stop(
    rid: str, tid: str, fut: Any, woken: "asyncio.Future[None] | None",
) -> bool:
    """RESUME-5: park the run of this wait at the stop, in this task. True
    when parked. False ends the stop's entry, so the route reads the outcome,
    and the wait goes on. A cancelled *woken* is no stop."""
    from orchestrator import pending_ask

    if (woken is not None and not woken.cancelled() and rid and tid
            and await pending_ask.park_for_stop(rid, tid, fut)):
        return True
    pending_ask.end_stop_wait(rid)
    return False


def _settled_answer(result: Any) -> str | None:
    """The answer a durable row keeps, or None to close it unanswered.

    A "Not now" (owner request, 2026-10-18) closes the row: the member gave
    no answer, and a closed row never draws its card again. The table has no
    state for a decline, and a new state would need a migration.
    """
    if isinstance(result, dict) and result.get("declined") is True:
        return None
    return str((result or {}).get("answer", "") or "")


def _request_id_of(fut: Any) -> str | None:
    """The request id a parked Future is registered under, if any."""
    for request_id, parked in list(_pending_user_input.items()):
        if parked is fut:
            return request_id
    return None


def _ask_tools_or_none() -> Any:
    """``acb_skills.ask_tools``, or None when the platform package is absent."""
    try:
        from acb_skills import ask_tools  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None
    return ask_tools


def _make_user_input_handler(thread_id: str) -> Any:
    """Build an ``on_user_input_request`` handler bound to *thread_id*.

    The returned coroutine emits a ``user_input_requested`` event straight to
    the Redis relay (the streaming generator is parked awaiting ``agent.run``
    and cannot yield this frame itself) and blocks until the answer arrives.

    WS-47 WAC-3: a run inside ``acb_skills.ask_tools.refuse_cards`` has no
    card channel, so the handler answers empty at once and parks nothing. It
    reads the switch when it is built, on the run's frame, because the SDK
    can call it in a context that does not carry the run's ContextVars.

    MT-1e slice 2b-2b (task 4923): the SDK calls the handler from its JSON-RPC
    reader thread (``run_coroutine_threadsafe``), with an EMPTY context. The
    relay writes nothing with no org, so the card never reached the member
    and the run waited the whole ``ASK_USER_TIMEOUT``. So the handler
    captures the run's org and the run's context here, on the run's frame,
    and runs each request in a copy of that context, as
    ``copilot_agent.carry_run_context`` does for the tools and the permission
    handler. The org also goes to the push and to the wait by value. Fence:
    ``tests/unit/test_hitl_both_runtimes.py``
    (``test_the_native_ask_user_card_reaches_the_stream_from_an_empty_context``).
    """
    try:
        from acb_skills.ask_tools import cards_refused
        _refused_at_build = cards_refused()
    except Exception:
        cards_refused = None  # type: ignore[assignment]
        _refused_at_build = False
    # Server-side only (R5): the run boundary, never the request.
    _org_at_build = run_org_for_thread(thread_id)
    _ctx_at_build = contextvars.copy_context()

    async def _handler(request: Any, _ctx: Any) -> dict[str, Any]:
        global _sse_seq
        import time as _time
        import uuid as _uuid

        if _refused_at_build or (cards_refused is not None and cards_refused()):
            return {"answer": "", "wasFreeform": True}

        if isinstance(request, dict):
            question = request.get("question", "") or ""
            choices = request.get("choices") or []
        else:
            question = getattr(request, "question", "") or ""
            choices = getattr(request, "choices", None) or []
        # ASK-1: every question card takes typed text. The model cannot turn
        # the text box off (an ask_user card is never a CRM card).
        allow_freeform = True

        request_id = _uuid.uuid4().hex
        payload: dict[str, Any] = {
            "type": "CUSTOM",
            "name": "user_input_requested",
            "value": {
                "request_id": request_id,
                "question": str(question),
                "choices": [str(c) for c in choices],
                "allowFreeform": bool(allow_freeform),
            },
        }
        _sse_seq += 1
        payload["_stream_id"] = f"local-{int(_time.time() * 1000)}-{_sse_seq}"
        line = f"data: {json.dumps(payload)}\n\n"

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        _pending_user_input.park(request_id, fut, thread_id)

        # ASK-1 (task 5887): read the steers BEFORE the card reaches the
        # member. A new steer then closes the card (``ask_tools.watch_question``).
        _ask = _ask_tools_or_none()
        _baseline = _ask.question_baseline(thread_id) if _ask is not None else None
        # Push to the relay so the live HTTP subscriber receives the prompt.
        await _push_sse_to_stream(thread_id, line, organization_id=_org_at_build)

        _watch = _ask.watch_question(fut, _baseline, request_id) if _ask is not None else None
        _outcome = "CANCELLED"
        try:
            result = await wait_user_future(
                fut, _USER_INPUT_TIMEOUT, thread_id=thread_id,
                organization_id=_org_at_build,
            )
            _outcome = _ask.question_outcome(result) if _ask is not None else "ANSWERED"
        except asyncio.TimeoutError:
            _outcome = "TIMEOUT"
            result = {"answer": "", "wasFreeform": True}
        except asyncio.CancelledError:
            result = {"answer": "", "wasFreeform": True}
        finally:
            _pending_user_input.pop(request_id, None)
            if _ask is not None:
                _ask.stop_question_watch(_watch)
                # The card closes in each tab. A parked card stays open.
                with contextlib.suppress(Exception):
                    if not _ask.question_was_parked(request_id):
                        await _push_sse_to_stream(
                            thread_id,
                            f"data: {json.dumps(_ask.question_resolved_event(request_id, _outcome))}\n\n",
                            organization_id=_org_at_build,
                        )

        # ASK-1: the member wrote in the chat. The Copilot SDK run reads no
        # steer inside the run (no SteerTurns), so the model ends its turn,
        # and the steer follow-up brings the words as the next turn.
        if _ask is not None and _ask.question_closed_by_message(result):
            return {"answer": _ask.closed_question_text(result) + " " + _ask.END_TURN_TEXT,
                    "wasFreeform": True}

        # The member's "Not now" (owner request, 2026-10-18): the SDK hands
        # the answer to the model as the member's words, so the answer IS
        # the decline text. The run goes on.
        if isinstance(result, dict) and result.get("declined") is True:
            try:
                from acb_skills.ask_tools import declined_text
            except Exception:  # noqa: BLE001 — the platform package is absent
                return {"answer": "The member chose not to answer this question now.",
                        "wasFreeform": True}
            return {"answer": declined_text(), "wasFreeform": True}

        return {
            "answer": str(result.get("answer", "")),
            "wasFreeform": bool(result.get("wasFreeform", True)),
        }

    async def _handler_in_run_context(request: Any, _ctx: Any) -> dict[str, Any]:
        # The request runs as its own task in a COPY of the run's context. A
        # cancel of this await cancels that task too.
        return await asyncio.get_running_loop().create_task(
            _handler(request, _ctx), context=_ctx_at_build.copy(),
        )

    return _handler_in_run_context


# ── Todo-list tracking (VS Code Copilot parity) ────────────────────────────
# Extracted to orchestrator/_todo_tracker.py (maintainability refactor).
# Re-exported here so existing references (``_TodoTracker`` / ``_unwrap_json_param``
# inside run_agent_stream) and any external importers keep resolving unchanged.
from orchestrator._todo_tracker import (
    _TodoTracker,
    _unwrap_json_param,
)


class AgentRunError(Exception):
    """Raised after an agent run fails (mutation already attempted if applicable)."""

    def __init__(
        self,
        message: str,
        *,
        agent_name: str,
        run_id: str,
        original: Exception,
        mutation_pr: str | None = None,
    ) -> None:
        super().__init__(message)
        self.agent_name = agent_name
        self.run_id = run_id
        self.original = original
        self.mutation_pr = mutation_pr


# The longest sub-agent answer that goes back to the orchestrator whole when
# the spill does not keep it. The orchestrator relays a drafted email or
# document as it is, so 8000 cut real drafts. CAPS-2: an answer above the spill
# size (TOOL_RESULT_SPILL_CHARS) is kept as a stored result under the PARENT's
# key, and only its preview goes back (`_sub_agent_answer`). The cut binds when
# the spill is not `on`, the parent cannot read a handle, or the store refuses
# the text. It is 60000, the spill size (CTX-2, task 5890, owner 2026-12-10), so
# no answer is cut without a handle between 56001 and 60000. It was 24000. The
# delegation tools never spill, so `agent_tools._cap_join` caps the join of
# several answers in one call at 120000 characters (a cut part keeps its start
# and end). Override with SUB_AGENT_MAX_RESULT_CHARS.
# Fence: tests/unit/test_sub_agent_result_cap.py.
_SUB_AGENT_RESULT_CHARS_DEFAULT = 60000


def _sub_agent_answer(raw: str, agent_name: str, parent_owner: Any, cap: int) -> str:
    """The text of a sub-agent answer that goes back to the parent (CAPS-2).

    An answer above the spill size goes to the one spill store under
    *parent_owner*, the key that ``tool_result_spill.owner_key`` read on the
    PARENT's frame before the sub-run. The parent gets the preview and the
    footer, and reads the rest with ``read_tool_result``. *parent_owner* is
    ``None`` when the parent has no key or does not hold ``read_tool_result``,
    because a handle that the parent cannot read is a dead end. When the spill
    keeps nothing, an answer above *cap* is cut, head and tail kept.
    """
    from acb_common.settings import tool_result_preview_chars, tool_result_spill_chars
    from acb_skills.tool_result_spill import spill_result

    if parent_owner is not None and len(raw) > tool_result_spill_chars():
        spilled = spill_result(raw, f"agent:{agent_name}", tool_result_preview_chars(),
                               owner=parent_owner)
        if spilled is not None:
            return spilled[0]
    if len(raw) > cap:
        _log.debug(
            "executor.sub_agent_result_truncated",
            agent=agent_name,
            original=len(raw),
            capped=cap,
        )
        return _cap_sub_agent_result(raw, cap)
    return raw


def _cap_sub_agent_result(text: str, cap: int) -> str:
    """Cut a sub-agent answer to about *cap* characters, head AND tail kept.

    The end of a draft holds the sign-off and the questions for the reader,
    so a head-only cut lost them. The cut keeps two thirds from the start
    and one third from the end, each at a line break when one is near. A
    marker between them names the number of characters left out.
    """
    if cap <= 0 or len(text) <= cap:
        return text
    head_len = (cap * 2) // 3
    tail_len = cap - head_len
    head = text[:head_len]
    nl = head.rfind("\n")
    if nl > head_len // 2:
        head = head[:nl]
    tail = text[len(text) - tail_len:]
    nl = tail.find("\n")
    if 0 <= nl < tail_len // 2:
        tail = tail[nl + 1:]
    left_out = len(text) - len(head) - len(tail)
    return (
        f"{head}\n\n[Sub-agent result cut: {left_out} of {len(text)} characters"
        f" left out here. The start and the end are kept.]\n\n{tail}"
    )


async def _email_working_set_for(
    agent_name: str, parent_ctx: Any,
) -> tuple[dict[str, str] | None, str]:
    """The working set of the calling chat and its preamble, for an email
    sub-run (§7.1.1). ``(None, "")`` for any other agent, and for a run whose
    tools do not act as its verified member (a shared room). Never raises."""
    try:
        from acb_skills import email_chat_context as ecc
    except Exception:
        return None, ""
    if agent_name != ecc.EMAIL_AGENT:
        return None, ""
    member = _email_ctx_member()
    org = _current_run_org()
    if not (member and org):
        return None, ""
    try:
        ws = await ecc.load_working_set(parent_ctx)
        await ecc.prime_mailboxes(str(org), member)
        return ws, ecc.subrun_preamble(ws, ecc.cached_mailboxes(str(org), member))
    except Exception as exc:
        _log.warning("executor.email_ws_unread", error=type(exc).__name__)
        return {}, ""


def _sub_call_events(
    calls: list[dict[str, Any]], *, agent_name: str, run_id: str,
) -> list[dict[str, Any]]:
    """The ``SUB_AGENT_TOOL_CALL_START`` and ``_RESULT`` events of a batch
    sub-run's calls, in the shape ``wrap_sub_agent_events`` gives a streamed
    sub-run: the arguments as JSON text, the result capped at ``RESULT_CAP``
    (``capped_result``: a failed result keeps its head and its tail, task 6157).
    """
    import json as _json

    from orchestrator.event_translator import capped_result

    events: list[dict[str, Any]] = []
    for c in calls:
        cid = str(c.get("id") or "") or f"{run_id}:{len(events)}"
        args = c.get("args")
        events.append({
            "type": "SUB_AGENT_TOOL_CALL_START", "agentName": agent_name,
            "runId": run_id, "toolCallId": cid,
            "toolCallName": str(c.get("name") or "tool"),
            "args": args if isinstance(args, str) else _json.dumps(args or {}, default=str),
        })
        events.append({
            "type": "SUB_AGENT_TOOL_CALL_RESULT", "agentName": agent_name,
            "runId": run_id, "toolCallId": cid,
            "content": capped_result(str(c.get("result") or ""), c.get("success") is not False),
            "success": c.get("success") is not False,
        })
    return events


def _note_sub_call(calls: list[dict[str, Any]], ev: dict[str, Any]) -> None:
    """Keep one streamed ``SUB_AGENT_TOOL_CALL_*`` event of a Copilot sub-run
    as a call, in the shape of :func:`_tool_calls_of`."""
    kind = ev.get("type")
    if kind == "SUB_AGENT_TOOL_CALL_START":
        calls.append({"id": str(ev.get("toolCallId") or ""),
                      "name": str(ev.get("toolCallName") or ""),
                      "args": ev.get("args") or {}, "result": "", "success": True})
    elif kind == "SUB_AGENT_TOOL_CALL_RESULT":
        cid = str(ev.get("toolCallId") or "")
        for c in calls:
            if c["id"] == cid:
                c["result"] = str(ev.get("content") or "")
                c["success"] = ev.get("success") is not False


async def _record_email_working_set(
    agent_name: str,
    parent_ctx: Any,
    before: dict[str, str] | None,
    calls: list[dict[str, Any]],
    emit: Any,
) -> None:
    """Write the working set after an email sub-run's *calls* (§7.1.1).

    Only the sub-run's own tool calls write it, never the model's text. A
    run that :func:`_email_working_set_for` skipped (``before`` None) writes
    nothing. Never raises."""
    if before is None or not calls:
        return
    try:
        from acb_skills import email_chat_context as ecc

        org, member = _current_run_org(), _email_ctx_member()
        boxes = ecc.cached_mailboxes(str(org or ""), member) if org and member else []
        # The member's list: a mailbox outside it never enters the set, and a
        # label becomes its id (rule 4). Always a list: when the read failed
        # it is empty, and a call that names a mailbox keeps the old set.
        after = ecc.update_working_set(before, calls, list(boxes))
        if after != before:
            await ecc.save_working_set(after, parent_ctx)
        # The mark names the mailbox of ALL the work under it, or none.
        mark = ecc.mailbox_mark(before, after, boxes, ecc.worked_in(calls, list(boxes)))
    except Exception as exc:
        _log.warning("executor.email_ws_unwritten", error=type(exc).__name__)
        return
    if mark is not None:
        # §7.1.1 rule 6: "Now working on <label>" where the email work moved
        # to another mailbox. A CUSTOM event, so the turn saves it.
        try:
            await emit({"type": "CUSTOM", "name": ecc.MAILBOX_MARK_EVENT, "value": mark})
        except Exception as exc:
            _log.warning("executor.email_mark_unsent", error=type(exc).__name__)


async def _load_agent_off_loop(agent_name: str, **kwargs: Any) -> Any:
    """``load_agent`` on a worker thread, with its duration logged.

    The loader runs git, file copies and a dependency check. On the event loop
    it stalled every other chat on the worker for the length of one fetch.
    ``to_thread`` copies the context, so the run binding still holds.
    """
    import time as _t
    started = _t.monotonic()
    task = asyncio.ensure_future(
        asyncio.to_thread(load_agent, agent_name, **kwargs)
    )
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        # A Stop during the load leaves the thread running. When it ends, it
        # holds a LoadedAgent that nobody owns, with its sys.path entries.
        def _release(done: "asyncio.Future[Any]") -> None:
            if not done.cancelled() and done.exception() is None:
                done.result().cleanup()

        task.add_done_callback(_release)
        raise
    finally:
        _log.info(
            "executor.load_agent_ms", agent=agent_name,
            elapsed_ms=round((_t.monotonic() - started) * 1000),
        )


def _open_answer_count(organization_id: str | None) -> None:
    """Open the count of the answer limits for this chat turn (task 6367).

    Only a top-level chat answer calls it. With both limit flags off for the
    org it opens nothing. *organization_id* is the server's value of the run,
    never request input. It never raises.
    """
    with contextlib.suppress(Exception):
        from orchestrator.answer_limits import open_answer_count

        open_answer_count(organization_id)


def _handoff_guarded(fn: Any) -> Any:
    """The hand-off guard of the streaming seam (task 6367, Aroh).

    The specialist tools and ``delegate_to_agent`` come straight to
    :func:`_run_sub_agent_streaming`, and until now no cycle or depth rule
    covered them. With ``CHAT_HANDOFF_GUARD_ORGS`` on for the run's org,
    ``acb_skills.agent_tools.handoff_enter`` asks ``_delegation_refusal``
    before any work, and grows ``_delegation_chain`` for the length of the
    sub-run. The token is reset in the ``finally``.

    ``call_agent`` and each branch of a fan-out ask the rule and grow the
    chain first, so they pass ``chain_recorded=True`` and the seam does not
    ask a second time. With the flag off ``handoff_enter`` gives None, and
    the seam runs as before. Fence: ``tests/unit/test_chat_runaway.py``.
    """

    @functools.wraps(fn)
    async def _guarded(*args: Any, chain_recorded: bool = False, **kwargs: Any) -> str:
        token = None
        if not chain_recorded:
            from acb_skills.agent_tools import handoff_enter

            agent_name = args[0] if args else kwargs.get("agent_name", "")
            entered = handoff_enter(str(agent_name))
            if isinstance(entered, str):
                return entered
            token = entered
        try:
            return await fn(*args, **kwargs)
        finally:
            if token is not None:
                from acb_skills.agent_tools import _delegation_chain

                with contextlib.suppress(Exception):
                    _delegation_chain.reset(token)

    return _guarded


@_handoff_guarded
async def _run_sub_agent_streaming(
    agent_name: str,
    message_str: str,
    run_id: str,
    event_queue: "asyncio.Queue[dict[str, Any] | None] | None" = None,
    model: str | None = None,
) -> str:
    """Run a sub-agent and forward its streaming events to *event_queue*.

    Called by ``call_agent`` when there is an active parent SSE queue so that
    the sub-agent's progress is visible in the UI in real time.

    *model* is the parent run's resolved tier. A delegated task inherits it,
    but never below the sub-agent's own default (``_sub_agent_tier``, owner
    2026-10-22), for both Copilot SDK and native MAF sub-agents.

    Supports GitHub Copilot SDK agents (native stream) and MAF agents (batch
    run with a single result delta at the end).

    When *event_queue* is ``None`` but ``_stream_relay_thread_id`` is set
    (Tier 1 / Tier 1.5 / any path without a queue), events are pushed
    directly to the Redis relay so the frontend subscriber receives them.

    Returns the final text response.
    """
    # WS-67 OA-7c: THE refusal of a hand-off to an agent whose pack the calling
    # chat run holds. The specialist tools, delegate_to_agent, call_agent and
    # call_agents_parallel all come here. It reads the parent's binding on the
    # parent's frame, before any work and before any mark of the chat.
    _pack_refused = _pack_delegation_refusal(agent_name, run_id)
    if _pack_refused is not None:
        return _pack_refused
    # WS-67 OA-9a: the worker runs only for a bound job (the second of three
    # callers that ask; `call_agent` and `run_agent` are the others).
    _worker_refused = _worker_refusal(agent_name)
    if _worker_refused is not None:
        return _worker_refused
    # RSA-3 rows C and D: a run with no pack record, such as a shared room, starts no
    # retired specialist. The consult answers, on the parent's frame.
    from orchestrator.consult import retired_handoff
    _retired = await retired_handoff(agent_name, message_str)
    if _retired is not None:
        return _retired
    settings = get_settings()
    # WS-67 OA-1 and OA-2: the member's own words, verbatim, and the reply
    # rules (quoted or inferred) head every delegated task. The executor adds
    # them, so no prompt and no model can leave them out. Read from the
    # PARENT's binding, on the parent's frame. WS-67 OA-4: `head_task` puts
    # the member's kept corrections and limits of the chat after the words.
    from acb_skills.handoff import head_task
    message_str = head_task(message_str)
    _repo_name: str | None = None
    _local_path: str | None = None
    _runtime: str = "maf"
    try:
        _all = _registry_entries()
        entry = next((e for e in _all if e["name"] == agent_name), None)
        if entry:
            raw = entry.get("repo_name") or ""
            # Pass the full org/repo slug — load_agent splits it when needed
            _repo_name = raw if raw else None
            _local_path = entry.get("local_path")
            _runtime = entry.get("agent_runtime", "maf")
    except (ImportError, Exception):
        pass

    # H-201 (§21.16): the sub-agent gets its OWN artifact context, derived
    # from its parent's below. This token restores the parent's exact value
    # in the finally, so the sub-agent can never change what the parent sees.
    from acb_skills.write_artifact import (
        artifact_context,
        delegation_target,
        derive_artifact_context,
        enter_artifact_context,
        reset_artifact_context,
    )
    _artifact_token = enter_artifact_context()
    # MCP-C3 review: this run's access lookup below arms the memory gate on
    # the PARENT's task. The token gives the parent its own gate back in the
    # finally, so a child's wider gate never outlives the hand-off.
    from acb_skills.memory_tools import enter_memory_permission, reset_memory_permission
    _memory_gate_token = enter_memory_permission()
    # WS-63 PZ-6a: a delegated run never writes the member's profile.
    _sub_writes_token = _bind_profile_writes(False)
    # The parent run's acting member, from the parent's bound context and
    # never from the delegated message (H-201 P2-c).
    _parent_member = str(artifact_context().get("member") or "")
    # The chat that asked: its working dir, store key, agent and session,
    # from the parent's bound context only (R5). A document this sub-agent
    # writes goes there, so its card opens in that chat.
    _deliver_to = delegation_target(artifact_context())
    # H-236: no egress tool for this sub-run when its parent was no_egress,
    # or when its own agent is covered. Decided once, from the parent's
    # binding, and bound at once, so no later path reads the parent's frame.
    _parent_ctx_sub = artifact_context()
    # CAPS-2: the PARENT's spill key (org, member, thread), read on the
    # parent's frame. A long answer of this sub-run is kept under it, so the
    # parent reads the ref and no other owner does. A parent that does not
    # hold the page reader gets no handle, only the cut answer.
    from acb_skills.tool_result_spill import READ_TOOL as _SPILL_READ_TOOL
    from acb_skills.tool_result_spill import owner_key as _spill_owner_key
    from acb_skills.write_artifact import run_holds_tool as _run_holds_tool
    _parent_spill_owner = (
        _spill_owner_key() if _run_holds_tool(_SPILL_READ_TOOL) else None)
    _sub_no_egress = _run_no_egress(agent_name, _parent_ctx_sub)
    # RX-1 (D169): a covered run keeps H-236 as it was, down the whole chain.
    _sub_cover = _covered_chain(agent_name, _parent_ctx_sub)
    _sub_marked = await _chat_marked(_parent_ctx_sub)
    # SHARE-1c-5: the object of the parent, by reference, so both read one mark.
    from acb_skills import shared_app_text
    # WS-67 OA-7c: a delegated run never inherits the run key or the record of
    # its parent's packs, so its own hand-offs are never refused for them.
    # OA-9c: a spawn child takes the key of its own pack tools instead.
    # HRD-11a: nor the binding of the item in focus, so it reads and writes none.
    derive_artifact_context(
        no_egress=_sub_no_egress, covered_chain=_sub_cover, chat_marked=_sub_marked,
        **_without_pack_keys(agent_name), **_without_job_key(agent_name),
        **_without_focus_key(), **shared_app_text.run_binding(_parent_ctx_sub),
    )
    _sub_calls: list[dict[str, Any]] = []

    # ── Redis relay fallback for paths without _active_run_queue ──────
    # Tier 1 (MAF AG-UI) and Tier 1.5 (Copilot SDK) don't set
    # _active_run_queue, so call_agent passes event_queue=None.  In that
    # case we push SUB_AGENT_* events directly to the Redis relay so the
    # frontend subscriber receives them in real time (same pattern as
    # ask_questions Path C).
    _relay_tid = _stream_relay_thread_id.get(None)
    _push_to_relay = bool(_relay_tid and event_queue is None)

    async def _emit_sub_event(evt: dict[str, Any]) -> None:
        """Push to queue (if available) and/or Redis relay."""
        if event_queue is not None:
            await event_queue.put(evt)
        if _push_to_relay:
            import json as _json_sub
            _payload = _json_sub.dumps(evt, default=str)
            _line = f"data: {_payload}\n\n"
            await _push_sse_to_stream(_relay_tid, _line)  # type: ignore[arg-type]

    # B6 Phase-5 Tier 0: init before the try so the finally can always restore.
    _integration_env_token: IntegrationEnvToken = None
    # WS-67 OA-8i review, P2: True once the sub-agent's own run ended. The
    # finally tells the calling run's pack record whether the hand-off
    # finished, also after a raise, a timeout or a Stop.
    _sub_done = False

    # Delegation is a run too, and until now it was invisible to everyone
    # outside the tab that started it: SUB_AGENT_* events reach the parent's
    # SSE stream and nothing else. So a delegated agent looked idle in the
    # office view while it was doing the work, and a second person watching a
    # shared room saw the parent stall with no explanation. `delegated_by` is
    # what makes it readable as one agent asking another rather than as two
    # unrelated runs that happen to overlap.
    import time as _time_sub
    _sub_started = _time_sub.monotonic()
    try:
        from acb_common import get_run_context
        _parent_agent = (get_run_context() or {}).get("agent")
    except Exception:
        _parent_agent = None
    try:
        from acb_common import publish_activity
        publish_activity(
            kind="agent", phase="start", agent=agent_name,
            run_id=run_id, source="delegation",
            delegated_by=_parent_agent, model=(model or None),
        )
    except Exception:
        pass

    try:
        # WS-17 EM-G11f3: a run of an agent that reads mail marks the CALLING
        # session now, before it does any work, so a cancel or an error cannot
        # skip the mark. After the no_egress decision, so the sub-run's tools do
        # not change. The specialist tools and delegate_to_agent come here.
        # WS-67 OA-8i review: this await and the next sit inside the try, so a
        # cancel here still reaches the finally and ``_pack_handoff_ended``.
        await _mark_untrusted_session(agent_name, _parent_ctx_sub)
        # §7.1.1 (D99): the email working set of the calling chat. An email
        # sub-run gets its ids as context, and the calls it makes update it. The
        # held state above is decided first, and nothing here changes it.
        _ws_before, _ws_preamble = await _email_working_set_for(agent_name, _parent_ctx_sub)
        # §15.4: a first-party-admin-only agent, delegated to by anyone else,
        # is refused as absent. The member is the PARENT run's (run binding).
        await _assert_may_run_agent(agent_name)
        # D84, D92: a delegated run never takes the retired Copilot runtime.
        # The label refuses before the load, so no clone and no import run.
        refuse_copilot_specialist(agent_name, label=_runtime)
        with await _load_agent_off_loop(
            agent_name, run_id=run_id, repo_name=_repo_name, local_path=_local_path,
        ) as loaded:
            mandatory = loaded.config.get("integrations", [])
            optional = loaded.config.get("optional_integrations", [])
            # 🔴 MCP-C3: the member's filter binds a delegated run too, BEFORE
            # the env injection below. This run has no session of its own, so
            # the check reads the parent's member from the run binding, and
            # folds the room of the chat that asked. A run with no member keeps
            # None, as before.
            _sub_authorizer = await _integration_authorizer(
                None, _delegated_authority_thread(_parent_ctx_sub), session_user=None,
            )
            integrations, _sub_warnings = build_integrations(
                mandatory, optional, settings, is_authorized=_sub_authorizer,
            )
            # Scope this sub-agent's creds to its run; restored in the finally.
            _integration_env_token = _bind_run_credentials(integrations)
            agents = loaded.build_agents()
            # The object, whatever its label says (WS-43n): a Copilot agent
            # does not run as a specialist. The caller gets the error text.
            refuse_copilot_specialist(agent_name, built=agents)
            # Honour .github/agents/<name>.agent.md instructions for sub-agents
            # too, so a delegated Copilot SDK agent keeps its authored identity.
            _agent_md_spec = _apply_agent_md_overrides(
                agents, loaded.agent_dir, agent_name,
            )
            # Technique #3: read tool_scope from config.json to inject only the
            # tools this sub-agent actually needs (avoids the Berkeley leaderboard
            # accuracy degradation from too many tools).
            _sub_tool_scope = _merged_tool_scope(
                loaded.config.get("tool_scope") or None
                if hasattr(loaded, "config")
                else None,
                _agent_md_spec,
            )
            # WS-67 OA-9b: the worker's scope is the tools of its job.
            _sub_tool_scope = _job_tool_scope(agent_name, _sub_tool_scope)
            _apply_own_tool_scope(
                agents,
                loaded.config.get("own_tool_scope") or None
                if hasattr(loaded, "config") else None,
            )
            # CRM-C7: no CRM record write in Mirror mode, read as the member.
            await _drop_mirror_record_writes(agents)
            _sub_own_tools = _count_agent_tools(agents)  # WS-8o
            _sub_run_tools = _inject_agent_tools(
                agents,
                is_sub_agent=True,
                tool_scope=_sub_tool_scope,
                agent_name=agent_name,
                # D85 and D129: a sub-agent, shared or personal, gets no
                # shell tool until the sandbox broker covers it.
                agent_config=getattr(loaded, "config", None),
                # H-236: and no egress tool when its parent is covered.
                no_egress=_sub_no_egress,
            )
            # CRM-Q32-5: the CRM facts block, read as the member.
            _sub_run_tools = await _add_crm_facts_block(
                agents, _sub_run_tools, no_egress=_sub_no_egress)
            _log_agent_tools_resolved(agent_name, agents, _sub_own_tools)
            if not agents:
                return f"({agent_name!r} returned empty agent list)"
            agent = agents[0]

            # The permission handler of a Copilot SDK agent (B6), ALWAYS with
            # the D85 shell guard, whatever handler its factory set.
            for _a in agents:
                _install_copilot_permission_handler(_a)

            # ── Set working directory for Copilot SDK sub-agents ──────────
            # The Copilot SDK CLI defaults to the gateway process CWD
            # unless working_directory is explicitly set.  Without this,
            # shell commands, file reads, AGENTS.md, and skill resolution
            # all happen in the wrong directory.
            # H-201 part 3: a sub-agent works in the tenant dir of its PARENT
            # run's tenant, never in its clone. No tenant raises
            # RunWorkspaceRefused, and the delegation answers with the error.
            # H-201 P2-c: a PERSONAL sub-agent works in the u: dir of the
            # parent's member. With no member it is refused, never put in o:.
            _sub_agent_dir, _sub_store_instance = _resolve_run_workspace(
                loaded.agent_dir, loaded.config,
                instance=_delegated_instance(
                    loaded.config, agent_name, _parent_member,
                ),
                organization_id=_resolve_sub_agent_org(),
            )
            # H-363: the sub-run's git dir and HEAD before it, for the
            # end-of-turn push step.
            _sub_git_dir = _git_dir_for(
                loaded.agent_dir, _sub_agent_dir, _sub_store_instance,
            )
            _sub_base_head = await _get_current_head(_sub_git_dir) if _sub_git_dir else ""
            # WS-43n: the label OR the object. A repo agent registered after
            # WS-43n gets "maf" when its config.json declares nothing, so the
            # label alone no longer finds every Copilot object (§15.5).
            _sub_is_copilot = _runtime == "github-copilot" or is_copilot_agent(agent)
            # A delegated run never goes BELOW its own agent's default tier
            # (owner, 2026-10-22). The email assistant runs on tier-powerful
            # in the Email app, and it got the orchestrator's tier-balanced
            # when the main chat asked it. A covered sub-agent runs its own
            # policy below, and that policy floors at the same default.
            model = _sub_agent_tier(
                model, agent, getattr(loaded, "config", None) or {},
                (_agent_md_spec.model or "").strip() if _agent_md_spec is not None else "",
                is_copilot=_sub_is_copilot,
            )
            if (
                _sub_is_copilot
                and hasattr(agent, "_default_options")
                and agent._default_options is not None
            ):
                agent._default_options["working_directory"] = _sub_agent_dir
                # ── HITL for sub-agents (P0-8) ─────────────────────────
                # Without this, a delegated Copilot SDK agent that calls
                # its native ask_user has no on_user_input_request handler
                # bound: the SDK blocks forever with no card in the UI.
                # Bind the same handler the top-level run uses, keyed by
                # the PARENT thread so /agent/respond-input resolves it.
                if (
                    _relay_tid
                    and not agent._default_options.get("on_user_input_request")
                ):
                    agent._default_options["on_user_input_request"] = (
                        _make_user_input_handler(_relay_tid)
                    )

            # ── The sub-agent's OWN artifact context (H-201, §21.16) ─────
            # A copy of the parent's, with the sub-agent's workspace, blob
            # key and integrations. session_id, the gateway and the member
            # stay the parent's, so a download URL opens in the parent's
            # chat. The parent's mapping does not change, and the token
            # above restores it when the sub-agent ends.
            derive_artifact_context(
                agent_name=agent_name,
                run_id=run_id,
                workspace_root=_sub_agent_dir,
                instance=_sub_store_instance,
                integrations=sorted(integrations),
                integration_warnings=dict(_sub_warnings),
                # A sub-agent never inherits the parent's sandbox root.
                permission_check_root=None,
                # D85: the SUB-agent's own answers, never its parent's. The
                # tool half, and the host half the Copilot permission guard
                # reads for the CLI's own shell.
                shell_tools_withheld=bool(_withheld_shell_tools(
                    agent_name, getattr(loaded, "config", None),
                )),
                host_shell_refused=_host_shell_refused(
                    agent_name, getattr(loaded, "config", None),
                ),
                # The push gate (2026-10-19): may this member push agent
                # code? From the run binding. Fence:
                # test_chat_autopush_reviewer_gate.py.
                agent_push_allowed=await _agent_push_binding(
                    _host_shell_refused(agent_name, getattr(loaded, "config", None)),
                ),
                # H-236: set from the parent's binding, never cleared here.
                # The batch run of a MAF sub-agent reads it as its parent.
                no_egress=_sub_no_egress,
                covered_chain=_sub_cover,
                chat_marked=_sub_marked,
                # The chat that asked. The batch run of a MAF sub-agent
                # passes it on (``delegation_target``).
                deliver_to=_deliver_to,
                # The SUB-agent's own tools (``run_holds_tool``, §14.10).
                run_tools=_sub_run_tools,
                # WS-67 OA-9b hardening: this run is a sub-run, so it never
                # holds ``spawn_subagents`` (``agent_tools.spawn_subagents``).
                sub_run=True,
            )

            # Skills-as-an-index bodies (QM-2). A sub-agent gets the COMPACT
            # index but the same full bodies — a body costs nothing until it
            # is read. No-op while SKILLS_INDEX_ONLY is off.
            materialize_skill_bodies_for_agent(
                agent_name, _sub_agent_dir, tool_scope=_sub_tool_scope,
                agent_config=getattr(loaded, "config", None),
            )

            text_parts: list[str] = []

            # Max chars returned from a sub-agent to the parent (technique #5).
            # Prevents single sub-agent calls from bloating the orchestrator's
            # context. The bound is high enough for a whole draft, because the
            # orchestrator relays a draft as it is.
            _MAX_SUB_RESULT_CHARS = int(
                os.environ.get(
                    "SUB_AGENT_MAX_RESULT_CHARS",
                    str(_SUB_AGENT_RESULT_CHARS_DEFAULT),
                )
            )

            if _sub_is_copilot and hasattr(agent, "run"):
                # Resolve model with priority:
                #   1. parent run's resolved tier (model arg) — tier inheritance
                #   2. copilot_chat_model (global setting)
                #   3. .github/agents/<name>.agent.md model (authored choice)
                #   4. Agent's model_tier from config.json
                _model = (model or "").strip() or (
                    getattr(settings, "copilot_chat_model", "") or ""
                ).strip() or (
                    (_agent_md_spec.model or "").strip()
                    if _agent_md_spec is not None else ""
                ) or (
                    loaded.config.get("model_tier") or ""
                ).strip()
                # WS-45 S4 (§4.5): a covered sub-agent runs its own policy.
                # It ignores the parent's tier, and a Copilot SDK agent keeps
                # the policy's tier for the whole run. None when not covered.
                _sub_tier = await _tier_policy_for_run(
                    agent_name, agent,
                    run_id=run_id, thread_id=None, model=model,
                    think_mode=artifact_context().get("think_mode"),
                    event_payload={"message": message_str},
                    config=loaded.config,
                    agent_md_model=(
                        (_agent_md_spec.model or "").strip()
                        if _agent_md_spec is not None else ""
                    ),
                    is_copilot=True, emit=False,
                    # Task 3592: a sub-agent is always a delegated run.
                    delegated=True,
                )
                if _sub_tier is not None:
                    _model = _sub_tier.run_tier()
                    _sub_tier.announce_run()
                # BYOK-by-default: normalise bare/empty names to the default
                # tier and force gateway routing (mirrors the chat path).
                _model, _is_sub_byok = _byok_default_model(_model, settings)

                if _model:
                    try:
                        if (
                            hasattr(agent, "_default_options")
                            and agent._default_options is not None
                        ):
                            # BYOK: route LiteLLM-gateway models through the
                            # gateway's /v1 endpoint so the Copilot SDK session
                            # uses the BYOK provider instead of the default
                            # api.githubcopilot.com endpoint.
                            if _is_sub_byok:
                                _gw_base = (
                                    getattr(
                                        settings, "litellm_base_url", ""
                                    )
                                    or "http://127.0.0.1:8080"
                                ).rstrip("/")
                                # /v1 only — LLM API key, not the identity
                                # token: this provider config is attached to
                                # agent code (BO-2 residual #4).
                                _gw_key = (
                                    getattr(settings, "llm_api_key", "")
                                    or "sk-local"
                                ).strip()
                                agent._default_options["provider"] = {
                                    "type": "openai",
                                    "base_url": f"{_gw_base}/v1",
                                    "api_key": _gw_key,
                                }
                                agent._default_options["model"] = _model
                                _log.info(
                                    "executor.sub_agent_byok",
                                    agent=agent_name,
                                    model=_model,
                                    base_url=_gw_base,
                                )
                            else:
                                agent._default_options["model"] = _model
                    except Exception:
                        pass

                # H-201 (§21.16): the SDK runs tool calls with no context of
                # this run. Carry the sub-agent's OWN context into them.
                from orchestrator.copilot_agent import carry_run_context
                for _a in agents:
                    carry_run_context(_a)
                async with agent:
                    stream = agent.run(
                        f"{_ws_preamble}\n\n{message_str}" if _ws_preamble else message_str,
                        stream=True,
                    )
                    # ONE canonical mapping, sub-agent envelope on top —
                    # only the wrapper differs from the parent stream paths.
                    _sub_t_state = _TranslationState(run_id)
                    async for update in stream:
                        for _sev in _wrap_sub_agent_events(
                            _translate_update(update, _sub_t_state),
                            agent_name=agent_name, run_id=run_id,
                        ):
                            if _sev["type"] == "SUB_AGENT_TEXT_DELTA":
                                text_parts.append(_sev["delta"])
                            _note_sub_call(_sub_calls, _sev)
                            await _emit_sub_event(_sev)
                    # Release a line that the placeholder filter still holds.
                    for _sev in _wrap_sub_agent_events(
                        _close_text_message(_sub_t_state),
                        agent_name=agent_name, run_id=run_id,
                    ):
                        if _sev["type"] == "SUB_AGENT_TEXT_DELTA":
                            text_parts.append(_sev["delta"])
                        await _emit_sub_event(_sev)
            else:
                # MAF or unknown runtime: batch run, emit one result delta.
                # Forward the parent's resolved tier so native MAF sub-agents
                # inherit it (run_agent applies it via default_options["model"]).
                # WS-29 acb_graph slice 6a: a sub-agent acts in its PARENT's
                # tenant — resolve the parent run's org SERVER-SIDE (from
                # _RUN_ORG / the bound tenant, never message_str) and pass it so
                # the batch path binds it for this sub-run's acb_graph writes.
                result = await run_agent(
                    agent_name,
                    {"message": message_str, "mode": "sub_task",
                     # §7.1.1: the working set, as context and never as the
                     # member's words. Absent when the chat has none.
                     **({"system_context": _ws_preamble} if _ws_preamble else {})},
                    run_id=run_id,
                    model=model,
                    organization_id=_resolve_sub_agent_org(),
                )
                _sub_calls = list(result.get("tool_calls") or [])
                # §7.1.1 rule 5: a batch run streams no step, so its calls go
                # to the parent now, with their arguments and capped results,
                # and the one assistant draws their cards.
                for _sev in _sub_call_events(_sub_calls, agent_name=agent_name, run_id=run_id):
                    await _emit_sub_event(_sev)
                text = result.get("result") or result.get("answer") or ""
                if isinstance(text, dict):
                    text = text.get("content", str(text))
                final_text = str(text) if text else ""
                if final_text:
                    text_parts.append(final_text)
                    await _emit_sub_event({
                        "type": "SUB_AGENT_TEXT_DELTA",
                        "agentName": agent_name,
                        "runId": run_id,
                        "delta": final_text,
                    })

            _sub_done = True  # OA-8i: the sub-agent's run ended
            # §7.1.1: the ids this email sub-run worked on, for the next turn.
            await _record_email_working_set(
                agent_name, _parent_ctx_sub, _ws_before, _sub_calls, _emit_sub_event,
            )
            # HRD-11a: the email or the task that this sub-run read or acted on
            # last, for the next turn of the calling chat. Its calls only.
            await _record_chat_focus(agent_name, _parent_ctx_sub, _sub_calls)

            # ── Technique #5: sub-agent result compression ───────────────
            # Anthropic multi-agent research: sub-agents explore with 10k+
            # tokens but the parent only needs a 1-2k summary.  Cap here to
            # prevent single sub-agent calls from bloating the orchestrator.
            # H-363: the one end-of-turn push step. The parent reads the text.
            _sub_push = await _settle_agent_push(
                agent_name, _sub_git_dir, run_id,
                since_sha=_sub_base_head or None,
            )
            if _sub_push:
                text_parts.append(_sub_push)
            raw_result = "\n".join(text_parts)
            if not raw_result:
                return f"({agent_name!r} returned an empty response)"
            return _sub_agent_answer(
                raw_result, agent_name, _parent_spill_owner, _MAX_SUB_RESULT_CHARS,
            )

    except Exception as exc:
        # Task 6368: a budget refusal in a sub-run stops the whole turn.
        _budget_stop.note(budget_code(exc))
        await _emit_sub_event({
            "type": "SUB_AGENT_ERROR",
            "agentName": agent_name,
            "runId": run_id,
            "error": str(exc),
        })
        _sub_drop = _drop_agent_push(run_id, "the sub-task failed")
        return f"Sub-task to {agent_name!r} failed: {exc}" + (
            f"\n{_sub_drop}" if _sub_drop else ""
        )
    finally:
        # WS-67 OA-8i review, P2: first, before any await, the calling run's
        # pack record learns whether this hand-off finished.
        _pack_handoff_ended(agent_name, _parent_ctx_sub, finished=_sub_done, calls=_sub_calls,
                            run_id=run_id)
        _drop_agent_push(run_id, "the sub-task did not finish")
        try:
            from acb_common import publish_activity
            publish_activity(
                kind="agent", phase="end", agent=agent_name,
                run_id=run_id, source="delegation",
                delegated_by=_parent_agent,
                duration_ms=int((_time_sub.monotonic() - _sub_started) * 1000),
            )
        except Exception:
            pass
        # B6 Phase-5 Tier 0: tear down this sub-agent's scoped integration creds
        # so a delegated agent's secrets don't linger for the parent/next run.
        _release_run_credentials(_integration_env_token)
        # MCP-C3 review: give the parent back its own memory gate, before any
        # await of this finally, so nothing can skip it.
        reset_memory_permission(_memory_gate_token)
        # WS-43d (§16.3): a delegated run's run data ends with it too.
        await _end_sandbox_run()
        # Give the parent back its own artifact context (H-201, §21.16).
        reset_artifact_context(_artifact_token)
        _release_profile_writes(_sub_writes_token)
        # WS-63 PZ-6a fix round 1: the parent now reads another agent's
        # answer, so its profile writes close for the rest of its run.
        _close_profile_writes()


def _custom_apps_root() -> Path:
    """Root directory that per-session workspaces must live under.

    Matches the Custom Apps workspace root used by the gateway apps routes:
    ``settings.custom_apps_root`` when configured, else
    ``{agents_clone_dir}/custom_apps``.
    """
    settings = get_settings()
    raw = str(getattr(settings, "custom_apps_root", "") or "")
    if raw:
        return Path(raw).expanduser().resolve()
    return (Path(settings.agents_clone_dir).expanduser() / "custom_apps").resolve()


#: The folders of the App Workshop apps of one organization. The explicit
#: ``organization_id`` filter holds also for a role that bypasses RLS.
#: A Studio package (``format = 'manifest'``) has no folder.
_ORG_APP_FOLDERS_SQL = (
    "SELECT workspace_path FROM apps "
    "WHERE organization_id = CAST(:org AS uuid) "
    "AND format IS DISTINCT FROM 'manifest' "
    "AND workspace_path IS NOT NULL AND btrim(workspace_path) <> ''"
)


def _app_workspace_of_org(resolved: Path, org: str | None) -> bool:
    """True when *resolved* lies in the folder of an app of *org* (task 2462).

    The folder of an app made before WS-STU A3b-1 is ``apps_root()/<slug>``.
    So a stale path to a folder of a deleted app of org A can point at a
    folder that another app uses later. A new app has its folder at
    ``apps_root()/<app id>``. A path check under the root is not enough. The
    run's org must own an ``apps`` row whose folder holds the path.

    It fails closed: no org, a read error or no matching row answers False.
    *org* comes from the run binding, never from input (R5). The read always
    binds *org* (``acb_graph.tenant_session``), as the gateway's twin
    ``workspace._app_workspace_for`` does, so it holds with the
    ``ACB_GRAPH_TENANT_BIND`` flag OFF too.
    Fence: ``tests/unit/test_app_delete_workspace_r8.py``.
    """
    if not org:
        return False
    try:
        from acb_graph import tenant_session
        from sqlalchemy import text

        with tenant_session(str(org)) as s:
            rows = s.execute(text(_ORG_APP_FOLDERS_SQL), {"org": str(org)}).fetchall()
    except Exception as exc:
        _log.warning("executor.app_workspace_lookup_failed", error=str(exc)[:200])
        return False
    try:
        root = _custom_apps_root()
    except OSError:
        return False
    for row in rows:
        try:
            folder = Path(str(row.workspace_path)).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            continue
        # A corrupt row that names the root itself must never cover every app.
        if folder == root or not folder.is_relative_to(root):
            continue
        if resolved == folder or resolved.is_relative_to(folder):
            return True
    return False


def _session_workspace_override(
    thread_id: str | None, agent_config: dict[str, Any]
) -> str | None:
    """Per-session working-directory override for opt-in agents.

    An agent whose config sets ``"allow_session_workspace": true`` (the
    ``app-builder``) runs each chat session in the workspace bound to that
    session (``chat_session.workspace_path``, set by the Workshop UI via
    ``PATCH /agent/workspace/{session_id}``) instead of its own clone.

    Fail-closed containment: the stored path must resolve to an existing
    directory inside the Custom Apps root — anything else (traversal,
    symlink escape, stale path) falls back to the agent clone.

    Task 2462: the folder must also be the folder of an app of the run's own
    org (:func:`_app_workspace_of_org`). A stale path to a slug that another
    org took after a delete falls back the same way.
    """
    if not thread_id or not agent_config.get("allow_session_workspace"):
        return None
    run_org = _RUN_ORG.get(thread_id)
    workspace_path = ""
    try:
        from sqlalchemy import text
        _open = _graph_session_opener(thread_id)
        # flag ON + no resolvable tenant → fall back to the agent clone. flag OFF
        # → _open is the unbound get_session, byte-identical to before.
        if _open is None:
            return None
        with _open() as s:
            row = s.execute(
                text("SELECT workspace_path FROM chat_session WHERE id = :id"),
                {"id": thread_id},
            ).fetchone()
        if row and row.workspace_path:
            workspace_path = str(row.workspace_path)
    except Exception:
        return None
    if not workspace_path:
        return None
    try:
        resolved = Path(workspace_path).expanduser().resolve(strict=True)
        root = _custom_apps_root()
        if (
            resolved.is_dir() and resolved != root and resolved.is_relative_to(root)
            and _app_workspace_of_org(resolved, run_org)
        ):
            return str(resolved)
    except OSError:
        pass
    _log.warning(
        "executor.session_workspace_rejected",
        thread_id=thread_id,
        workspace_path=workspace_path,
    )
    return None


def _resolve_agent_instance(
    agent_config: dict[str, Any], agent_name: str, actor: str,
) -> str:
    """The state-partition key for this run: ``''`` / ``u:<email>`` / ``t:<team>``.

    Resolved from the agent's declared ``sharing`` block
    (:class:`acb_skills.manifest.AgentManifest`), keyed by the acting member.
    Only a real email counts as an actor: background runs (cron, webhooks,
    the reconciler) and legacy ``user_id='default'`` payloads resolve to the
    shared partition rather than minting a ``u:default`` bucket nobody can
    reach again — the same asymmetry `_integration_authorizer` documents.
    Never raises; an unparseable config means shared, today's behaviour.
    """
    if "@" not in (actor or ""):
        return ""
    try:
        from acb_skills.manifest import AgentManifest
        manifest = AgentManifest.from_config(agent_config, name=agent_name)
        return manifest.instance_key(actor)
    except Exception:
        return ""


def _delegated_instance(
    agent_config: dict[str, Any], agent_name: str, member: str,
) -> str:
    """The partition key of a DELEGATED run, keyed by the PARENT's member.

    H-201 P2-c (§21.16). A delegated run gets a message and no ``user_email``,
    so a personal agent resolved ``''`` and ran in the org dir ``o:<org>``.
    *member* is the parent run's acting member, from the parent's bound
    artifact context and never from the delegated payload (R5). A personal
    agent with no member has no dir of its own, so it is refused with
    :class:`RunWorkspaceRefused`. It never falls back to ``o:``.
    """
    instance = _resolve_agent_instance(agent_config, agent_name, member)
    if instance:
        return instance
    try:
        from acb_skills.manifest import AgentManifest
        personal = (
            AgentManifest.from_config(agent_config, name=agent_name)
            .sharing.instancing == "personal"
        )
    except Exception:
        personal = False
    if personal:
        raise RunWorkspaceRefused(
            f"Agent {agent_name!r} is personal, and the run that delegated to "
            "it has no member. It has no working dir, so it cannot run."
        )
    return ""


def _own_instance(
    agent_config: dict[str, Any], agent_name: str, actor: str, event_payload: Any,
    folder_member: str | None = None,
) -> str:
    """The partition key of a run with no parent run, with one log line.

    Task 6895. *folder_member* keys a PERSONAL agent when *actor* names
    nobody (see :func:`run_agent`). A step of a workflow that no chat started
    and a signed webhook name no member, so a personal agent works in the
    organization's dir there, by decision. No such run may be silent, so this
    writes one warning. It never refuses, and it never takes the member who
    pays for the run (:func:`_run_member`). A workflow that a chat started has
    that chat as its parent until its first pause, so
    :func:`_delegated_instance` keys those steps. A step after a resume has no
    parent, and comes here.
    Fence: ``tests/unit/test_batch_run_folder.py``.
    """
    instance = _resolve_agent_instance(agent_config, agent_name, actor)
    if instance:
        return instance
    try:
        from acb_skills.manifest import AgentManifest
        personal = (
            AgentManifest.from_config(agent_config, name=agent_name)
            .sharing.instancing == "personal"
        )
    except Exception:
        personal = False
    if personal and folder_member:
        instance = _resolve_agent_instance(agent_config, agent_name, folder_member)
        if instance:
            return instance
    if personal:
        source = event_payload.get("source") if isinstance(event_payload, dict) else ""
        _log.warning(
            "executor.personal_agent_without_member", agent=agent_name,
            source=str(source or "")[:40],
        )
    return ""


def _bind_run_instance(instance: str, run_id: str = "") -> None:
    """Top up this run's correlation context with its tenant partition (WS-6a).

    A SECOND, additive :func:`acb_common.bind_run_context` call rather than a
    moved one — deliberately. The run boundary binds run_id/thread_id/agent/
    user/source *before* ``load_agent`` so a failure DURING load is still
    correlated, but :func:`_resolve_agent_instance` cannot run until the config
    is loaded. Binding only ``instance`` here leaves every earlier field in
    place and keeps the blast radius to one key.

    ``''`` (the shared partition) binds nothing — bind_run_context only takes
    non-empty values — so a shared agent's context has no ``instance`` key,
    which is exactly how the store spells "shared" (migration 136). Never
    raises: attribution must not be able to fail a run.

    The live presence key is patched too, given *run_id*. It was written from
    the ``phase="start"`` event body, published before the load and therefore
    without an instance — so without this refresh ``active_runs()``,
    ``/observability/active`` and the office roster could never show a
    partition for ANY run. Patching the snapshot beats re-publishing a start
    event, which every stream consumer would read as a second activation.

    **Scope — this is the partition of the run that RESOLVED it.** A delegated
    sub-run (``_run_sub_agent_streaming``) resolves none and cannot unbind the
    caller's, so its events inherit the caller's ``instance`` while its blobs
    are written under the shared partition. Known asymmetry, recorded in
    ``specs/observability_e2.md`` §7 WS-6a; do not read the stamp as proof
    that a given event's blobs live in that partition.
    """
    try:
        from acb_common import bind_run_context
        bind_run_context(instance=instance)
    except Exception:
        pass
    if not instance or not run_id:
        return
    try:
        from acb_common import refresh_run_presence
        refresh_run_presence(run_id, instance=instance)
    except Exception:
        pass


class RunWorkspaceRefused(RuntimeError):
    """A shared agent's run has no tenant, so it has no working dir.

    H-201 part 3 (``projects_ai_chat.md`` §21.15). The one clone
    ``repos/<agent>`` holds the code of a shared agent for every tenant. A run
    with no tenant must not fall back to it for its writes, so the run is
    refused before the agent starts. It fails closed, and it writes nothing.
    """


# ── Agents for the platform's own admins only (owner, 2026-10-03, §15.4) ────
#: Only an admin of the first-party organization (``organization.first_party``,
#: migration 157) may run these, through ANY path: chat, the gateway run API,
#: delegation, workflows, webhooks and cron. ``metorite`` is the root dev agent
#: (repo-root ``agents.py``). It keeps its Copilot CLI shell for those admins
#: (``_tool_injection._D85_OWNER_PENDING``), and this gate is what makes that
#: safe. Fence: ``tests/unit/test_root_agent_first_party.py`` (WS43-F17).
_FIRST_PARTY_ADMIN_ONLY_AGENTS: frozenset[str] = frozenset({"metorite"})

#: The established gate of an admin act: the nine member-admin routes require
#: it (``require_permission("admin:members:manage")``), and only the ``owner``
#: (``*``) and ``admin`` roles hold it (migration 130). ``admin:members:read``
#: is NOT an admin check, because migration 130 gives it to ``manager`` too.
_FIRST_PARTY_ADMIN_PERMISSION = "admin:members:manage"


class AgentNotFound(AgentLoadError):
    """The agent is refused to this caller, and the refusal reads as absent.

    An ``AgentLoadError``, so every path answers it as it answers an agent it
    cannot load: no self-anneal, no self-mutation, and no word that the agent
    exists. The sync run API maps it to 404.
    """


def _agent_slug(agent_name: str) -> str:
    """The name a gate compares: lower case, with no ``agent-`` prefix."""
    name = str(agent_name or "").strip().lower()
    return name[len("agent-"):] if name.startswith("agent-") else name


async def _first_party_admin_runs() -> tuple[bool, str]:
    """Is the run on this frame a first-party admin's? ``(allowed, why)``.

    The member and the org come from the run binding only, never from the
    payload (R11). A direct run binds its member at its boundary, and a
    delegated run keeps its parent's member, because a run that binds no user
    leaves the parent's ``user`` and ``member_verified`` in place. Every
    failure answers no.

    The member must be an active member of the run's org
    (``acb_auth.access.is_active_member``), and the admin permission is read
    in the run's org (``acb_auth.access.resolve_access_in_org``). A person
    with an active membership in two orgs passes only when their role row is
    in the run's org (PLN-Q5, H-232b). Roles live on one ``app_user`` row, in
    one org (D48 moves them). A failed read or a mismatch answers no.
    """
    from acb_common import get_run_context

    ctx = get_run_context()
    member = str(ctx.get("user") or "").strip()
    if not member or ctx.get("member_verified") != "1":
        return False, "no verified member"
    org = _current_run_org()
    if not org:
        return False, "no organization"
    try:
        from orchestrator.mutation import _read_first_party
        if not await _read_first_party(org):
            return False, "not the first-party organization"
    except Exception as exc:
        return False, f"the first-party check failed: {str(exc)[:120]}"
    # H-232: the member must belong to the run's org. ``resolve_access`` reads
    # roles by email alone, so an admin of another org passed this gate.
    # H-232b: ask about the run's org, not "the member's one org", because
    # ``resolve_identity`` has no answer for a person in two orgs under the
    # cutover. Fence: ``tests/unit/test_root_agent_first_party.py``.
    access, why = await _member_access_in_run_org(member, org)
    if access is None:
        return False, why
    if not (access.is_active and access.has(_FIRST_PARTY_ADMIN_PERMISSION)):
        return False, "not an admin of the first-party organization"
    return True, ""


async def _member_access_in_run_org(
    member: str, org: str,
) -> tuple[Any, str]:
    """The member's access in the run's org, or ``(None, why)``. H-232b.

    Two ``acb_auth`` reads keyed on ``(email, org)``. First the membership
    (``is_active_member``), then the roles of the member in that org
    (``resolve_access_in_org``). Both fail closed, and an exception is a
    refusal. Both run gates call it: :func:`_first_party_admin_runs` and
    :func:`_agent_push_allowed`.
    """
    try:
        from acb_auth.access import is_active_member
        member_ok = await is_active_member(member, org)
    except Exception as exc:
        return None, f"the membership check failed: {str(exc)[:120]}"
    if not member_ok:
        return None, "the member is not of the run's organization"
    try:
        from acb_auth.access import resolve_access_in_org
        access = await resolve_access_in_org(member, org)
    except Exception as exc:
        return None, f"the access check failed: {str(exc)[:120]}"
    return access, ""


async def _agent_push_allowed() -> tuple[bool, str]:
    """May the member of this run push agent code? ``(allowed, why)``.

    The rule of the self-mutation queue's reviewer, in its one implementation
    (``acb_auth.agent_operator.may_review_agent_commits``): ``agents:manage``
    in the first-party org or in an org of ``AGENT_REGISTRY_ORGS``. The member
    and the org come from the run binding only, never from the payload (R5), as in
    :func:`_first_party_admin_runs`. Every failure answers no.

    H-232b: the member must be an active member of the run's org, and the
    permission is read in the run's org (:func:`_member_access_in_run_org`).
    Before, ``resolve_access`` read it by email alone, so an ``agents:manage``
    holder of another org passed on a run of a registry org.

    The run binds the answer as ``agent_push_allowed``. The Copilot permission
    guard and ``run_script`` read it, and :func:`_detect_agent_commits` asks it
    again before it records a pushed commit as approved.
    Fence: ``tests/unit/test_chat_autopush_reviewer_gate.py``.
    """
    from acb_common import get_run_context

    ctx = get_run_context()
    member = str(ctx.get("user") or "").strip()
    if not member or ctx.get("member_verified") != "1":
        return False, "no verified member"
    org = _current_run_org()
    if not org:
        return False, "no organization"
    access, why = await _member_access_in_run_org(member, org)
    if access is None:
        return False, why
    try:
        from acb_auth.agent_operator import may_review_agent_commits
    except Exception as exc:
        return False, f"the access check failed: {str(exc)[:120]}"
    if not access.is_active:
        return False, "not an active member"
    if not await may_review_agent_commits(org, access.has):
        return False, (
            "not a reviewer of agent code (agents:manage in the first-party "
            "org or an AGENT_REGISTRY_ORGS org)"
        )
    return True, ""


async def _agent_push_binding(host_shell_refused: bool) -> bool:
    """The ``agent_push_allowed`` value that a run boundary binds.

    A run whose host shell is refused cannot run git, so it binds ``False``
    and skips the access read.
    """
    if host_shell_refused:
        return False
    try:
        allowed, _why = await _agent_push_allowed()
    except Exception:
        return False
    return allowed


async def _assert_may_run_agent(agent_name: str) -> None:
    """Refuse a first-party-admin-only agent to everyone else (§15.4).

    Each run boundary calls it once, before it loads the agent:
    ``run_agent_stream``, ``_run_agent_inner`` and
    ``_run_sub_agent_streaming``. Every other agent passes untouched. A
    refusal raises :class:`AgentNotFound`, so the agent's existence does not
    show. The reason goes to the log only.
    """
    if _agent_slug(agent_name) not in _FIRST_PARTY_ADMIN_ONLY_AGENTS:
        return
    allowed, why = await _first_party_admin_runs()
    if allowed:
        return
    _log.warning("executor.agent_run_refused", agent=agent_name, reason=why)
    raise AgentNotFound(f"Agent {agent_name!r} not found.")


def _resolve_run_workspace(
    agent_dir: Path,
    agent_config: dict[str, Any],
    session_override: str | None = None,
    instance: str = "",
    organization_id: str | None = None,
) -> tuple[str, str]:
    """``(working dir, blob-store instance)`` for one run.

    The order is exact. It is the order of :func:`_resolve_effective_agent_dir`
    with one new step, and one refusal at the end:

    1. the session override (the App Workshop's app dir);
    2. a ``personal``/``team`` key (``u:<email>`` / ``t:<team>``);
    3. the ``workspace_root`` of ``config.json``, when it exists on disk;
    4. **the tenant dir** ``state/<agent>/<o:org slug>``, for a run whose
       manifest key is ``''`` (H-201 part 3). The store key is ``o:<org>``, so
       disk and store agree, and the primary key of ``agent_blob`` can never
       join two tenants at one path;
    5. **no tenant: :class:`RunWorkspaceRefused`.** The clone is never a
       working dir any more.

    *organization_id* is the run's tenant from the run binding (``_RUN_ORG``
    or ``current_tenant``), never from the event payload (R5).
    """
    if session_override:
        return session_override, instance
    if instance:
        from acb_skills.agent_paths import ensure_state_dir
        # The clone dir's basename IS the agent name (loader clones with
        # clone_as=agent_name), so no separate parameter to drift from it.
        return str(ensure_state_dir(agent_dir.name, instance)), instance
    external = _configured_workspace_root(agent_config)
    if external:
        return external, ""
    if organization_id:
        return _tenant_workspace(agent_dir.name, organization_id)
    raise RunWorkspaceRefused(
        f"Agent {agent_dir.name!r} is shared, and this run has no tenant. "
        "It has no working dir, so it cannot run."
    )


def _tenant_workspace(agent_name: str, organization_id: str) -> tuple[str, str]:
    """``(tenant dir, o:<org>)`` for a shared agent, made and stamped.

    The dir must lie strictly below ``state_root()`` with every link
    followed. The check comes BEFORE ``ensure_state_dir``, as in the gateway:
    a link planted at ``state/<agent>`` must not make a folder or a marker
    inside a clone. Raises :class:`RunWorkspaceRefused` otherwise.
    """
    from acb_skills.agent_paths import (
        agent_state_dir,
        ensure_state_dir,
        state_root,
        tenant_instance,
    )
    key = tenant_instance(organization_id)
    root = state_root().resolve()
    planned = agent_state_dir(agent_name, key).resolve()
    if planned != root and planned.is_relative_to(root):
        made = ensure_state_dir(agent_name, key)
        if made.resolve().is_relative_to(root):
            return str(made), key
    raise RunWorkspaceRefused(
        f"Agent {agent_name!r}: the tenant working dir resolves outside "
        "the state root."
    )


def _configured_workspace_root(agent_config: dict[str, Any]) -> str:
    """``config.json``'s ``workspace_root``, resolved, or ``''``.

    ``"$SOME_REPO_ROOT"`` reads the environment variable. A path that is not a
    directory on disk gives ``''``.
    """
    raw = agent_config.get("workspace_root") or ""
    if not raw:
        return ""
    resolved = raw
    if raw.startswith("$"):
        resolved = os.environ.get(raw[1:], "")
    if resolved and Path(resolved).is_dir():
        return resolved
    _log.debug(
        "executor.workspace_root_unavailable",
        configured=raw,
        resolved=resolved,
    )
    return ""


def _resolve_effective_agent_dir(
    agent_dir: Path,
    agent_config: dict[str, Any],
    session_override: str | None = None,
    instance: str = "",
    organization_id: str | None = None,
) -> str:
    """Resolve the effective working directory for an agent.

    H-201 part 3: this is ``_resolve_run_workspace(...)[0]``. A shared agent
    with a tenant works in its tenant dir, and a shared agent with no tenant
    raises :class:`RunWorkspaceRefused`. The text below is the older rule
    for the first three steps.

    By default this is the agent's clone directory.  If the agent config
    specifies ``workspace_root`` (optionally as an env-var reference like
    ``"$SOME_REPO_ROOT"``), that directory is used instead — provided it
    exists on disk.

    ``session_override`` (an already-validated per-session workspace from
    :func:`_session_workspace_override`) takes precedence over both.

    ``instance`` (a non-empty key from :func:`_resolve_agent_instance`) wins
    over ``workspace_root`` but not over the session override: a personal
    agent's run must land in the tenant's private state directory
    (:func:`acb_skills.agent_paths.agent_state_dir`) — pointing it at a
    shared external repo would reintroduce exactly the commingling the
    partition exists to prevent. The directory is created here because the
    run is about to write into it, and because callers treat the returned
    path as existing (push guard, mkdir of the visible folders, rehydrate).

    This lets an agent opt in to working on an external repo while its
    agent definition stays in its own clone, exactly like every other
    Copilot SDK agent.  When unset (the default), a shared agent works in
    its tenant dir, never in the clone (H-201 part 3).
    """
    return _resolve_run_workspace(
        agent_dir, agent_config,
        session_override=session_override, instance=instance,
        organization_id=organization_id,
    )[0]


def _rehydrate_target(
    agent_dir: Path, instance: str, organization_id: str | None,
) -> tuple[str, str, str | None] | None:
    """``(dir, instance, legacy instance)`` for the blob-store rehydrate.

    A personal/team run restores its own key into its own state dir. A shared
    run restores ``o:<org>`` into the tenant dir, and also this tenant's rows
    from before the tenant dir (``instance=''``, S15). A run with neither
    restores nothing, and never into the clone (H-201 part 3).
    """
    from acb_skills.agent_paths import ensure_state_dir

    if instance:
        return str(ensure_state_dir(agent_dir.name, instance)), instance, None
    if organization_id:
        try:
            where, key = _tenant_workspace(agent_dir.name, organization_id)
        except RunWorkspaceRefused:
            return None
        return where, key, ""
    return None


def _git_dir_for(agent_dir: Path, effective_dir: str, store_instance: str) -> str:
    """The dir of the git helpers, the self-anneal and the self-mutation.

    A shared agent's tenant dir holds no code and is not a checkout, so those
    helpers keep the clone, as before H-201 part 3. Every other run keeps its
    working dir, so a personal agent is unchanged.

    WS-43e (§7.5 rule A): it returns ``""`` when that dir is a sandbox dir, a
    dir that a container mounts now or mounted. The helpers then skip the run,
    and the self-anneal and the self-mutation get no dir (:func:`_repair_dir`).
    """
    from acb_skills.agent_paths import is_tenant_instance

    chosen = str(agent_dir) if is_tenant_instance(store_instance) else effective_dir
    return chosen if _host_git_ok(chosen) else ""


def _repair_dir(git_dir: str | None, effective_dir: str | None) -> str | None:
    """The dir of the self-anneal and the self-mutation, or ``None``.

    It is the git dir, else the working dir, as before. WS-43e (§7.5 rule A):
    it is ``None`` when that dir is a sandbox dir. The self-anneal rewrites
    files there with plain path calls, and the self-mutation runs host git
    there, so neither may touch a dir that a container could write.
    """
    chosen = git_dir or effective_dir
    return chosen if chosen and _host_git_ok(chosen) else None


def _host_git_ok(path: str | os.PathLike[str] | None) -> bool:
    """True when host git may run in *path* (§7.5 rule A, WS-43e).

    Every host git site of this module asks it first. It is
    ``sandbox_broker.host_git_allowed``: a sandbox dir answers ``False``, and
    so does an empty path. Fence WS43-F13.
    """
    if not path:
        return False
    from orchestrator.sandbox_broker import host_git_allowed

    try:
        return host_git_allowed(path)
    except Exception as exc:  # a run must never fail, or hide its own error, here
        _log.warning("executor.host_git_check_failed", error=str(exc)[:300])
        return False


async def _maybe_sandbox_session_workspace(
    *,
    thread_id: str | None,
    session_ws: str | None,
    effective_agent_dir: str,
    agent_dir: Path,
    agent: Any,
    settings: Any,
) -> None:
    """BO-7 phase 2: containerize a session-workspace-override agent's Copilot
    CLI (the App Workshop app-builder — identified via the SAME
    ``allow_session_workspace`` hook :func:`_session_workspace_override` gates
    on, never a hardcoded agent name) when ``"app_builder"`` is in
    ``settings.copilot_sandbox_scope``.

    Sticky per-``thread_id`` reuse (``copilot_sandbox.get_or_spawn_sticky``) —
    a fresh container on every chat turn would regress the latency this
    interactive path doesn't have today.

    Mutates *agent* (``_sandbox_cli_url``, ``_default_options
    ["working_directory"]``) in place, and sets ``permission_check_root`` in
    this run's artifact context, on success. Off by default (empty
    scope); any spawn failure leaves *agent* untouched, falling back to the
    in-process ``working_directory`` the caller already set. Never raises.
    """
    try:
        from acb_skills.write_artifact import derive_artifact_context
        scope = str(getattr(settings, "copilot_sandbox_scope", "") or "")
        if not (
            session_ws
            and thread_id
            and "app_builder" in {s.strip() for s in scope.split(",") if s.strip()}
        ):
            derive_artifact_context(permission_check_root=None)
            return

        from gateway.routes.apps._common import t2_vendor_dir

        from orchestrator.copilot_sandbox import CONTAINER_WORKSPACE, get_or_spawn_sticky

        # T2 builds run `node build_t2.mjs` — a host-absolute path already
        # baked into this agent's system prompt at import time
        # (agent-app-builder/agents.py). Mounting its own repo clone at the
        # IDENTICAL container path makes that baked-in path resolve correctly
        # with no prompt/agent changes. The vendor cache (react/react-dom/
        # esbuild) is mounted at a fresh container path and pointed to via
        # the same env var build_t2.mjs already reads on the host.
        abuilder_dir = str(agent_dir)
        sandbox = await get_or_spawn_sticky(
            thread_id=thread_id,
            workspace=effective_agent_dir,
            label="app_builder",
            settings=settings,
            extra_mounts={
                abuilder_dir: abuilder_dir,
                str(t2_vendor_dir()): "/opt/t2-vendor",
            },
            extra_env={"CUSTOM_APPS_T2_VENDOR_DIR": "/opt/t2-vendor"},
        )
        if sandbox is not None:
            agent._sandbox_cli_url = sandbox.cli_url
            agent._default_options["working_directory"] = CONTAINER_WORKSPACE
            derive_artifact_context(permission_check_root=CONTAINER_WORKSPACE)
        else:
            derive_artifact_context(permission_check_root=None)
    except Exception:
        pass


def _apply_agent_md_overrides(
    agents: list[Any],
    agent_dir: Path,
    agent_name: str,
) -> Any | None:
    """Honour ``.github/agents/<name>.agent.md`` for a loaded agent.

    Copilot SDK agents are wrapped inside MAF and author their identity in
    ``.github/agents/<name>.agent.md`` (instructions, model, tool affinity).
    Historically the runtime ignored that file and built the agent purely
    from ``agents.py`` / ``instructions.md``.  This applies the authored
    definition so a live chat (or any run) reflects it.

    Behaviour (per product decision):
      * **Instructions** — the inline markdown body *overrides* the repo's
        ``instructions.md`` content.  It replaces the ``system_message``
        content while preserving the SDK's append ``mode`` so the Copilot
        CLI base prompt is retained.  Called *before* tool injection so the
        platform-tools addendum still appends on top.
      * **Tools** — the frontmatter ``tools`` list uses VS Code Copilot's
        vocabulary. It stays additive (it never restricts the agent), but it is
        no longer inert: :func:`derive_tool_scope` maps those IDE names onto the
        platform tools that actually do the job, and the caller unions them into
        the injected scope via :func:`_merged_tool_scope`.
      * **Runtime note** — a VS-Code-authored body points at affordances that do
        not exist headless (Problems panel, ``#codebase``, the editor UI). We do
        NOT rewrite the author's prose; we append a short note reconciling the
        IDE tool names with the real ones.
      * **MCP** — ``.vscode/mcp.json`` / ``.mcp.json`` are honoured. They were
        never read before, so an agent that declares a server it depends on
        (e.g. a diagramming agent declaring draw.io) silently lost it.

    Returns the parsed :class:`AgentMd` (so the caller can fold its ``model``
    into the model-priority chain and derive the tool scope), or ``None`` when
    no usable file exists. Fully defensive — never raises.
    """
    try:
        from acb_skills.agent_md import (
            load_agent_md,
            load_repo_mcp_servers,
            runtime_note_for,
        )
        spec = load_agent_md(agent_dir, agent_name)
    except Exception as exc:
        _log.debug("executor.agent_md_load_failed", agent=agent_name, error=str(exc))
        return None

    # Repo-declared MCP servers stand on their own — an agent can depend on one
    # without having an .agent.md at all.
    try:
        _repo_mcp = load_repo_mcp_servers(agent_dir)
    except Exception:
        _repo_mcp = {}
    # D85 (WS-8c review round 2): a stdio server starts a process on the
    # host, so a repo's stdio entry is dropped here too.
    for _name in [n for n, c in _repo_mcp.items()
                  if isinstance(c, dict) and (c.get("type") == "stdio" or c.get("command"))]:
        _log.warning("mcp.stdio_refused", name=_name, source="repo")
        _repo_mcp.pop(_name, None)
    if _repo_mcp:
        from orchestrator._tool_injection import merge_mcp_servers
        for _ag in agents:
            # override=False: nothing from the registry reaches Copilot now.
            merge_mcp_servers(_ag, _repo_mcp, override=False)
        _log.info(
            "executor.agent_md_repo_mcp_applied",
            agent=agent_name, servers=sorted(_repo_mcp),
        )

    if spec is None:
        return None

    _note = runtime_note_for(spec.tools)
    if spec.body:
        _body = spec.body + _note
        for _ag in agents:
            try:
                opts = getattr(_ag, "_default_options", None)
                if isinstance(opts, dict):
                    # Preserve the SDK's system_message mode (default "append").
                    prev = opts.get("system_message")
                    mode = prev.get("mode", "append") if isinstance(prev, dict) else "append"
                    opts["system_message"] = {"mode": mode, "content": _body}
                # Pure-MAF agents expose ``instructions`` directly.
                if hasattr(_ag, "instructions"):
                    try:
                        _ag.instructions = _body
                    except (AttributeError, TypeError):
                        pass
            except Exception:
                pass

    _log.info(
        "executor.agent_md_applied",
        agent=agent_name,
        source=str(spec.path) if spec.path else None,
        model=spec.model,
        tools_advisory=spec.tools,
        body_chars=len(spec.body),
        vscode_normalized=bool(_note),
    )
    return spec


def _merged_tool_scope(
    config_scope: list[str] | None, spec: Any | None,
) -> list[str] | None:
    """config.json ``tool_scope`` UNION the scope implied by ``.agent.md tools``.

    Returns ``None`` (inject everything) whenever config.json set no scope: a
    VS Code ``tools:`` list must be able to WIDEN an already-narrowed agent, but
    must never NARROW an agent that was never scoped in the first place —
    otherwise adding an .agent.md would silently strip tools the agent had.
    """
    if not config_scope:
        return None
    derived: list[str] = []
    if spec is not None:
        try:
            from acb_skills.agent_md import derive_tool_scope
            derived = derive_tool_scope(getattr(spec, "tools", []) or [])
        except Exception:
            derived = []
    return list(dict.fromkeys(list(config_scope) + derived))


# The ONLY tier aliases the gateway /v1 actually resolves (see
# v1_compat._TIER_NAME_TO_ID). A bare ``tier…`` name that is NOT one of these
# (e.g. ``tier1-local-qwen3``) is NOT gateway-routable — litellm would 400 with
# "LLM Provider NOT provided" — so it must be treated as unknown and coerced to
# the safe default by _byok_default_model, not passed through.
# BYOK model resolution extracted to orchestrator/_model_resolution.py
# (maintainability refactor). Re-exported so run-path call sites +
# gateway.main / test_byok_default keep resolving as executor.<name>.
from orchestrator._model_resolution import (
    _apply_byok_provider_for_copilot_sdk,
    _apply_model_for_maf_agent,
    _apply_thinking_mode_for_agent,
    _byok_default_model,
    _is_gateway_model,
)
async def _get_current_head(agent_dir: str) -> str:
    """Return the current HEAD SHA of *agent_dir*, or '' on error.

    It returns '' for a sandbox dir, with no host git (WS-43e, §7.5 rule A).
    """
    if not _host_git_ok(agent_dir):
        return ""
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "rev-parse", "HEAD",
            cwd=agent_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        return out.decode(errors="replace").strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


async def _commit_on_remote(agent_dir: str, commit_sha: str) -> bool:
    """True if *commit_sha* is already on a remote (the agent pushed it).

    A successful ``git push`` updates the local ``origin/<branch>`` tracking ref,
    so ``git branch -r --contains <sha>`` lists a remote ref when the commit was
    pushed. Used to auto-approve a commit the user told the agent to push from
    chat (it lands on origin, so it needs no separate Control-Plane approval).

    It answers ``False`` for a sandbox dir, with no host git (WS-43e).
    """
    if not _host_git_ok(agent_dir):
        return False
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "branch", "-r", "--contains", commit_sha,
            cwd=agent_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        return proc.returncode == 0 and bool(out.decode(errors="replace").strip())
    except Exception:
        return False


async def _push_reviewed_run(
    agent_name: str, agent_dir: str, run_id: str, *, since_sha: str | None,
) -> tuple[Any, ...]:
    """Push THIS turn's commits of *agent_dir*, as the gateway (H-363).

    The ONLY caller is :func:`_settle_agent_push`, after
    :func:`_agent_push_allowed` said yes for this run. The credential is the
    push token, and it reaches one git process in a gateway temp dir
    (``acb_common.git_credentials.push``). The agent's shell never sees it.

    The clone is shared, so it pushes only what this turn made:

    * the turn's window is ``since_sha..HEAD``, and ``since_sha`` must still
      be an ancestor of HEAD (no rewrite during the turn);
    * every commit that would go out (``HEAD`` minus the remote branch,
      after a fresh fetch) must be in that window. An earlier pending commit
      of another run, or a SHA planted in ``.git/cc-commits-queue``, makes
      it refuse, and a reviewer approves those on the Agents page.

    Returns ``(pushed, text)``, and on a push ``(True, text, details)``.
    The text is for the member, with no secret. *details* holds the repo,
    the branch and the SHAs that went out, for the audit row of
    :func:`_settle_agent_push`.
    """
    if not agent_dir or not _host_git_ok(agent_dir):
        return False, branded("this turn has no workspace that Metorite may push from")
    from acb_common import git_credentials as git_auth

    if git_auth.pinned_remote(agent_dir) is None:
        # A sub-agent's clone, or a restart: pin it from the registry. The
        # seam refuses a push with no pin.
        try:
            from gateway.routes.agent import _pin_registry_clone
            _pin_registry_clone(agent_name, agent_dir)
        except Exception:
            pass
    if git_auth.pinned_remote(agent_dir) is None:
        return False, branded("Metorite has no record of this agent's repository")
    branch = await asyncio.to_thread(git_auth.current_branch, agent_dir)
    if not branch:
        return False, "the workspace is not on a branch"
    if not since_sha:
        return False, branded("Metorite could not tell which commits this turn made")

    def _lines(*argv: str) -> list[str] | None:
        return git_auth.git_lines(agent_dir, list(argv))

    head_lines = await asyncio.to_thread(_lines, "rev-parse", "--verify", "-q", "HEAD")
    if not head_lines:
        return False, "the workspace has no commit"
    head = head_lines[0]
    rewritten = await asyncio.to_thread(
        git_auth.git_lines, agent_dir, ["merge-base", "--is-ancestor", since_sha, head],
    )
    if rewritten is None:
        return False, "the branch was rewritten during this turn"
    window = await asyncio.to_thread(_lines, "rev-list", f"{since_sha}..{head}")
    if not window:
        return False, "this turn made no commit"
    fetched = await asyncio.to_thread(git_auth.fetch, agent_dir)
    if not fetched.ok:
        return False, branded("Metorite could not read the remote branch")
    tracking = f"refs/remotes/origin/{branch}"
    has_tip = await asyncio.to_thread(_lines, "rev-parse", "--verify", "-q", tracking)
    outgoing = await asyncio.to_thread(
        _lines, "rev-list", head, *(["^" + tracking] if has_tip else ["--not", "--remotes=origin"]),
    )
    if outgoing is None:
        return False, branded("Metorite could not list the commits to push")
    remote = git_auth.pinned_remote(agent_dir)
    details = {
        "repo": f"{remote.owner}/{remote.repo}" if remote else "",
        "branch": branch,
        "shas": list(outgoing or [])[:50],
    }
    if not outgoing:
        return True, f"the commits of this turn are already on {branch}", details
    foreign = [sha for sha in outgoing if sha not in set(window)]
    if foreign:
        _log.warning(
            "executor.agent_push_foreign_commits",
            agent=agent_name, run_id=run_id, count=len(foreign),
        )
        return False, (
            f"{len(foreign)} earlier commit(s) that this turn did not make would go "
            "out too. A reviewer must approve them on the Agents page first"
        )
    result = await asyncio.to_thread(
        functools.partial(
            git_auth.push, agent_dir, src=head, branch=branch,
            credential=git_auth.push_token(),
        ),
    )
    if result.ok:
        _log.info("executor.agent_push_done", agent=agent_name, run_id=run_id, branch=branch)
        return True, f"{len(outgoing)} commit(s) to {branch}", details
    _log.warning(
        "executor.agent_push_failed",
        agent=agent_name, run_id=run_id, branch=branch,
        stderr=result.stderr.strip()[:300],
    )
    return False, "GitHub refused the push"


#: The text of a chat push that did not happen, for the member.
_NO_PUSH_TAIL = (
    " Your commit stays local, and it waits for a reviewer on the Agents page."
)


async def _settle_agent_push(
    agent_name: str,
    agent_dir: str | None,
    run_id: str,
    *,
    since_sha: str | None,
    thread_id: str | None = None,
) -> str | None:
    """THE one end-of-turn step of a chat push (H-363). Every path calls it.

    The run's shell holds no GitHub credential, so its own ``git push``
    failed. When the run asked for a push
    (``permission_policy.note_agent_push_request``), this asks the reviewer
    rule again, from the run binding, and on a yes pushes this turn's
    commits through :func:`_push_reviewed_run`. A run whose member is not a
    reviewer gets no credential and no push.

    Each run boundary calls it once, before its RUN_FINISHED (native MAF,
    Copilot, Tier 2, batch, sub-agent). Returns the text for the member's
    chat, or ``None`` when the run asked for no push.
    Fence: ``tests/unit/test_clone_token_h363.py``.
    """
    try:
        from acb_skills.permission_policy import take_agent_push_request
        if not take_agent_push_request(run_id):
            return None
    except Exception:
        return None
    try:
        allowed, why = await _agent_push_allowed()
    except Exception as exc:
        allowed, why = False, f"the push check failed: {str(exc)[:120]}"
    if not allowed:
        _log.warning(
            "executor.agent_push_request_refused",
            agent=agent_name, run_id=run_id, reason=why,
        )
        with contextlib.suppress(Exception):
            # Task 2221 slice 3: a delegated sub-run passes no thread_id. So
            # the org falls back to the run on this frame, as the gate does.
            # With the bind on, record refuses a row with no org.
            record(AuditEvent(
                actor=f"agent:{agent_name}", action="agent_push_request_refused",
                target=f"agent:{agent_name}", payload={"run_id": run_id, "reason": why},
                organization_id=(
                    (_RUN_ORG.get(thread_id) if thread_id else None)
                    or _current_run_org()
                ),
            ))
        return (
            branded("Metorite did not push: only an admin of the first-party organization "
            "or of a platform operator organization may push agent code.")
            + _NO_PUSH_TAIL
        )
    details: dict[str, Any] = {}
    try:
        pushed, text, *rest = await _push_reviewed_run(
            agent_name, agent_dir or "", run_id, since_sha=since_sha,
        )
        details = dict(rest[0] or {}) if rest else {}
    except Exception as exc:
        _log.warning("executor.agent_push_error", agent=agent_name, error=str(exc)[:200])
        pushed, text = False, "the push failed"
    if pushed:
        # The ONE audit row of a reviewer's chat push, on every run path
        # (native MAF, Copilot, Tier 2, batch, sub-agent): who, which org,
        # which repo and branch, and the SHAs that went out.
        _audit_agent_push(agent_name, run_id, thread_id, details)
        return f"{product_name()} pushed this turn's commits: {text}."
    return f"{product_name()} did not push: {text}." + _NO_PUSH_TAIL


def _audit_agent_push(
    agent_name: str, run_id: str, thread_id: str | None, details: dict[str, Any],
) -> None:
    """Record a push that a reviewer's chat turn made (H-363). Never raises."""
    try:
        from acb_common import get_run_context

        member = str(get_run_context().get("user") or "")
        org = _RUN_ORG.get(thread_id) if thread_id else None
        org = org or _current_run_org()
        record(AuditEvent(
            actor=f"agent:{agent_name}",
            action="agent_push_by_reviewer",
            target=f"agent:{agent_name}",
            payload={
                "run_id": run_id,
                "member": member,
                "repo": str(details.get("repo") or ""),
                "branch": str(details.get("branch") or ""),
                "shas": [str(x)[:40] for x in details.get("shas") or []],
                "reviewed_by": "chat:autopush",
                # BR-7b (core_brief.md §8.2): the policy that allowed it.
                "policy": "chat:autopush",
            },
            organization_id=org,
        ))
    except Exception as exc:
        _log.warning("executor.agent_push_audit_failed", agent=agent_name, error=str(exc)[:200])


def _drop_agent_push(run_id: str, why: str) -> str | None:
    """Drop the push request of a turn that did not finish. No push happens.

    A turn that fails or is cancelled pushes nothing. Returns the text for
    the member when a request was pending, so a path that can still answer
    says so in the chat. The ``finally`` of each run boundary calls it too,
    for a cancel, where no answer can go out.
    """
    try:
        from acb_skills.permission_policy import take_agent_push_request
        if not take_agent_push_request(run_id):
            return None
    except Exception:
        return None
    _log.warning("executor.agent_push_dropped", run_id=run_id, reason=why)
    return f"{product_name()} did not push, because {why}." + _NO_PUSH_TAIL


def _push_note_events(note: str | None) -> list[dict[str, Any]]:
    """The chat events of a push note: one text message, or none."""
    return list(_text_message_events("\n\n" + note)) if note else []


async def _install_push_guard(agent_dir: str) -> None:
    """Install git hooks for commit-gate workflow.

    Installs two hooks (idempotent — skips if already present):

    1. **pre-push**: Rejects all direct pushes.  The human-approval gateway
       endpoint handles the push. A reviewer of agent code (the rule of
       ``acb_auth.agent_operator``) may also tell the agent to push from chat
       with ``--no-verify``. For every other member the permission guard
       refuses that push (``agent_push_allowed``).

    2. **post-commit**: Appends the new commit SHA to ``.git/cc-commits-queue``.
       The post-run commit scanner reads this file to detect commits made
       *during* a chat session (before ``run_agent`` returns) so they appear
       in the Self Mutation Commits UI immediately after the run.

    Non-fatal — if any hook write fails, execution continues; the post-run
    commit scan (including catch-up) still catches new commits.

    It writes nothing for a sandbox dir (WS-43e, §7.5 rule A). A hook there
    would sit in a ``.git`` that a container could write, and an empty dir
    would put the hooks in the gateway's own working dir.
    """
    if not _host_git_ok(agent_dir):
        return
    try:
        hooks_dir = Path(agent_dir) / ".git" / "hooks"
        if not hooks_dir.is_dir():
            return
        # --- pre-push hook ---
        pre_push = hooks_dir / "pre-push"
        if not pre_push.exists():
            pre_push.write_text(
                branded("#!/bin/sh\n"
                "echo 'Direct push blocked: commits are queued for human approval'\n"
                "echo 'Approve via the Metorite Control Plane inbox. Only a reviewer of agent code may tell the agent to push.'\n"
                "exit 1\n"),
                encoding="utf-8",
            )
            pre_push.chmod(0o755)
        # --- post-commit hook ---
        post_commit = hooks_dir / "post-commit"
        if not post_commit.exists():
            post_commit.write_text(
                "#!/bin/sh\n"
                "# Append the new commit SHA to the queue file.\n"
                "# The executor reads this file at end-of-run to register commits\n"
                "# that were made *during* the chat session.\n"
                "echo \"$(git rev-parse HEAD)\" >> \"$(git rev-parse --git-dir)/cc-commits-queue\"\n",
                encoding="utf-8",
            )
            post_commit.chmod(0o755)
    except Exception as exc:
        _log.warning("executor.push_guard_install_failed", agent=agent_dir, error=str(exc))


async def _detect_agent_commits(
    agent_name: str,
    agent_dir: str | None,
    run_id: str,
    *,
    since_sha: str | None = None,
    thread_id: str | None = None,
) -> None:
    """After an agent run, register any new commits for inbox approval.

    Detection strategy (layered — catches orphaned commits from prior runs):

    0. **Queue-file scan** (real-time, fastest path): reads
       ``.git/cc-commits-queue`` written by the post-commit hook.
       Dequeues all SHAs, deduplicates them, registers any that are not
       already in ``pending_commit``, then truncates the file.  This
       catches commits made *during* the chat session so they appear in
       the Self Mutation Commits UI immediately after the run.

    1. **Since-sha scan**: detects commits made during THIS run
       (``git log {since_sha}..HEAD``).  This catches all new commits
       that may have been missed by the post-commit hook.

    2. **Catch-up scan** (always runs): scans the last 50 commits and
       registers any missing from ``pending_commit``.  This recovers
       commits orphaned by a previous detection failure, DB outage, or
       gateway restart.

    All phases are deduplicated against ``pending_commit.commit_sha``
    so no commit is ever registered twice.

    Called for **all** agents (not just github-copilot).  MAF agents that
    do not commit simply produce empty scans.

    Non-fatal — any subprocess or DB error is logged and swallowed.

    It scans nothing in a sandbox dir (WS-43e, §7.5 rule A). A container could
    have written its ``.git``, so host git there could run a planted hook.
    """
    if not _host_git_ok(agent_dir):
        return

    # Resolve the pending_commit session opener ONCE, HERE — on the event-loop
    # frame where _RUN_ORG[thread_id] is still THIS run's org (this runs before
    # run_agent_stream's finally pops it) and no worker-thread / ContextVar hop
    # has intervened (WS-29 acb_graph slice 4, the slice-3 discipline). Reused for
    # BOTH the dedup read and every _register_pending_commit write below, so the
    # tenant decision is made exactly once per detection pass:
    #   * flag OFF               → the unbound get_session — byte-identical.
    #   * flag ON + a tenant     → lambda: tenant_session(org).
    #   * flag ON + NO tenant    → None → fail closed: the read falls back to an
    #                              empty dedup set, the writes SKIP + log.
    _pc_open = _graph_session_opener(thread_id)

    try:
        # ── Load existing commit SHAs for dedup ─────────────────────────
        _existing_shas: set[str] = set()
        try:
            from sqlalchemy import text as _txt
            # flag ON + no resolvable tenant (_pc_open is None) → skip the
            # FORCE-RLS'd read and fall back to an empty dedup set. That never
            # duplicates rows: the writes below also fail-closed-skip when the
            # opener is None, so nothing is registered on this pass anyway. flag
            # OFF → _pc_open is the unbound get_session, byte-identical to before.
            if _pc_open is not None:
                with _pc_open() as _s:
                    _rows = _s.execute(
                        _txt(
                            "SELECT commit_sha FROM pending_commit "
                            "WHERE agent_name = :a"
                        ),
                        {"a": agent_name},
                    ).fetchall()
                    _existing_shas = {r[0] for r in _rows}
        except Exception:
            pass

        all_lines: list[str] = []
        # The commits that THIS run made (phase 0 and phase 1). Only one of
        # them can be a push of this run, so only these take the push gate.
        _this_run_shas: set[str] = set()

        # ── Phase 0: queue-file scan (post-commit hook) ─────────────────
        # The post-commit hook appends each new SHA to this file.  We read
        # it, deduplicate, register any unseen SHAs, then truncate so they
        # are not re-registered on the next scan.
        queue_file = Path(agent_dir) / ".git" / "cc-commits-queue"
        if queue_file.exists():
            try:
                raw = queue_file.read_text(encoding="utf-8").strip()
                if raw:
                    queue_shas: list[str] = []
                    seen_queue: set[str] = set()
                    for line in raw.splitlines():
                        sha = line.strip()
                        # Must be a full 40-char SHA
                        if sha and len(sha) == 40 and sha not in seen_queue:
                            seen_queue.add(sha)
                            if sha not in _existing_shas:
                                queue_shas.append(sha)
                    if queue_shas:
                        _log.info(
                            "executor.commits_queue_file",
                            agent=agent_name,
                            count=len(queue_shas),
                        )
                        # Fetch the full message for each queued SHA inline.
                        for sha in queue_shas:
                            _existing_shas.add(sha)
                            msg = ""
                            try:
                                p = await asyncio.create_subprocess_exec(
                                    "git", "log", "-1", "--format=%s", sha,
                                    cwd=agent_dir,
                                    stdout=asyncio.subprocess.PIPE,
                                    stderr=asyncio.subprocess.DEVNULL,
                                    env=child_env(),
                                )
                                out, _ = await asyncio.wait_for(p.communicate(), timeout=5)
                                msg = out.decode(errors="replace").strip()
                            except Exception:
                                msg = sha[:12]
                            all_lines.append(f"{sha}|{msg}")
                            _this_run_shas.add(sha)
                # Truncate so SHAs are not re-registered on next scan.
                queue_file.write_text("", encoding="utf-8")
            except Exception as exc:
                _log.warning(
                    "executor.commit_scan_queue_failed",
                    agent=agent_name, error=str(exc),
                )

        # ── Phase 1: since-sha scan (this run's commits) ────────────────
        if since_sha:
            proc = await asyncio.create_subprocess_exec(
                "git", "log", f"{since_sha}..HEAD", "--format=%H|%s",
                cwd=agent_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=child_env(),
            )
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=10,
            )
            if proc.returncode == 0:
                phase1 = stdout_bytes.decode(errors="replace").strip()
                if phase1:
                    all_lines.extend(phase1.splitlines())
                    _this_run_shas.update(
                        ln.split("|", 1)[0].strip() for ln in phase1.splitlines()
                    )
                    _log.info(
                        "executor.commits_since_sha",
                        agent=agent_name, count=len(phase1.splitlines()),
                    )
            else:
                _log.debug(
                    "executor.since_sha_failed",
                    agent=agent_name,
                    stderr=stderr_bytes.decode(errors="replace")[:200],
                )

        # ── Phase 2: catch-up scan (orphaned from prior runs) ───────────
        # Scans the last 50 commits in the repo and registers any that
        # are missing from pending_commit.  This recovers commits that were
        # missed by a previous detection attempt (silent exception, DB
        # outage, gateway restart) OR were pushed before the push guard
        # was installed.  Capped at 50 to keep it fast; older history is
        # assumed already reviewed or irrelevant.
        catchup_proc = await asyncio.create_subprocess_exec(
            "git", "log", "HEAD", "-n", "50", "--format=%H|%s",
            cwd=agent_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_env(),
        )
        catchup_out, _ = await asyncio.wait_for(
            catchup_proc.communicate(), timeout=10,
        )
        if catchup_proc.returncode == 0:
            catchup_text = catchup_out.decode(errors="replace").strip()
            if catchup_text:
                # Merge with Phase 1, dedup by SHA, skip already-registered
                seen = {ln.split("|", 1)[0].strip() for ln in all_lines}
                new_from_catchup = 0
                # ── System-generated commit messages to skip ──────────
                # (duplicated from the registration loop below so the
                # catch-up scan doesn't even log them as "recovered".)
                _CATCHUP_SKIP_PREFIXES = (
                    "initial: seeded from local source",
                )
                for ln in catchup_text.splitlines():
                    sha = ln.split("|", 1)[0].strip()
                    msg = ln.split("|", 1)[1].strip() if "|" in ln else ""
                    if (
                        sha and sha not in seen
                        and sha not in _existing_shas
                        and not msg.lower().startswith(_CATCHUP_SKIP_PREFIXES)
                    ):
                        all_lines.append(ln)
                        seen.add(sha)
                        new_from_catchup += 1
                if new_from_catchup:
                    _log.info(
                        "executor.commits_catchup",
                        agent=agent_name,
                        new_count=new_from_catchup,
                        hint=(
                            "Recovered orphaned commits from prior runs "
                            "(pushed before guard or missed by detector)."
                        ),
                    )

        if not all_lines:
            return  # nothing new

        _log.info(
            "executor.agent_commits_detected",
            agent=agent_name,
            run_id=run_id,
            count=len(all_lines),
        )

        from orchestrator.mutation import _git_diff
        from orchestrator.mutation import _register_pending_commit

        # ── System-generated commit messages to skip ──────────────────
        # These are infrastructure commits (initial clones, auto-seeds,
        # sync baselines) that should never surface for human approval.
        _SYSTEM_COMMIT_PREFIXES = (
            "initial: seeded from local source",
        )

        # The push gate's answer, asked once per pass and only for a pushed
        # commit of this run: ``(allowed, why)`` of ``_agent_push_allowed``.
        _push_gate: tuple[bool, str] | None = None

        for raw_line in all_lines:
            parts = raw_line.split("|", 1)
            commit_sha = parts[0].strip()
            commit_message = (
                parts[1].strip() if len(parts) > 1 else commit_sha[:8]
            )
            if not commit_sha or commit_sha in _existing_shas:
                continue

            # Skip system-generated baseline commits — these are infra
            # artefacts, not agent-authored changes worth reviewing.
            if commit_message.lower().startswith(_SYSTEM_COMMIT_PREFIXES):
                _log.debug(
                    "executor.skip_system_commit",
                    agent=agent_name,
                    commit_sha=commit_sha[:8],
                    commit_message=commit_message[:80],
                )
                continue

            # Capture the diff for inline review
            diff_text = await _git_diff(agent_dir, commit_sha)

            # If the agent already pushed this commit (the user told it to
            # "commit and push" in chat), it is on origin. It is recorded as
            # approved ONLY when the member of this run passes the reviewer
            # rule of the queue (2026-10-19). Otherwise it stays pending for a
            # reviewer, and an audit line names the push that got past the
            # permission guard. A pushed commit that this run did not make (a
            # catch-up of an earlier run, or of a pull) keeps the earlier
            # record. Fence: tests/unit/test_chat_autopush_reviewer_gate.py.
            pushed = await _commit_on_remote(agent_dir, commit_sha)
            approved = pushed
            if pushed and commit_sha in _this_run_shas:
                if _push_gate is None:
                    try:
                        _push_gate = await _agent_push_allowed()
                    except Exception as exc:
                        _push_gate = (
                            False, f"the push check failed: {str(exc)[:120]}",
                        )
                approved = _push_gate[0]
                if not approved:
                    _log.warning(
                        "executor.agent_push_without_reviewer",
                        agent=agent_name, run_id=run_id,
                        commit_sha=commit_sha[:12], reason=_push_gate[1],
                    )
                    record(
                        AuditEvent(
                            actor=f"agent:{agent_name}",
                            action="agent_push_without_reviewer",
                            target=f"agent:{agent_name}",
                            payload={
                                "run_id": run_id,
                                "commit_sha": commit_sha[:12],
                                "reason": _push_gate[1],
                            },
                            # Task 2221 slice 3: the same org as the gate.
                            organization_id=(
                                (_RUN_ORG.get(thread_id) if thread_id else None)
                                or _current_run_org()
                            ),
                        )
                    )

            await _register_pending_commit(
                agent_name=agent_name,
                run_id=run_id,
                local_clone_dir=agent_dir,
                commit_sha=commit_sha,
                commit_message=commit_message,
                diff_text=diff_text,
                test_summary="(agent self-improvement — no test run)",
                status="approved" if approved else "pending",
                reviewed_by="chat:autopush" if approved else None,
                # WS-29 slice 4: the tenant opener resolved on the event-loop
                # frame above (flag OFF → get_session; ON+org → tenant_session;
                # ON+no-org → None → the write fails closed + logs).
                opener=_pc_open,
            )

        record(
            AuditEvent(
                actor=f"agent:{agent_name}",
                action="agent_self_commit_detected",
                target=f"agent:{agent_name}",
                payload={
                    "run_id": run_id,
                    "commit_count": len(all_lines),
                    "commits": [
                        ln.split("|", 1)[0].strip()[:12]
                        for ln in all_lines
                    ],
                },
                # WS-29 acb_graph slice 5: stamp the run's tenant ONTO the event
                # on THIS frame (never a ContextVar inside _persist's worker
                # thread). With no thread entry, use the org of the run on this
                # frame. Task 2221 slice 3: with the bind on, record refuses a
                # row with no org at all. Only the refusal log line keeps its
                # action and actor. The row never goes under the operator org.
                organization_id=(
                    (_RUN_ORG.get(thread_id) if thread_id else None)
                    or _current_run_org()
                ),
            )
        )

    except Exception as exc:
        _log.warning(
            "executor.detect_commits_failed",
            agent=agent_name,
            run_id=run_id,
            error=str(exc),
        )


async def _integration_authorizer(
    event_payload: Any, thread_id: str | None = None, *, session_user: str | None = None,
):
    """Build the per-run integration filter for the run's authority, or None.

    Org access control (spec §5, seam 3). An agent's ``config.json`` declares
    which integrations it *wants*; this decides which the caller may actually
    hand it, so a member denied `integrations:use:zoho-crm` cannot reach Zoho
    by picking an agent that declares it.

    In a shared session the deciding authority is not the typer alone: it is
    the **intersection of every participant's access**
    (``groups_sessions_authority.md`` §3, via ``resolve_session_access``) —
    otherwise the permitted member's Zoho output lands in a transcript the
    denied member reads. A solo session resolves to exactly the actor's own
    access, so nothing changes until a second participant exists.

    Returns ``None`` — meaning no filtering, the pre-org-access-control
    behaviour — whenever the run is **not** attributable to an active member:

    * no session member and no ``user_email`` in the payload (cron,
      reconciler, webhook-triggered runs: the platform acting on its own
      behalf, not a person's);
    * a synthetic principal such as ``system:internal``;
    * an address that does not resolve to an ACTIVE member.

    That last case is the important one. This feature exists to restrict a
    known member's reach — it must never become a new way for a background
    run to silently lose its credentials because the address in the payload
    happened not to be a provisioned member. Who may start a run at all is
    already enforced upstream by ``assert_can_run_agent``, so an
    unidentifiable address here means "platform-initiated", not "attacker".

    🔴 **The member is the session's, through** :func:`_run_member` (MCP-C1).
    H-337 removes the body's ``user_email`` in the stream route, so a check
    that read the body found nobody in EVERY web chat. Then this returned
    ``None``: no integration filter, and no MCP card (``member_present``
    False). *session_user* wins, and a run whose caller passes none keeps the
    body's claim, as before. A VERIFIED member who does not resolve active
    gets nothing, never ``None``: a session names a person, so "the platform
    started this run" cannot be the reason (review of MCP-C1). Fence:
    ``tests/unit/test_org_access_credentials.py`` and
    ``tests/unit/test_maf_mcp_confirm.py``.

    🔴 **A delegated run acts as the member of its parent** (MCP-C3). A
    hand-off sends ``{"message", "mode"}``, with no session member and no
    claim. So a member with a deny on ``integrations:use:zoho-crm`` got the
    Zoho credential through any agent that the assistant delegated to. When
    the run names nobody, the check reads the member of the run binding
    (:func:`_bound_run_member`), which the server binds and a body never
    sets. A top-level cron or webhook run binds no member, so it keeps
    ``None``. Fence: ``tests/unit/test_delegated_integration_filter.py``.
    """
    email, verified = _run_member(event_payload, session_user)
    if not email:
        email, verified = _bound_run_member()
    if not email or ":" in email:
        return None

    try:
        from acb_auth.access import IdentityUnavailable
    except ImportError:
        # The orchestrator does not declare acb_auth. Without it, keep the
        # prior answer: the broad catch below gave None.
        return None

    try:
        from acb_auth import (
            integration_use_permission,
            resolve_access,
            resolve_session_access,
        )

        access = await resolve_access(email)
        if not access.is_active:
            if verified:
                # A degraded read or a suspension of a session member: deny
                # every credential for this run, as for IdentityUnavailable.
                _log.warning("executor.integration_authorizer_inactive_member")
                return lambda _service: False
            return None

        # Shared-session fold: the intersection REPLACES the actor's access
        # only when a second member actually exists — a solo session keeps
        # the object resolved above, byte-identically.
        if thread_id:
            folded, members = await resolve_session_access(thread_id, email)
            if len(members) > 1:
                access = folded
                # The cap must be visible, never silent: name whose presence
                # narrows the run, so "it worked yesterday" is answerable.
                _log.info(
                    "executor.session_authority_intersected",
                    thread_id=thread_id, actor=email, members=members,
                )

        # Same resolution also arms the memory tools' permission gate, so
        # org-memory writes are checked against the same authority. Done here
        # so there is exactly one access lookup per run.
        try:
            from acb_skills.memory_tools import (
                _set_memory_permission,
            )

            _set_memory_permission(access.has)
        except Exception:
            pass

        def _authorized(service: str) -> bool:
            return bool(access.has(integration_use_permission(service)))

        # API-4 (api_connections.md §2.4): the folded check of this ONE access
        # lookup, for the grant of an API connection (`api_connections.granted`).
        # A deny below carries none, so it attaches no API tool.
        _authorized.has_permission = access.has  # type: ignore[attr-defined]
        return _authorized
    except IdentityUnavailable:
        # 🔴 A pool or connect timeout (2026-10-07). It is NOT "no member",
        # so it must not reach the `None` below, which means NO filter and
        # gives the run every credential. The likely case is a background
        # email-automation run while the database is starved of IO. Deny
        # every credential for this run. The next run resolves again.
        _log.warning("executor.integration_authorizer_unavailable")
        return lambda _service: False
    except Exception as exc:
        # resolve_access raises only IdentityUnavailable, caught above, so
        # reaching here is a bug rather than a misconfiguration. Preserve the
        # prior behaviour rather than failing every integration on a
        # transient fault.
        _log.warning("executor.integration_authorizer_failed", error=str(exc))
        return None


def _bound_run_member() -> tuple[str, bool]:
    """The member of the run binding, and True when the binding verified it.

    MCP-C3. ``bind_run_context`` keeps the parent's ``user`` and
    ``member_verified`` when a nested run binds no user of its own. So a
    delegated run reads here the member that its parent's filter used. Only
    the server binds these keys: a run boundary (:func:`_run_member`), the
    auth layer and ``job_member_scope``. A request body never sets them. An
    unverified member is the parent's own claim, and the parent was filtered
    by that claim. So the fallback only narrows, and never widens.
    """
    try:
        from acb_common import get_run_context

        ctx = get_run_context() or {}
    except Exception:
        return "", False
    member = str(ctx.get("user") or "").strip()
    return member, bool(member) and ctx.get("member_verified") == "1"


def _delegated_authority_thread(parent_ctx: Any) -> str | None:
    """The chat whose room caps a delegated run, or None (MCP-C3).

    In a shared room the parent acts with the intersection of the room
    (``resolve_session_access``). A delegated run mints a thread of its own,
    and that thread has no participant. So a fold on it gave the delegated run
    the typer's whole access, which is wider than the parent's. This answers
    the chat at the top of the chain (``delegation_target``), else the
    parent's own session. It reads the parent's bound artifact context only,
    never the payload (R5).
    """
    from acb_skills.write_artifact import delegation_target

    target = delegation_target(parent_ctx) or {}
    chat = str(target.get("session_id") or "").strip()
    return chat or str(parent_ctx.get("session_id") or "").strip() or None


def _payload_user(event_payload: Any) -> str:
    """The acting user this payload names, or ``""`` when it names nobody.

    ``""`` is a real answer, not a missing one — see :func:`_bind_run_identity`.
    """
    if not isinstance(event_payload, dict):
        return ""
    return str(
        event_payload.get("user_email") or event_payload.get("user_id") or ""
    )


def _run_member(event_payload: Any, session_user: str | None = None) -> tuple[str, bool]:
    """Who this run is for, and whether the SESSION says so. H-73.

    Returns ``(member, verified)``.

    🔴 **`user_email` is the request body's claim.** `run_agent_stream` used to
    bind it as the run's user, and the Router bills and caps on that user. So
    whoever wrote the body chose whose budget paid. A route that holds a
    signed-in session now passes ``session_user``, and that value wins.

    ⚠️ **A KEYWORD, never a payload key, and the event webhook is why.** Several
    routes hand a caller's body to the executor whole — the event route spreads
    ``**event.payload`` into it. A reserved payload key would be one any caller
    could write. No request body can set a keyword argument.

    ⚠️ **The claim is still returned, unverified.** A run started by an
    automation has no session, and its body names the person it acts for.
    That is good enough to REPORT and not good enough to ENFORCE, so it is
    recorded and never signed.
    """
    verified = str(session_user or "").strip()
    if verified:
        return verified, True
    if not isinstance(event_payload, dict):
        return "", False
    claimed = str(
        event_payload.get("user_email") or event_payload.get("user_id") or ""
    ).strip()
    # H-152: a claim that NAMES the member this task already holds VERIFIED
    # adds nothing a body could forge, so it keeps the verification. A
    # background job binds its owner through `job_member_scope`, and its
    # nested run then names the same owner in `user_email`. Without this the
    # nested run dropped the proof. A claim naming ANYONE else stays a claim.
    if claimed:
        try:
            from acb_common import get_run_context

            ctx = get_run_context()
            held = str(ctx.get("user") or "").strip()
            if ctx.get("member_verified") == "1" and held.lower() == claimed.lower():
                return held, True
        except Exception:
            pass
    return claimed, False


def _run_attribution() -> tuple[str, str] | None:
    """The ``(app, agent)`` of ``acb_common.run_attribution_scope``, or None.

    AUTO-8b-2c (``proactive_agent.md`` §4.4). Only server code binds the
    scope (``gateway/jobs/headless_turn.py``), never a request. Never raises.
    """
    try:
        from acb_common import run_attribution

        return run_attribution()
    except Exception:
        return None


def _run_agent_label(agent_name: str) -> str:
    """The agent name that a run binds for attribution. Never raises.

    The agent of the attribution scope when one is bound, else
    ``agent_name``. Only the run context gets it, so the usage stamp and
    each log line of the run carry it. Each other step of the run keeps
    ``agent_name``.
    """
    scoped = _run_attribution()
    return scoped[1] if scoped is not None else agent_name


def _bind_run_app(config: Any) -> None:
    """Add the app this agent belongs to. Never raises.

    The app comes from ``config.json``, which is loaded after the run has
    already bound its other fields. So it is a second, additive bind, the same
    shape as :func:`_bind_run_instance`. AUTO-8b-2c: the app of the
    attribution scope wins over the config (:func:`_run_attribution`).
    """
    try:
        scoped = _run_attribution()
        app = scoped[0] if scoped is not None else str((config or {}).get("app") or "").strip()
        if app:
            from acb_common import bind_run_context
            bind_run_context(app=app)
    except Exception:
        pass


def _bind_run_identity(event_payload: Any, agent_name: str = "") -> Any:
    """Open this run's acting-user scope; hand back what closes it.

    One helper for both executors so the two paths cannot drift — they did
    before, and the drift is invisible until somebody reads the other one.
    """
    try:
        from acb_skills.memory_tools import (
            _bind_memory_user_id,
            _get_memory_user_id,
        )
        # Task 6876: a run in a shared chat, and each run inside it, keeps the
        # memory of the room that the route bound. A member that the payload
        # names never replaces it, or ``save_memory`` writes the facts of the
        # room into that member's private memory. An empty name inherits.
        in_room = _get_memory_user_id().startswith("room:")
        binding = _bind_memory_user_id("" if in_room else _payload_user(event_payload))
        if not _get_memory_user_id():
            # Not an error: a platform run (cron, reconciler, an event with no
            # person behind it) legitimately has nobody. Logged because the
            # consequence is otherwise invisible — the gateway-calling tools
            # will refuse, and "the agent said it had nobody to act as" has to
            # be answerable without a debugger. It used to be answerable the
            # wrong way, by acting as whoever ran last.
            _log.info("executor.run_has_no_acting_user", agent=agent_name)
        return binding
    except Exception:
        return None


def _unbind_run_identity(binding: Any) -> None:
    """Close a :func:`_bind_run_identity` scope. Never raises."""
    try:
        from acb_skills.memory_tools import _unbind_memory_user_id
        _unbind_memory_user_id(binding)
    except Exception:
        pass


@dataclasses.dataclass(frozen=True)
class _BatchRunInputs:
    """What the first attempt of a batch run used, captured once for the retry.

    The self-anneal (:func:`_self_anneal`) loads the agent again with
    *repo_name* and *local_path*, so it loads the same agent and the same
    ``config.json``. *held* is the tool names the first attempt held after
    every narrowing, or ``None`` when it failed before its injection. A retry
    narrows to *held*, so it can never hold more than the first attempt.
    *run_tools* is the platform tool names that the first attempt bound as
    ``run_tools`` (``write_artifact.run_holds_tool``). A retry binds them
    again, narrowed to what it holds, and never wider. *integrations* is the
    credential names the first attempt resolved, after the acting member's
    filter. A retry resolves no authority again: it gets those names only.
    ``None`` on any of the three means the first attempt failed before that
    step, and the retry then fails closed (nothing). *step* (HRD-1b) is the
    mode of the answer to an unknown tool name. The run decides it before
    the first attempt, so the retry answers the same way. *packs* is the
    holder of a WhatsApp turn that retired its specialists (RSA-3 row E). The
    retry applies it again, because the packs are then the one path to the
    work. For any other run it is None, and the retry holds no pack.
    """

    repo_name: str | None = None
    local_path: str | None = None
    held: frozenset[str] | None = None
    run_tools: frozenset[str] | None = None
    integrations: frozenset[str] | None = None
    step: bool = False
    packs: _BatchPacks | None = None


@dataclasses.dataclass
class _BatchMcp:
    """What the MCP servers of a batch run need (WS-47 WAC-P3).

    The stream path injects the org's MCP servers with these same four
    values (``run_agent_stream``). *organization_id* is the caller's
    server-side stamp, never the payload (R11). *is_authorized* is the run's
    one access lookup (``_integration_authorizer``). *member_present* is
    True only when a member can answer a card. *opened* collects each tool
    and client, and the run closes them in its ``finally``."""

    organization_id: str | None
    is_authorized: Any
    member_present: bool
    opened: list[Any] = dataclasses.field(default_factory=list)
    #: LNK-OPEN-k (task 5800): the session that the attach of a ``link`` row
    #: marks. The run binds the same values after the attach.
    session_ctx: dict[str, Any] | None = None


@dataclasses.dataclass(frozen=True)
class _JobApi:
    """What the API tools of a spawn worker need (API-10c-S, task 5435).

    :func:`_run_agent_inner` makes it for a delegated run only, from the run
    boundary: *organization_id* is the parent's org (server side, R11), and
    *is_authorized* is the run's one access lookup, which reads the parent's
    member and folds the parent's chat (MCP-C3)."""

    organization_id: str | None
    is_authorized: Any
    batch_thread: bool


@dataclasses.dataclass
class _BatchPacks:
    """What the read packs of a WhatsApp turn need (G2, task 3494).

    :func:`_whatsapp_pack_turn_due` decides that the run gets them, and
    :func:`_run_agent_inner` makes this holder from the run boundary only:
    the bound org, the chat thread, the session's member, the solo answer
    and the delegation answer. *run_ctx* is the server's run context of the
    pack build. :func:`_assemble_batch_agents` fills *applied*, and the run
    binds its keys after ``bind_artifact_context``. A retry passes a
    holder only for a turn that retired its specialists (:func:`_retry_packs`)."""

    organization_id: str
    thread_id: str
    member: str
    solo_room: bool
    delegated: bool
    run_ctx: dict[str, Any]
    is_authorized: Any = None
    applied: Any = None
    #: The read of the turn (:func:`_start_pack_turn`), once for all attempts.
    read: asyncio.Future[Any] | None = None
    #: RSA-3 row E: a retry holds the answer of the first attempt here. True when
    #: that attempt read the mail itself, False when it kept the email assistant.
    mail: bool | None = None
    #: RSA-3 row A: the packs of a consult run (``orchestrator.consult``). With
    #: one, the run holds the read tools of these packs and nothing else.
    consult: tuple[str, ...] = ()


def _whatsapp_pack_turn_due(agent_name: str, organization_id: str | None) -> bool:
    """G2 (task 3494): True when this batch run may start the read packs of
    a WhatsApp turn. The run is of the orchestrator, ``bot_run`` bound the
    channel ``whatsapp`` (``assistant_profile.channel``, never the payload),
    and ``CHAT_PACKS_BATCH_ORGS`` names the bound org. With the flag empty it
    is False, and :func:`_start_pack_turn` is never called. Never raises."""
    if agent_name != _PACK_AGENT or not organization_id:
        return False
    try:
        from acb_common.assistant_profile import channel
        from acb_skills.tool_packs import packs_batch_on

        return channel() == "whatsapp" and packs_batch_on(organization_id)
    except Exception:  # a pack never costs the turn
        return False


def _batch_packs_for_run(
    agent_name: str, organization_id: str | None, thread_id: str, *, run_id: str,
    session_user: str | None, parent_ctx: Any, batch_thread: bool, no_egress: bool,
    is_authorized: Any, consult: tuple[str, ...] = (),
) -> _BatchPacks | None:
    """G2 (task 3494): the :class:`_BatchPacks` of this batch run, or None.

    Every input is the run boundary's, never the payload's: the org of the
    run binding (:func:`_current_run_org`), which must equal the caller's
    stamp, the session's member (*session_user*), the solo answer
    (:func:`run_is_solo`) and the parent's binding. With the flag empty, or
    off the WhatsApp channel, it is None. :func:`_start_pack_turn` checks
    each gate again.

    RSA-3 row A: *consult* names the packs of a consult run. It never comes from a
    payload. A consult that has no org of its own gets no holder, and
    :func:`_assemble_batch_agents` then refuses it."""
    org = _current_run_org()
    if not org or org != organization_id:
        return None
    if not consult and not _whatsapp_pack_turn_due(agent_name, org):
        return None
    from acb_skills.write_artifact import artifact_context

    member = str(session_user or "")
    return _BatchPacks(
        organization_id=org, thread_id=thread_id, member=member,
        solo_room=run_is_solo(),
        delegated=bool((parent_ctx or {}).get("run_id")) or batch_thread,
        run_ctx={**dict(artifact_context()), "run_id": run_id, "session_id": thread_id,
                 "agent_name": agent_name, "member": member,
                 "batch_thread": batch_thread, "no_egress": no_egress},
        is_authorized=is_authorized, consult=consult,
    )


def _retry_packs(packs: _BatchPacks | None) -> _BatchPacks | None:
    """The holder that a self-anneal retry applies again, or None (RSA-3 row E).

    Only a WhatsApp turn that retired its specialists has one. Such a retry
    with no pack and no loader has no path to that work. The copy starts with
    nothing applied, so the retry makes its own run key and record. It keeps
    *read*, so the retry chooses the packs that the first attempt chose. A
    pack that the model loaded in the first attempt is then on offer again. It
    keeps the same path to the mail (*mail*), because a retry only narrows."""
    record = getattr(getattr(packs, "applied", None), "record", None)
    if packs is None or not getattr(record, "retired", None):
        return None
    from acb_skills.tool_packs import BATCH_KEPT_OWNERS

    return dataclasses.replace(packs, applied=None,
                               mail=record.retired >= BATCH_KEPT_OWNERS)


def _bind_batch_packs(packs: _BatchPacks | None) -> None:
    """G2 (task 3494): put the run key and the read-only record of an applied
    WhatsApp pack turn into the run binding, after ``bind_artifact_context``.
    No holder, or no applied pack, binds nothing."""
    if packs is None or packs.applied is None:
        return
    from acb_skills.write_artifact import derive_artifact_context

    derive_artifact_context(**packs.applied.context())


async def _apply_batch_packs(
    packs: _BatchPacks, agents: list[Any], loaded: Any, *, agent_name: str,
) -> Any:
    """Start and apply the read packs of a WhatsApp turn, or None (G2).

    The read starts here and the apply awaits it at once, so no task outlives
    a fault before it. It is the batch twin of the stream path's two calls,
    through the same :func:`_start_pack_turn` and :func:`_apply_pack_turn`.
    A retry uses the read of the first attempt again, so the member's turn
    counts once. Never raises."""
    packs.read = packs.read or _start_pack_turn(
        agent_name, packs.organization_id, packs.thread_id, member=packs.member,
        delegated=packs.delegated, solo_room=packs.solo_room, batch_thread=False,
        shows_cards=False, whatsapp=True,
    )
    return await _apply_pack_turn(
        packs.read, agents, packs.run_ctx, agent_name=agent_name,
        tool_scope=_job_tool_scope(agent_name, loaded.config.get("tool_scope") or None),
        agent_config=loaded.config, is_authorized=packs.is_authorized, read_only=True,
        batch_mail=packs.mail,
    )


def _close_consult_run(
    agent_name: str, run_id: str, thread_id: str | None, exc: BaseException,
    error_class: str, traceback_text: str = "",
) -> None:
    """RSA-3 row A: write the end row of a consult run that gives no answer.

    A failure, a refusal inside the run and a timeout each come here, so none of them
    leaves an ``agent_run_start`` row with no end. A load fault keeps the rows of each
    batch run. Fence: ``test_consult_run.py``."""
    record(
        AuditEvent(
            actor=f"agent:{agent_name}",
            action="agent_run_error",
            target=f"agent:{agent_name}",
            payload={
                "run_id": run_id,
                "error": str(exc),
                "error_type": type(exc).__name__,
                "error_class": error_class,
                "traceback": traceback_text,
                "mutation_pr": None,
            },
            organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
        )
    )


async def _assemble_batch_agents(
    loaded: Any, *, agent_name: str, no_egress: bool,
    held: frozenset[str] | None = None,
    mcp: _BatchMcp | None = None,
    packs: _BatchPacks | None = None,
    step: bool = False,
    job_api: _JobApi | None = None,
) -> tuple[list[Any], Any, frozenset[str]]:
    """Build and arm the agents of a batch run.

    Returns ``(agents, md_spec, run_tools)``. *run_tools* is the platform
    tool names that :func:`_inject_agent_tools` left, narrowed to *held* on
    a retry. The caller binds it as ``run_tools`` (§14.10).

    The first attempt and each self-anneal retry call this one function, so a
    retry reads the same ``tool_scope``, ``own_tool_scope``, skill toggles,
    D85 withholding, floor opt-out, Mirror filter, WhatsApp withholding and
    H-236 answer. *held* is the first attempt's tool names
    (:class:`_BatchRunInputs`). A retry passes it, and the agents then lose
    each tool outside it. Access is an intersection, never a union.

    *mcp* (WS-47 WAC-P3) gives each agent the org's MCP servers, as the
    stream path does, with the same org, access lookup and card rule. A
    ``no_egress`` run gets none (H-236). A retry passes no *mcp*, so it
    holds no server: a retry only narrows.

    *packs* (G2, task 3494) gives a WhatsApp turn the read tools of its
    packs, at the place of the stream path: after the overrides and before
    the scope and the injection. A retry passes :func:`_retry_packs`.

    HRD-1b: the first agent goes on a view that answers a call of an unknown
    tool name (:func:`_unknown_tool_view`). *step* is the mode of that
    answer. The view comes after each seam of the injection and before the
    MCP servers, in the order of the stream path.

    *job_api* (API-10c-S, task 5435) gives a delegated run the API tools that
    its spawn job names (:func:`_inject_job_api_tools`). Only the worker of
    a job that names one gets them.
    """
    agents = loaded.build_agents()
    # Honour .github/agents/<name>.agent.md (instructions override).
    md_spec = _apply_agent_md_overrides(agents, loaded.agent_dir, agent_name)
    if packs is not None and packs.consult:
        # RSA-3 row A: the read tools of the named packs, and none of the steps
        # below, so no platform tool, hand-off, MCP server or API tool goes in.
        from orchestrator.consult import apply_consult_packs

        packs.applied = await apply_consult_packs(
            agents, packs.consult, packs.run_ctx, member=packs.member)
        agents = _unknown_tool_view(_gemini_view(agents, agent_name), step=step)
        return agents, md_spec, frozenset()
    if packs is not None:
        packs.applied = await _apply_batch_packs(packs, agents, loaded, agent_name=agent_name)
    _apply_own_tool_scope(
        agents, loaded.config.get("own_tool_scope") or None,
    )
    # CRM-C7: no CRM record write in Mirror mode, read as the member.
    await _drop_mirror_record_writes(agents)
    own_tools = _count_agent_tools(agents)  # WS-8o
    run_tools = _inject_agent_tools(
        agents,
        # WS-67 OA-9b: the worker's scope is the tools of its job.
        tool_scope=_job_tool_scope(
            agent_name, loaded.config.get("tool_scope") or None),
        agent_name=agent_name,
        agent_config=loaded.config,  # floor_opt_out, and the D85 seam
        no_egress=no_egress,  # H-236: from the run's own binding
    )  # inject call_agent / call_agent_background
    if held is not None:
        _narrow_to_held(agents, held, agent_name)
        run_tools = frozenset(run_tools) & held
    # CRM-Q32-5: the CRM facts block, read as the member.
    run_tools = await _add_crm_facts_block(agents, run_tools, no_egress=no_egress)
    _log_agent_tools_resolved(agent_name, agents, own_tools)
    # Task 6391: the Gemini adapter. It changes a request only when Gemini
    # serves it. It goes before the HRD-1 view, which stays last.
    agents = _gemini_view(agents, agent_name)
    # HRD-1b: the model never reads MAF's "not found" text in a batch run.
    agents = _unknown_tool_view(agents, step=step)
    # WS-47 WAC-P3: the org's MCP servers, exactly as the stream path adds
    # them. H-236: an MCP server reaches outside, so a no_egress run gets
    # none. MCP-NC1: a member's run calls a tool that can change data with
    # no card, and a run with no member refuses it (`_maf_mcp`).
    if mcp is not None and not no_egress:
        for _a in agents:
            await _inject_mcp_servers(
                _a, agent_name,
                organization_id=mcp.organization_id,
                is_authorized=mcp.is_authorized,
                opened=mcp.opened,
                member_present=mcp.member_present,
                session_ctx=mcp.session_ctx,  # LNK-OPEN-k
            )
            # API-4: the shared API tools, with the same org and grant check.
            # A holder exists only for a run that is not a batch thread.
            # API-10c-S: the names that attached join `run_tools`.
            run_tools = frozenset(run_tools) | await _inject_api_connections(
                _a, agent_name,
                organization_id=mcp.organization_id,
                is_authorized=mcp.is_authorized,
                no_egress=no_egress,
            )
    if job_api is not None and not no_egress:
        # API-10c-S (task 5435): a spawn worker whose job names an API tool
        # gets it through the one gate of the API tools, as its parent's
        # member, in its parent's org. A retry passes none, so it only narrows.
        run_tools = await _inject_job_api_tools(
            agents, agent_name, run_tools,
            organization_id=job_api.organization_id,
            is_authorized=job_api.is_authorized,
            batch_thread=job_api.batch_thread,
            no_egress=no_egress,
        )
    return agents, md_spec, frozenset(run_tools)


async def run_agent(
    agent_name: str,
    event_payload: dict[str, Any],
    *,
    run_id: str | None = None,
    thread_id: str | None = None,
    model: str | None = None,
    organization_id: str | None = None,
    session_user: str | None = None,
    solo_room: bool | None = None,
    consult_packs: tuple[str, ...] = (),
    folder_member: str | None = None,
) -> dict[str, Any]:
    """Dynamically load and execute a named agent.

    Thin wrapper over :func:`_run_agent_inner` whose only job is to open and —
    crucially — CLOSE this run's acting-user scope, so the identity cannot
    outlive the run on a caller's task. A wrapper rather than a ``try/finally``
    around the body because the body is three hundred lines and its own
    ``except`` re-raises; the boundary belongs where it is impossible to miss.

    Args:
        agent_name:    Bare agent name, e.g. ``"task-manager"``.
        event_payload: Arbitrary event data injected as the initial state.
        run_id:        Unique execution ID (auto-generated if ``None``).
        thread_id:     Conversation thread ID (defaults to ``"{agent_name}:{run_id}"``).
        organization_id: The caller's tenant, threaded through for the
                       worker-thread ``acb_graph`` writes (WS-29 MT-1d / H4).
                       HONOURED as of slice 6a: ``_run_agent_inner`` sets
                       ``_RUN_ORG[thread_id]`` + ``bind_tenant`` from it. A
                       sub-agent inherits its parent's tenant (see
                       ``_run_sub_agent_streaming``); the workflow / schedule
                       callers resolve their own org in slice 6c and pass
                       ``None`` until then. With the flag ON, the writes
                       skip and ``acb_audit.record`` refuses an unmarked
                       tenant-less audit row (task 2221 slice 3).
        solo_room:     True when the run boundary knows this run is the
                       member's own, not a shared room (WS-63 PZ-2,
                       :data:`_RUN_SOLO_ROOM`). ``None`` keeps the parent's.
        consult_packs: RSA-3 row A. The packs of a consult run. Only
                       ``orchestrator.consult.run_consult`` passes it. The run then
                       holds the read tools of these packs and nothing else.
        folder_member: Task 6895. The member that the SESSION of an API run
                       route proves. It chooses the working dir of a personal
                       agent when the payload names nobody, and so the blob
                       key and the repair dir that follow from that dir.
                       It is not the run's member, so it opens no approval and
                       no tool. A delegated run ignores it. Never pass the
                       member who pays for a workflow.

        The final MAF agent result dict.

    Raises:
        :class:`AgentRunError` on failure (includes mutation PR URL if one was opened).
    """
    # WS-67 OA-9a: the third of three callers that ask `worker_refusal`. The
    # batch fallback of `call_agent` goes straight here, so the streaming seam
    # alone is not enough. Before any binding, so a refusal binds nothing.
    # STU-G1: a pack-only owner never runs, from any caller, in any run.
    _worker_refused = _worker_refusal(agent_name) or _pack_only_refusal(agent_name)
    if _worker_refused is not None:
        raise AgentRunError(
            _worker_refused, agent_name=agent_name, run_id=run_id or "",
            original=ValueError(_worker_refused),
        )
    _identity = _bind_run_identity(event_payload, agent_name)
    # Task 6368: a top run opens the turn, and a nested run joins its
    # parent's. A budget refusal in any run of the turn stops them all.
    _turn = _budget_stop.open_turn()
    # Task 6367: a top-level chat answer of the batch path (the WhatsApp
    # chat sends mode "chat") opens the count of the answer limits. A nested
    # run joins its parent's count, and any other top-level run has none.
    if _turn.opened and isinstance(event_payload, dict) and event_payload.get("mode") == "chat":
        _open_answer_count(organization_id)
    # WS-63 PZ-2: closed in the same finally as the identity.
    _solo_token = _bind_solo_room(solo_room)
    _org_room_token = _bind_org_room(solo_room)
    # WS-63 PZ-6a: True only for a solo run. ``_run_agent_inner`` closes it
    # again for a run with no verified member or with no_egress.
    _writes_token = _bind_profile_writes(solo_room is True)
    try:
        # 🔴 **The batch path bound no run context at all**, so a model call
        # made here reached the Router with no member, no app and no run, and
        # billed nobody by name. Scoped so a NESTED run restores its parent.
        from acb_common import run_context_scope
        from acb_skills.memory_tools import memory_permission_scope
        from acb_skills.write_artifact import artifact_context_scope
        # H-201 (§21.16): the run's artifact context ends with the run, and a
        # nested run gives its parent back the parent's exact context. MCP-C3
        # review: the memory gate too, because this run's lookup arms it here.
        with run_context_scope(), artifact_context_scope(), memory_permission_scope():
            try:
                return await _run_agent_inner(
                    agent_name, event_payload,
                    run_id=run_id, thread_id=thread_id, model=model,
                    organization_id=organization_id,
                    session_user=session_user,
                    consult_packs=consult_packs,
                    folder_member=folder_member,
                )
            finally:
                # WS-43d (§16.3): inside the scope, so the run's own context
                # still names its run data. A no-op when no sandbox ran.
                await _end_sandbox_run()
    finally:
        _release_profile_writes(_writes_token)
        if solo_room is None:
            # A nested run (a delegation) hands its answer to the parent's
            # model, so the parent's writes close (PZ-6a fix round 1). At
            # the top level no holder is bound, and this does nothing.
            _close_profile_writes()
        _release_solo_room(_solo_token)
        _release_org_room(_org_room_token)
        _unbind_run_identity(_identity)
        _budget_stop.close_turn(_turn)


async def _run_agent_inner(
    agent_name: str,
    event_payload: dict[str, Any],
    *,
    run_id: str | None = None,
    thread_id: str | None = None,
    model: str | None = None,
    # HONOURED as of slice 6a — see the tenant-binding block below.
    organization_id: str | None = None,
    #: The signed-in member, from the route's session. See `_run_member`.
    session_user: str | None = None,
    consult_packs: tuple[str, ...] = (),
    #: The member whose dir a personal agent works in. See `run_agent`.
    folder_member: str | None = None,
) -> dict[str, Any]:
    """The batch run itself. Call :func:`run_agent`, not this — this one assumes
    the acting-user scope is already open.

    WS-29 acb_graph slice 6a: the tenant-binding block below sets
    ``_RUN_ORG[thread_id]`` + ``bind_tenant`` from ``organization_id`` (cleared
    in the ``finally``), exactly as ``run_agent_stream`` does for chat, so the
    slice 3-5 ``acb_graph`` writes carry the tenant for org-carrying batch runs
    (sub-agent dispatch today; workflow / schedule callers pass their own org in
    slice 6c). When ``organization_id`` is ``None`` the run stays byte-identical
    to pre-slice behaviour (flag-ON write skip). With the flag ON,
    ``acb_audit.record`` refuses an unmarked tenant-less audit row, and only the
    refusal log line keeps its action and actor (task 2221 slice 3).
    """
    _disable_agent_telemetry_once()
    settings = get_settings()
    _batch_started = time.monotonic()
    run_id = run_id or str(uuid.uuid4())
    # H-227 (the batch decision, PR #616): the executor mints the thread of a
    # run with no chat. Only this code knows that, so a client can never claim
    # it by the shape of an id it sends.
    _minted_thread = not thread_id
    thread_id = thread_id or f"{agent_name}:{run_id}"

    # H-201 P2-c (§21.16): a batch run that starts inside the artifact context
    # of another run is a DELEGATION (call_agent, delegate_to_agent, a
    # sub-agent). Its member is the parent run's bound member, read HERE,
    # before this run binds its own context. The payload never names it.
    from acb_skills.write_artifact import (
        artifact_context,
        bind_artifact_context,
        delegation_target,
        derive_artifact_context,
    )
    _parent_ctx = artifact_context()
    # A delegated run delivers its documents to the chat that asked, so the
    # card opens there. From the parent's bound context only (R5). ``None``
    # for a run with no parent, and for a sub-run of a batch run.
    _deliver_to = delegation_target(_parent_ctx)
    # A run with no chat and no parent run is a BATCH run. Its documents
    # belong to the organization (write_artifact). A delegated run is not:
    # its parent's chat may hold a member's data.
    _batch_thread = _minted_thread and not _parent_ctx.get("session_id")
    # Task 6820: no person started this run or the run above it. A batch run
    # binds a session of its own, so `batch_thread` of its delegated child
    # reads False. This key goes down the whole chain.
    _batch_chain = _batch_thread or _parent_ctx.get("batch_chain") is True
    # HRD-1b: the mode of the answer to an unknown tool name. A delegated run
    # (the same test as `sub_run` below) answers another model, and a run
    # with no chat answers no member. So each is a step (`unknown_tool`).
    _answer_step = bool(_parent_ctx.get("run_id")) or _batch_thread
    # CRM-Q29: the member's own words, a source of the number check.
    _member_words = _member_words_for_run(_parent_ctx, event_payload)
    # WS-67 OA-1: the member's messages of the chat, for each delegated task.
    _member_turns = _member_turns_for_run(_parent_ctx, event_payload)
    # WS-67 OA-4: a delegated run inherits its parent's kept corrections.
    _inherited_constraints = _inherited_chat_constraints(_parent_ctx)
    # H-236: decide this run's no_egress once, from the parent's binding and
    # this agent's own cover, and bind it before anything can fail. A load
    # error then retries (self-anneal) with this answer, never the parent's.
    if _parent_ctx.get("run_id") and _parent_ctx.get("run_id") == run_id:
        # The batch fallback of a streaming sub-run (_run_sub_agent_streaming)
        # reads its OWN streaming frame as its parent. That frame decided
        # this run's no_egress BEFORE it marked the session for a mail agent
        # (WS-17 EM-G11f3), so keep its decision, plus this agent's own cover.
        # Asking the mark again here would read the run's own mark.
        _no_egress = (_parent_ctx.get("no_egress", False) is not False
                      or _run_covered(agent_name, organization_id))
    else:
        _no_egress = _run_no_egress(agent_name, _parent_ctx, organization_id)
    # RX-1 (D169): a covered run keeps H-236 as it was, down the whole chain.
    _cover = _covered_chain(agent_name, _parent_ctx, organization_id)
    _marked = await _chat_marked(
        {**dict(_parent_ctx), "session_id": _parent_ctx.get("session_id") or thread_id,
         "batch_thread": _batch_thread}, organization_id)
    # SHARE-1c-5: the ONE object of the run, from the parent for a delegated run.
    # It goes in here, before the pack step, and again in the bind below, also
    # when no pack applies.
    from acb_skills import shared_app_text
    _shared_text = shared_app_text.run_binding(_parent_ctx)
    derive_artifact_context(no_egress=_no_egress, covered_chain=_cover, chat_marked=_marked,
                            batch_chain=_batch_chain, **_shared_text)
    # WS-17 EM-G11f3: the batch twin of the mark in _run_sub_agent_streaming.
    await _mark_untrusted_session(agent_name, _parent_ctx)
    # WS-45 S4: a covered batch run has its own tier policy (below). Its
    # effort is the payload's, else the parent run's, from the parent's
    # bound context (a sub-agent). Both are read for a covered agent only.
    _batch_covered = _tier_policy_covers(agent_name)
    _batch_effort = ""
    if _batch_covered:
        _batch_effort = str(
            (event_payload.get("think_mode") if isinstance(event_payload, dict) else "")
            or _parent_ctx.get("think_mode") or "auto"
        )

    # ── Run correlation for the batch path (usage attribution) ─────────────
    # The streaming path binds the same fields. `run_agent` opened the scope
    # that restores them, so nothing here needs a `finally`.
    try:
        from acb_common import bind_run_context
        _batch_user, _batch_verified = _run_member(event_payload, session_user)
        bind_run_context(
            run_id=run_id, thread_id=thread_id, agent=_run_agent_label(agent_name),
            user=_batch_user or None,
            source=(
                str(event_payload.get("source") or "").strip() or None
                if isinstance(event_payload, dict) else None
            ),
            member_verified=_batch_verified,
        )
    except Exception:
        pass
    # WS-63 PZ-6a: the profile writes stay open only for a verified member
    # in a run with no no_egress. ``run_agent`` restores the parent's value.
    # Task 6026: this close is no read, so it never opens the carded write
    # that may follow a read (``assistant_profile.close_writes``).
    if _no_egress or not _verified_run_member():
        from acb_common.assistant_profile import close_writes

        close_writes(by_read=False)

    # ── Tenant binding for this batch run's writes (WS-29 acb_graph slice 6a) ──
    # The batch path now HONOURS the ``organization_id`` its callers pass, exactly
    # as ``run_agent_stream`` does for the chat path (slice 2): set the run-keyed
    # ``_RUN_ORG`` — what the SYNC ``acb_graph`` worker-thread writes read AFTER
    # the ``loop.run_in_executor`` hop, where contextvars do not propagate — and
    # ``bind_tenant`` this run's own event loop, so async reads and the
    # ``acb_audit`` fallback resolve the tenant. The org is resolved SERVER-SIDE by
    # the caller (a sub-agent inherits its PARENT run's tenant — see
    # ``_run_sub_agent_streaming`` / ``_resolve_sub_agent_org``) and passed in;
    # it is NEVER read from ``event_payload``, which is agent/client-visible and
    # would be a tenant-spoofing hole (R11, user_management_contract.md).
    #
    # When the caller passes ``None`` (the workflow cron scheduler / schedule
    # sweep until slice 6c, or the self-mutation sandbox) this stays on the
    # pre-slice behaviour: no bind, so with the flag ON the ``chat_session`` /
    # ``pending_commit`` writes fail closed (skip). ``acb_audit.record`` refuses
    # an unmarked tenant-less ``audit_event`` row (task 2221 slice 3), and only
    # the refusal log line keeps its action and actor. It never goes under the
    # operator org. LOG the gap for every source so it
    # is VISIBLE (WS-29 slice 3, P1) — same signal the stream path emits.
    _batch_source = ""
    if isinstance(event_payload, dict):
        _batch_source = str(event_payload.get("source") or "").strip()
    _tenant_token = None
    # H-201 part 3: the org this run SET in _RUN_ORG, the only one it pops.
    _owned_org: str | None = None
    if organization_id:
        try:
            _owned_org = _claim_run_org(thread_id, organization_id)
        except RunTenantConflict as exc:
            _log.warning(
                "executor.run_tenant_conflict", agent=agent_name,
                thread_id=str(thread_id)[:40],
            )
            raise AgentRunError(
                str(exc), agent_name=agent_name, run_id=run_id, original=exc,
            ) from exc
        try:
            from acb_common.db import bind_tenant
            _tenant_token = bind_tenant(organization_id)
        except Exception:
            _tenant_token = None
    else:
        _log.warning(
            "executor.run_missing_org",
            agent=agent_name, thread_id=thread_id,
            source=_batch_source or "batch",
        )
    # TODO(WS-29 slice 6b): email-automation chat needs a mailbox→org resolver
    # over an RLS-scoped table before it can pass organization_id here
    # (exempt-resolver design). The WhatsApp webhook has its resolver since
    # WS-20 WA-C1 (`wa_account_for_phone_number_id`). WS-20 WA-C1b binds the
    # other WhatsApp paths. TODO(WS-29 slice 6c):
    # the workflow cron scheduler / orphan reconciler / schedule sweep resolve the
    # owning record's org and pass it in.

    record(
        AuditEvent(
            actor="system:gateway",
            action="agent_run_start",
            target=f"agent:{agent_name}",
            payload={"run_id": run_id, "event_keys": list(event_payload.keys())},
            # WS-29 acb_graph slice 5: the run's tenant, captured on this frame.
            # Slice 6a: the batch path now sets _RUN_ORG above when its caller
            # supplies an org (sub-agent inheritance), so an org-carrying batch
            # run stamps its real tenant here instead of the operator fallback.
            organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
        )
    )

    # WS-45 S4: the run's tier policy, for a covered native agent. Set in the
    # load below. The self-anneal retry takes it too (review P3).
    _batch_tier = None
    _is_copilot_agent = False
    # What the first attempt used. The self-anneal retry rebuilds from it, so
    # a retry can only narrow the tools of this run.
    _anneal_inputs = _BatchRunInputs(step=_answer_step)
    # WS-47 WAC-P3: the MCP servers that this run opens. The finally closes them.
    _batch_mcp: _BatchMcp | None = None
    try:
        _effective_agent_dir: str | None = None
        # The dir the git helpers, the self-anneal and the self-mutation use.
        # A tenant dir holds no code, so for a shared agent it stays the clone.
        _git_dir: str | None = None

        # Look up optional repo_name override from the gateway's agent registry.
        # This allows repos not following the "agent-{name}" naming convention
        # (e.g. FracktalWorks/sales-prospector instead of agent-sales-prospector).
        # Checks dynamic agents (agents.json) first, then falls back to static registry.
        _registry_repo_name: str | None = None
        _registry_local_path: str | None = None
        _registry_runtime: str | None = None
        try:
            _all_entries = _registry_entries()
            _registry_entry = next(
                (e for e in _all_entries if e["name"] == agent_name), None
            )
            if _registry_entry:
                raw_repo = _registry_entry.get("repo_name") or ""
                # repo_name may be stored as "owner/repo" (full slug from registration)
                # or just "repo". Pass the full slug — load_agent splits when needed.
                _registry_repo_name = raw_repo if raw_repo else None
                _registry_local_path = _registry_entry.get("local_path")
                _registry_runtime = _registry_entry.get("agent_runtime")
        except ImportError:
            pass
        _anneal_inputs = _BatchRunInputs(
            repo_name=_registry_repo_name, local_path=_registry_local_path,
            step=_answer_step,
        )

        # §15.4: refused as absent unless a first-party admin runs it. An
        # AgentLoadError, so no self-anneal and no self-mutation follow.
        await _assert_may_run_agent(agent_name)
        # D84, D92: a DELEGATED batch run (a parent context is bound, H-201
        # P2-c) never takes the retired Copilot runtime. The label refuses
        # before the load, and the object after the build (below).
        # AgentRuntimeUnsupported: no self-anneal and no self-mutation.
        if _parent_ctx:
            refuse_copilot_specialist(agent_name, label=_registry_runtime)
        # WS-61 KB-4a: the orchestrator's Knowledge index block, as the
        # stream path reads it. The WhatsApp channel runs this path.
        await _prime_knowledge_index(agent_name)
        with await _load_agent_off_loop(
            agent_name,
            run_id=run_id,
            repo_name=_registry_repo_name,
            local_path=_registry_local_path,
        ) as loaded:
            # ── Resolve effective workspace directory ──────────────────
            # Agents may optionally specify workspace_root in config.json to
            # work on an external repo.  All directory operations — push
            # guard, HEAD capture, working directory, commit detection — use
            # this resolved path so they stay consistent.  When unset, the
            # agent operates in its own clone directory.
            # A personal/team agent instead lands in its tenant state dir —
            # the same key its blob-store rows carry (migration 136).
            if _parent_ctx:
                _run_actor = str(_parent_ctx.get("member") or "")
                _agent_instance = _delegated_instance(
                    loaded.config, agent_name, _run_actor,
                )
            else:
                _run_actor = str(
                    event_payload.get("user_email")
                    or event_payload.get("user_id") or ""
                ) if isinstance(event_payload, dict) else ""
                _agent_instance = _own_instance(
                    loaded.config, agent_name, _run_actor, event_payload,
                    folder_member,
                )
            _bind_run_app(loaded.config)
            # H-201 part 3: a shared agent works in its tenant dir. The tenant
            # is the run binding (the caller's server-side org, else the bound
            # tenant), never the event payload. No tenant raises
            # RunWorkspaceRefused, answered below without the self-anneal.
            _run_org = organization_id or _current_run_org()
            _effective_agent_dir, _store_instance = _resolve_run_workspace(
                loaded.agent_dir, loaded.config,
                session_override=_session_workspace_override(
                    thread_id, loaded.config,
                ),
                instance=_agent_instance,
                organization_id=_run_org,
            )
            _git_dir = _git_dir_for(
                loaded.agent_dir, _effective_agent_dir, _store_instance,
            )
            # H-201 (§21.16): stamp the partition this run WORKS in, so a
            # shared run's logs show its o:<org> key, and not nothing.
            _bind_run_instance(_store_instance, run_id)

            # For GitHub Copilot SDK agents: install the push guard (prevents
            # direct pushes; commits stay local until operator approves) and
            # record the current HEAD so we can detect new commits after the run.
            _head_before: str = ""
            _is_copilot_agent = False
            try:
                _ea = next(
                    (e for e in _registry_entries() if e["name"] == agent_name),
                    None,
                )
                if _ea and _ea.get("agent_runtime") == "github-copilot":
                    _is_copilot_agent = True
                # Install push guard + capture HEAD for ALL agents (not just
                # github-copilot).  MAF agents may also generate commits during
                # a run, and the guard protects against unapproved pushes.
                await _install_push_guard(_git_dir)
                _head_before = await _get_current_head(_git_dir)
            except Exception:
                pass

            # Resolve credentials for both mandatory and optional integrations.
            # Never raises — partial configs are fine.  Missing integrations are
            # passed to the agent via integration_warnings so it can inform the
            # user at tool-call time rather than blocking the entire run.
            mandatory_integrations: list[str] = loaded.config.get("integrations", [])
            optional_integrations: list[str] = loaded.config.get("optional_integrations", [])
            # One access lookup for the run, as on the stream path. The
            # integrations and the MCP servers (WAC-P3) read the same answer.
            # MCP-C3: a delegated run that names no member of its own acts as
            # its parent, so its room is the parent's chat, not its own thread.
            _authority_thread = thread_id
            if session_user is None and _parent_ctx.get("run_id"):
                _authority_thread = _delegated_authority_thread(_parent_ctx) or thread_id
            _authorizer = await _integration_authorizer(
                event_payload, _authority_thread, session_user=session_user,
            )
            integrations, integration_warnings = build_integrations(
                mandatory_integrations, optional_integrations, settings,
                is_authorized=_authorizer,
            )
            # The retry gets these credential names and no others.
            _anneal_inputs = dataclasses.replace(
                _anneal_inputs, integrations=frozenset(integrations),
            )
            if integration_warnings:
                _log.warning(
                    "executor.integrations_partial",
                    agent=agent_name,
                    run_id=run_id,
                    unavailable=list(integration_warnings.keys()),
                )

            # WS-47 WAC-P3: a top-level run of a chat thread (a WhatsApp
            # run) gets the org's MCP servers, as the stream path gives
            # them. A delegated run and a run with no chat get none, as on
            # the stream path, where only the top-level run injects them.
            if not _parent_ctx.get("run_id") and not _batch_thread:
                _batch_mcp = _BatchMcp(
                    organization_id=organization_id,
                    is_authorized=_authorizer,
                    # MCP-NC1: only a VERIFIED member counts. A body's
                    # claim never runs an MCP write with no card.
                    member_present=(_authorizer is not None
                                    and bool(_verified_run_member())),
                    # LNK-OPEN-k: the session that bind_artifact_context
                    # names below. A link row marks it at the attach.
                    session_ctx={"session_id": thread_id or run_id,
                                 "batch_thread": _batch_thread},
                )
            # G2 (task 3494): the read packs of the member's own WhatsApp
            # turn. With CHAT_PACKS_BATCH_ORGS empty, this is None.
            _batch_packs = _batch_packs_for_run(
                agent_name, organization_id, thread_id, run_id=run_id,
                session_user=session_user, parent_ctx=_parent_ctx,
                batch_thread=_batch_thread, no_egress=_no_egress,
                is_authorized=_authorizer, consult=consult_packs,
            )
            if consult_packs and _batch_packs is None:
                from orchestrator.consult import ConsultUnavailable

                raise ConsultUnavailable("the consult has no organization of its own")
            # The one batch assembly. The self-anneal retry calls it too.
            agents, _batch_md_spec, _run_tools = await _assemble_batch_agents(
                loaded, agent_name=agent_name,
                no_egress=_no_egress,  # H-236: from the parent's binding
                mcp=_batch_mcp,
                packs=_batch_packs,  # G2: None unless the flag names the org
                step=_answer_step,  # HRD-1b
                # API-10c-S: a delegated run, so a spawn worker may get the
                # API tools that its job names. Other agents get none.
                job_api=(_JobApi(organization_id=organization_id,
                                 is_authorized=_authorizer,
                                 batch_thread=_batch_thread)
                         if _parent_ctx.get("run_id") else None),
            )
            # The retry narrows to what this attempt holds (never a union).
            _anneal_inputs = dataclasses.replace(
                _anneal_inputs, held=_held_tool_names(agents), run_tools=_run_tools,
                packs=_retry_packs(_batch_packs),
            )
            # WS-43n: the label OR the object, as the stream path decides. A
            # repo agent that declares no runtime is labelled "maf" (§15.5).
            if not _is_copilot_agent and any(is_copilot_agent(a) for a in agents):
                _is_copilot_agent = True
            if _parent_ctx:
                refuse_copilot_specialist(agent_name, built=agents)

            # Set write_artifact context + ensure visible workspace dirs exist.
            # H-201 (§21.16): the context is THIS run's own ContextVar value.
            # A concurrent run on the same process cannot see it or change it.
            bind_artifact_context(
                session_id=thread_id or run_id,
                agent_name=agent_name,
                run_id=run_id,
                workspace_root=_effective_agent_dir,
                member_message=_member_words,  # CRM-Q29
                member_turns=_member_turns,  # WS-67 OA-1
                **_inherited_constraints,  # WS-67 OA-4
                # H-227: True only when this executor minted the thread of a
                # run with no chat and no parent (see `_batch_thread`).
                batch_thread=_batch_thread,
                batch_chain=_batch_chain,  # task 6820
                # The blob-store partition every write-through must carry —
                # keeping disk and store on the SAME tenant key (migration
                # 136). A shared agent's tenant dir carries o:<org>.
                instance=_store_instance,
                # The member a delegated run inherits (P2-c).
                member=_run_actor,
                # Declared+resolved integrations for this run — read by
                # list_integrations (discoverability) and code_tools
                # (_script_env grants a script exactly these creds).
                integrations=sorted(integrations),
                integration_warnings=dict(integration_warnings),
                gateway_url=str(
                    getattr(settings, "gateway_base_url", "http://127.0.0.1:8000")
                ),
                # GATEWAY_INTERNAL_TOKEN only, with no LLM-key rung (WS-24b).
                gateway_token=internal_service_token(),
                # D85, two halves. ``shell_tools_withheld``: the injected
                # shell tools are withheld (a cover may lift it).
                # ``host_shell_refused``: the Copilot CLI's own shell, which
                # runs on the host, is refused (a cover never lifts it).
                shell_tools_withheld=bool(_withheld_shell_tools(
                    agent_name, loaded.config,
                )),
                host_shell_refused=_host_shell_refused(
                    agent_name, loaded.config,
                ),
                # The push gate (2026-10-19): may this member push agent
                # code? From the run binding. Fence:
                # test_chat_autopush_reviewer_gate.py.
                agent_push_allowed=await _agent_push_binding(
                    _host_shell_refused(agent_name, loaded.config),
                ),
                # H-236: a delegated run of a covered parent sends nothing
                # off the platform. Its own delegations inherit this.
                no_egress=_no_egress,
                covered_chain=_cover,
                chat_marked=_marked,
                # The chat that asked, for a delegated run.
                **({"deliver_to": _deliver_to} if _deliver_to is not None else {}),
                # WS-45 S4: the System-1 threshold of a covered run follows
                # the effort. Absent for every other agent, as before.
                **({"think_mode": _batch_effort} if _batch_covered else {}),
                # The run's platform tools after every narrowing, for
                # ``write_artifact.run_holds_tool`` (§14.10).
                run_tools=_run_tools,
                # TOF-2c: the surface that a failure record of this run takes.
                # A delegated run keeps the channel of the run that asked.
                channel=failure_log.run_channel(
                    _parent_ctx.get("channel"), _batch_source,
                    agent=agent_name, batch=True,
                ),
                # WS-67 OA-9b hardening: a run with a parent is a sub-run.
                **({"sub_run": True} if _parent_ctx.get("run_id") else {}),
                # WS-67 OA-9c: a spawn child's own pack tools act in this run,
                # by the key that the spawn minted for its job. {} otherwise.
                **_job_pack_keys(agent_name, _parent_ctx),
                **_shared_text,  # SHARE-1c-5: also with no applied pack
            )
            # G2: the bind above replaced the context, so the run key of the
            # pack calls and the read-only record go in now, before any tool
            # can run. A delegated run drops both.
            _bind_batch_packs(_batch_packs)
            try:
                _ws_root = Path(_effective_agent_dir)
                for _d in ("inputs", "outputs", "agent-data"):
                    (_ws_root / _d).mkdir(parents=True, exist_ok=True)
            except Exception:
                pass

            # Rehydrate the agent's durable folders from the authoritative blob
            # store BEFORE it runs, so a wiped/migrated volume comes back (store
            # is source of truth, disk is a cache). Best-effort; never blocks.
            # The instance selects WHICH partition — restoring the shared one
            # into a tenant dir would put other people's notes in this run.
            # H-201 part 3: a shared agent restores o:<org>, and this tenant's
            # older '' rows, into its tenant dir. Never into the clone.
            try:
                from acb_memory import rehydrate_workspace
                _rt = _rehydrate_target(
                    loaded.agent_dir, _agent_instance, _run_org,
                )
                if _rt is not None:
                    await rehydrate_workspace(
                        agent_name, _rt[0], instance=_rt[1],
                        organization_id=_run_org, legacy_instance=_rt[2],
                    )
            except Exception:
                pass

            # Skills-as-an-index (WS-23 successor / QM-2): when
            # SKILLS_INDEX_ONLY is on, the addendum is a one-line-per-family
            # index and the full guidance lands in agent-data/skills/*.md for
            # recall_notes to fetch on demand. Written AFTER the rehydrate so
            # a restore can never overwrite a freshly rendered body.
            # No-op (and no filesystem touch at all) while the switch is off.
            materialize_skill_bodies_for_agent(
                agent_name, _effective_agent_dir,
                tool_scope=_job_tool_scope(
                    agent_name, loaded.config.get("tool_scope") or None),
                agent_config=loaded.config,
            )

            # ── Set working directory for Copilot SDK agents ────────────
            # The Copilot SDK CLI defaults to the gateway CWD unless
            # working_directory is explicitly set.  Point it at the agent's
            # effective workspace (clone dir or workspace_root) so shell
            # commands, file I/O, AGENTS.md, and skill resolution all work.
            if _is_copilot_agent:
                for _ag in agents:
                    try:
                        if (
                            hasattr(_ag, "_default_options")
                            and _ag._default_options is not None
                        ):
                            _ag._default_options["working_directory"] = (
                                _effective_agent_dir
                            )
                    except Exception:
                        pass

            # Resolve + apply the run model to the agent (batch path).
            #  - Copilot-SDK agents: pin to gateway /v1 (BYOK) + set model so
            #    agent.run() routes through litellm (no native Copilot 402).
            #  - Native MAF agents: _apply_byok_… is a no-op, so set
            #    default_options["model"] here — the MAF client otherwise keeps
            #    its build-time model and ignores the requested/inherited tier.
            # WS-45 S4 (D90 §4.5): an agent that AI_TIER_ROUTING covers runs
            # its OWN policy here. It ignores *model*, the tier its caller
            # passed or its parent published, and logs ai_route.model_ignored.
            # None for every other agent, so the block below runs as before.
            if agents and _batch_covered:
                _batch_tier = await _tier_policy_for_run(
                    agent_name, agents[0],
                    run_id=run_id, thread_id=thread_id, model=model,
                    think_mode=_batch_effort, event_payload=event_payload,
                    config=loaded.config,
                    # The .agent.md model counts for a Copilot SDK default,
                    # as on the stream and sub-agent paths (review P3).
                    agent_md_model=(
                        (getattr(_batch_md_spec, "model", "") or "").strip()
                    ),
                    is_copilot=_is_copilot_agent, emit=False,
                    # Task 3592: a run under a parent run is delegated. A
                    # top-level batch run (WhatsApp, a workflow) still asks.
                    delegated=bool(_parent_ctx.get("run_id")),
                )
            # Chat speed: a delegated run's setup, up to its first request.
            _log.info(
                "executor.run_setup_ms", agent=agent_name, run_id=run_id,
                setup_ms=round((time.monotonic() - _batch_started) * 1000),
                path="batch",
            )
            if agents:
                _agent0 = agents[0]
                _cfg_tier = (loaded.config.get("model_tier") or "")
                _batch_model = (
                    _batch_tier.run_tier() if _batch_tier is not None
                    else model or ""
                )
                if _batch_tier is not None and _is_copilot_agent:
                    # A Copilot SDK agent keeps one tier for the whole run.
                    _batch_tier.announce_run()
                try:
                    # Copilot-SDK agents: pin gateway /v1 (BYOK) + model.
                    _apply_byok_provider_for_copilot_sdk(
                        _agent0, _batch_model, settings,
                        agent_model_tier=_cfg_tier,
                    )
                    # Native MAF agents: set default_options["model"] so the
                    # requested/inherited tier is honoured (no-op for Copilot SDK).
                    _apply_model_for_maf_agent(
                        _agent0, _batch_model, settings,
                        agent_model_tier=_cfg_tier,
                    )
                except Exception as _be:
                    _log.warning("executor.byok_apply_failed",
                                 agent=agent_name, error=str(_be)[:160])

            final_state = await _run_with_maf_agent(
                agents,
                agent_name=agent_name,
                run_id=run_id,
                thread_id=thread_id,
                event_payload={
                    **event_payload,
                    "integration_warnings": integration_warnings,
                },
                integrations=integrations,
                tier_policy=None if _is_copilot_agent else _batch_tier,
            )

        record(
            AuditEvent(
                actor=f"agent:{agent_name}",
                action="agent_run_complete",
                target=f"agent:{agent_name}",
                payload={
                    "run_id": run_id,
                    "result_keys": list(final_state.keys()),
                },
                # WS-29 acb_graph slice 5: the run's tenant, captured here.
                organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
            )
        )
        # Post-run: detect commits the agent made during this run (ALL agents)
        _registry_runtime = "maf"
        try:
            _e = next(
                (e for e in _registry_entries() if e["name"] == agent_name),
                None,
            )
            if _e:
                _registry_runtime = _e.get("agent_runtime", "maf")
        except Exception:
            pass
        # H-363: the one end-of-turn push step. A batch run has no chat, so
        # the text goes to the log.
        _push_text = await _settle_agent_push(
            agent_name, _git_dir, run_id,
            since_sha=_head_before or None, thread_id=thread_id,
        )
        if _push_text:
            _log.info("executor.agent_push_result", agent=agent_name, text=_push_text)
        await _detect_agent_commits(
            agent_name, _git_dir, run_id,
            since_sha=_head_before if _head_before else None,
            # WS-29 slice 6a: the batch path now sets _RUN_ORG[thread_id] when its
            # caller supplied an org, so with the flag ON an org-carrying batch run
            # (sub-agent) binds the tenant for its pending_commit write. An org-less
            # batch run (workflow/schedule until 6c) resolves None → fail-closed
            # skip. flag OFF → byte-identical either way.
            thread_id=thread_id,
        )
        return final_state

    except asyncio.CancelledError as exc:
        # RSA-3 row A: the drafter bounds a consult with a timeout, which cancels
        # this run. The row ends here, and the cancel goes on.
        if consult_packs:
            _close_consult_run(agent_name, run_id, thread_id, exc, "consult_cancelled")
        raise

    except RunWorkspaceRefused as exc:
        # H-201 part 3: fail closed. No self-anneal and no self-mutation: the
        # agent is fine, the run has no tenant.
        _log.warning(
            "executor.run_workspace_refused", agent=agent_name, run_id=run_id,
            error=str(exc),
        )
        raise AgentRunError(
            str(exc), agent_name=agent_name, run_id=run_id, original=exc,
        ) from exc

    except NoEgressRefused as exc:
        # H-236: a refusal, never a fault. Before the self-anneal and the
        # self-mutation clauses, so nothing retries a run the control refused.
        if consult_packs:
            _close_consult_run(agent_name, run_id, thread_id, exc, "consult_refused")
        raise AgentRunError(
            str(exc), agent_name=agent_name, run_id=run_id, original=exc,
        ) from exc

    except AgentNotFound as exc:
        # §15.4: refused as absent. Before the AgentLoadError clause, because
        # that one starts a self-mutation. The agent is fine, and this caller
        # may not run it. The gate already logged the reason.
        raise AgentRunError(
            str(exc), agent_name=agent_name, run_id=run_id, original=exc,
        ) from exc

    except AgentRuntimeUnsupported as exc:
        # WS-43n: a Copilot agent after WS-43r. Before the AgentLoadError
        # clause, because that one starts a self-mutation, and a run of a
        # refused runtime must not open a repair PR on every call. The text
        # carries the migration steps of §15.5.
        _log.warning(
            "executor.runtime_unsupported", agent=agent_name, run_id=run_id,
        )
        raise AgentRunError(
            str(exc), agent_name=agent_name, run_id=run_id, original=exc,
        ) from exc

    except AgentDepsRefused as exc:
        # Task 3850: a repo that is not first party declares deps. Before the
        # AgentLoadError clause, because that one starts a self-mutation, and
        # a repair must not edit the deps of a refused repo. The loader
        # already logged the agent.
        raise AgentRunError(
            str(exc), agent_name=agent_name, run_id=run_id, original=exc,
        ) from exc

    except AgentLoadError as exc:
        _log.error("executor.load_error", agent=agent_name, run_id=run_id, error=str(exc))
        record(
            AuditEvent(
                actor="system:executor",
                action="agent_load_error",
                target=f"agent:{agent_name}",
                payload={"run_id": run_id, "error": str(exc)},
                # WS-29 acb_graph slice 5: the run's tenant, captured here.
                organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
            )
        )
        # WS-67 OA-9b hardening item 5: a worker never mutates a repo.
        # Task 6368: a budget refusal never starts a repair either.
        _load_budget = budget_code(exc) or _budget_stop.stopped()
        if _is_internal_agent(agent_name) or _load_budget is not None:
            _budget_stop.note(_load_budget)
            raise AgentRunError(
                str(exc), agent_name=agent_name, run_id=run_id, original=exc,
            ) from exc
        # Structural incompatibility (missing agents.py, no tools, LangGraph remnant, etc.)
        # Trigger the Copilot SDK mutation sandbox to auto-fix the repo and open a PR.
        # The sandbox receives the full error + the agent_repo_compatibility.md guide
        # so the SDK agent knows exactly what the repo needs to look like.
        from orchestrator.mutation import \
            attempt_self_mutation
        mutation_result = await attempt_self_mutation(
            agent_name=agent_name,
            run_id=run_id,
            error=exc,
            agent_dir=_repair_dir(_git_dir, _effective_agent_dir),
            incompatibility=True,
            # Task 2221: the run's tenant, for the audit rows only.
            audit_organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
        )
        pr_url = mutation_result.pr_url if mutation_result else None
        raise AgentRunError(
            f"Agent repo incompatible — self-repair PR opened: {pr_url}" if pr_url
            else str(exc),
            agent_name=agent_name,
            run_id=run_id,
            original=exc,
            mutation_pr=pr_url,
        ) from exc

    except Exception as exc:
        # exc_info=True → the format_exc_info processor renders the full
        # traceback; with Phase-1 correlation this log line already carries
        # run_id/agent/user, so `journalctl … | grep <run_id>` shows the stack.
        _log.error(
            "executor.run_error", agent=agent_name, run_id=run_id,
            error=str(exc), exc_info=True,
        )
        import traceback as _tb
        _run_tb = "".join(
            _tb.format_exception(type(exc), exc, exc.__traceback__)
        )[:8000]

        # Task 6368: a budget refusal ends the turn. It is noted first, so the
        # sibling sub-runs and the parent send nothing more. Then no retry, no
        # recovery call and no repair. The member reads one line that the
        # server writes, with no model call.
        _budget = budget_code(exc) or _budget_stop.stopped()
        _budget_stop.note(_budget)

        # WS-67 OA-9b hardening item 5: a worker (spawn child) has a fixed
        # number of model calls. It never self-anneals and never mutates a
        # repo. The error is the answer of the child.
        if _is_internal_agent(agent_name):
            raise AgentRunError(
                str(exc), agent_name=agent_name, run_id=run_id, original=exc,
            ) from exc

        if _budget is not None:
            _log.warning(
                "executor.budget_stop", agent=agent_name, run_id=run_id,
                code=_budget, error_type=type(exc).__name__,
            )
            record(
                AuditEvent(
                    actor=f"agent:{agent_name}",
                    action="agent_run_error",
                    target=f"agent:{agent_name}",
                    payload={
                        "run_id": run_id,
                        "error": str(exc),
                        "error_type": type(exc).__name__,
                        "error_class": "budget",
                        "budget_code": _budget,
                        "traceback": _run_tb,
                        "mutation_pr": None,
                    },
                    organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
                )
            )
            from orchestrator.answer_cap import budget_line

            raise AgentRunError(
                budget_line(_budget), agent_name=agent_name, run_id=run_id,
                original=exc,
            ) from exc

        # RSA-3 row A: a retry holds no pack tool, so a retried consult would
        # answer from nothing. It fails, and the caller goes on without a fact.
        if consult_packs:
            _close_consult_run(agent_name, run_id, thread_id, exc, "consult", _run_tb)
            raise AgentRunError(
                str(exc), agent_name=agent_name, run_id=run_id, original=exc,
            ) from exc

        # ── Self-annealing: detect → fix in-process → retry → LLM recovery ──
        # Task 6368: the budget code that a retry met, if one did.
        _anneal_budget: list[str] = []
        recovery = await _self_anneal(
            agent_name=agent_name,
            run_id=run_id,
            thread_id=thread_id,
            event_payload=event_payload,
            agent_dir=_repair_dir(_git_dir, _effective_agent_dir),
            error=exc,
            # H-236: every retry injects with THIS run's answer.
            no_egress=_no_egress,
            # The same agent, and no tool the first attempt did not hold.
            inputs=_anneal_inputs,
            # WS-45 S4: a retry of a covered native run keeps its policy.
            tier_policy=None if _is_copilot_agent else _batch_tier,
            budget_seen=_anneal_budget,
        )
        if recovery is not None:
            return recovery

        # Task 6368: a retry met a budget refusal, or a sibling stopped the
        # turn. No repair, and the member reads the budget line.
        _late_budget = (budget_code(exc) or (_anneal_budget[0] if _anneal_budget else None)
                        or _budget_stop.stopped())
        if _late_budget is not None:
            _budget_stop.note(_late_budget)
            _log.warning(
                "executor.budget_stop", agent=agent_name, run_id=run_id,
                code=_late_budget, error_type=type(exc).__name__, after_retry=True,
            )
            record(
                AuditEvent(
                    actor=f"agent:{agent_name}",
                    action="agent_run_error",
                    target=f"agent:{agent_name}",
                    payload={
                        "run_id": run_id,
                        "error": str(exc),
                        "error_type": type(exc).__name__,
                        "error_class": "budget",
                        "budget_code": _late_budget,
                        "traceback": _run_tb,
                        "mutation_pr": None,
                    },
                    organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
                )
            )
            from orchestrator.answer_cap import budget_line

            raise AgentRunError(
                budget_line(_late_budget), agent_name=agent_name, run_id=run_id,
                original=exc,
            ) from exc

        # All anneal attempts exhausted — attempt self-mutation (ADR-021)
        from orchestrator.mutation import \
            attempt_self_mutation

        mutation_result = await attempt_self_mutation(
            agent_name=agent_name,
            run_id=run_id,
            error=exc,
            agent_dir=_repair_dir(_git_dir, _effective_agent_dir),  # the clone, for an authenticated push
            # Task 2221: the run's tenant, for the audit rows only.
            audit_organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
        )
        pr_url = mutation_result.pr_url if mutation_result else None

        record(
            AuditEvent(
                actor=f"agent:{agent_name}",
                action="agent_run_error",
                target=f"agent:{agent_name}",
                payload={
                    "run_id": run_id,
                    "error": str(exc),
                    "error_type": type(exc).__name__,
                    "traceback": _run_tb,
                    "mutation_pr": pr_url,
                },
                # WS-29 acb_graph slice 5: the run's tenant, captured here.
                organization_id=(_RUN_ORG.get(thread_id) if thread_id else None),
            )
        )
        raise AgentRunError(
            str(exc),
            agent_name=agent_name,
            run_id=run_id,
            original=exc,
            mutation_pr=pr_url,
        ) from exc

    finally:
        # H-363: a batch turn that failed pushes nothing. Drop its request.
        _drop_agent_push(run_id, "the turn did not finish")
        # Drop this batch run's tenant record and release the async binding, so a
        # tenant left bound is never inherited by whatever runs next on this task
        # (WS-29 acb_graph slice 6a — mirrors run_agent_stream's finally).
        # GUARDED pop (slice 3, P2): only drop the record if it is STILL this
        # run's org — a superseded same-thread run must not clobber a newer one.
        # H-201 part 3: and only an entry this run SET (_owned_org).
        _guarded_pop_run_org(thread_id, _owned_org)
        # WS-47 WAC-P3: close each MCP tool and client this run opened, as
        # the stream path does. It never raises.
        if _batch_mcp is not None:
            await _close_mcp_tools(_batch_mcp.opened)
        if _tenant_token is not None:
            try:
                from acb_common.db import release_tenant
                release_tenant(_tenant_token)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Streaming executor — yields AG-UI SSE events for /agent/run/stream
# ---------------------------------------------------------------------------

# Monotonic counter for local event IDs.  Combined with a timestamp so the
# frontend can track ``lastEventId`` even for initial streams (where the Redis
# entry ID isn't yet known).  Format: ``local-<ms>-<seq>``.
_sse_seq: int = 0

# Per-thread emit counter (P1-5 reconnect cursoring).  A run resets its Redis
# stream (mark_active(reset=True)) and pushes events in EXACT emission order
# (_push_chains), so the Nth event this thread emits IS the Nth Redis entry.
# We stamp that ordinal into the local id as ``local-<ms>-<seq>#<threadSeq>`` so
# a reconnect with a local cursor can skip the first <threadSeq> Redis entries
# instead of blindly re-replaying the whole run from 0-0.
_thread_emit_seq: dict[str, int] = {}


#: How much of a Tier 1 failure the fallback log keeps, AFTER redaction.
#:
#: 🔴 **Short on purpose, and redacted first.** For a body-level 422, FastAPI
#: puts the refused value into ``detail[].input``, and for a body the value can
#: be the whole request, the member's messages included. A 2000-character cut
#: (#657) could therefore carry member content into the gateway log. The field
#: names travel in ``rejected_fields`` instead, so the text needs no length.
_FALLBACK_ERROR_CHARS = 200

#: The ONLY keys of a 422 ``detail`` entry the log may carry. An allowlist,
#: because ``input`` is the leak and ``ctx`` can echo a value too.
_DETAIL_KEYS_LOGGED = ("type", "loc", "msg")

#: Where an ``input`` value starts in an error that arrived as TEXT. The text
#: is cut there, because a value's end cannot be found safely in a repr.
_INPUT_KEY = re.compile(r"""['"]input['"]\s*:""")


def _exception_chain(exc: BaseException) -> list[BaseException]:
    """*exc* and each exception it wraps, once each, outermost first."""
    chain: list[BaseException] = []
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        chain.append(cur)
        cur = getattr(cur, "inner_exception", None) or cur.__cause__
    return chain


def _detail_of(exc: BaseException) -> list[Any] | None:
    """The parsed 422 ``detail`` list on *exc*, or None."""
    body = getattr(exc, "body", None)
    detail = body.get("detail") if isinstance(body, dict) else None
    return detail if isinstance(detail, list) else None


def _rejected_request_fields(exc: BaseException) -> list[str]:
    """The request fields a 422 refused, read from the exception chain.

    The model client wraps the HTTP error (``ChatClientException`` around an
    ``openai.UnprocessableEntityError``), and the parsed body sits on the
    inner one. Each ``detail`` entry carries ``loc = ["body", <field>, ...]``.
    Returns ``[]`` for any other failure. It never raises, because it runs
    inside an error path.
    """
    fields: list[str] = []
    for cur in _exception_chain(exc):
        for item in _detail_of(cur) or []:
            loc = item.get("loc") if isinstance(item, dict) else None
            if isinstance(loc, list | tuple) and len(loc) >= 2 and loc[0] == "body":
                name = ".".join(str(part) for part in loc[1:])
                if name not in fields:
                    fields.append(name)
    return fields


def _redacted_fallback_error(exc: BaseException) -> str:
    """The Tier 1 failure as log text, with every ``input`` value removed.

    A parsed 422 is rebuilt from :data:`_DETAIL_KEYS_LOGGED` alone. Any other
    failure is its own text, cut where an ``input`` key starts. Then the
    result is cut to :data:`_FALLBACK_ERROR_CHARS`. It never raises.
    """
    text: str | None = None
    for cur in _exception_chain(exc):
        detail = _detail_of(cur)
        if detail is None:
            continue
        kept = [
            {k: item[k] for k in _DETAIL_KEYS_LOGGED if k in item}
            for item in detail if isinstance(item, dict)
        ]
        status = getattr(cur, "status_code", None)
        text = f"{type(cur).__name__} {status}: {json.dumps(kept, default=str)}"
        break
    if text is None:
        text = str(exc)
    found = _INPUT_KEY.search(text)
    if found is not None:
        text = text[: found.start()] + "[input removed]"
    return text[:_FALLBACK_ERROR_CHARS]


def _observe_crm_note(payload: dict[str, Any]) -> None:
    """Show one event to ``crm_tools.observe_event`` (WS-53 CRM-Q33 fix
    round 1). A run that made no CRM note returns at once. Never raises."""
    try:
        from acb_skills.crm_tools import observe_event
    except ImportError:
        return
    with contextlib.suppress(Exception):
        observe_event(payload)


def _crm_note_events() -> list[dict[str, Any]]:
    """The message that adds the "How I got this" note of a CRM total when
    the answer left it out (WS-53 CRM-Q33 fix round 1). It goes just before
    RUN_FINISHED, through ``_sse``, so the relay keeps it and the persisted
    message holds it. Empty in each other run. Never raises."""
    try:
        from acb_skills.crm_tools import missing_note_events
    except ImportError:
        return []
    try:
        return missing_note_events()
    except Exception:  # the note is advice: a run never fails on it
        return []


def _take_card_line() -> str:
    """The "Not done" line of this run, once (task 3130), or "".

    A chat message closed a write card that nobody answered. The server adds
    the line, not the model. Each finished run takes it BEFORE it saves the
    native session, so the stored session holds it too
    (:func:`_finish_native_session`). Never raises.

    PERM-1 (task 5527): the line of the calls of a connected system that did
    not run (``ask_tools.take_skipped_call_line``) comes after it, in the same
    text. Only a run with ``PERM_READ_GRANT_ORGS`` on records such a call, so
    with the flag off the line is the line of task 3130, byte for byte."""
    try:
        from acb_skills.ask_tools import take_closed_card_line, take_skipped_call_line
    except ImportError:
        return ""
    try:
        card = take_closed_card_line()
    except Exception:  # a run never fails on its last line
        card = ""
    try:
        skipped = take_skipped_call_line()
    except Exception:  # a run never fails on its last line
        skipped = ""
    return "\n\n".join(p for p in (card, skipped) if p)


def _closed_card_events(line: str, run_id: str = "") -> list[dict[str, Any]]:
    """The events of the "Not done" *line* (:func:`_take_card_line`). They go
    just before RUN_FINISHED, through ``_sse``, so the relay keeps them and
    the stored message holds the line. Empty for no line. Never raises."""
    if not line:
        return []
    try:
        from acb_skills.ask_tools import CLOSED_BY_YOUR_MESSAGE, closed_card_text_events
    except ImportError:
        return []
    _log.info("executor.card_outcome_line", run_id=run_id, outcome=CLOSED_BY_YOUR_MESSAGE)
    return closed_card_text_events(line)


def _open_approved_acts(delegated: bool) -> Any:
    """Open the record of the approved acts of this reply (task 3595), or
    None for a delegated run. A child run opens no record, so each act of
    the child goes into its parent's record, and one park line names both.
    ``release_approved_acts`` takes the token, None too."""
    if delegated:
        return None
    from acb_skills.ask_tools import open_approved_acts_for_run

    return open_approved_acts_for_run()


def _sse(payload: dict[str, Any]) -> str:
    """Return a single SSE frame as a string.

    When ``_stream_relay_thread_id`` context var is set, also schedules a
    background push to the Redis Stream so reconnection can replay events.

    Includes a local ``_stream_id`` in every event so the frontend always
    has a cursor to resume from, even before the Redis push completes.  The
    id embeds a per-thread emit ordinal (``#<n>``) so a reconnect can resume
    by count (P1-5) — see the reconnect handler's local-cursor branch.
    """
    global _sse_seq
    import time as _time
    _sse_seq += 1
    _tid = _stream_relay_thread_id.get(None)
    _thread_seq = ""
    if _tid is not None:
        _n = _thread_emit_seq.get(_tid, 0) + 1
        _thread_emit_seq[_tid] = _n
        _thread_seq = f"#{_n}"
    _local_id = f"local-{int(_time.time() * 1000)}-{_sse_seq}{_thread_seq}"
    payload["_stream_id"] = _local_id
    # WS-53 CRM-Q33: the run watches its own text for the note of a CRM total.
    _observe_crm_note(payload)

    line = f"data: {json.dumps(payload)}\n\n"

    # Tee to Redis Stream for reconnection support (ordered, best-effort).
    _tee_sse_line(line)

    return line


# ── ONE event translator (core_loop_unification Phase 2) ────────────────────
# The canonical runtime-update → AG-UI mapping lives in event_translator.py
# and is shared by all four streaming paths (native MAF, Copilot, Tier 2
# batch, sub-agent).  These aliases preserve the executor's historical API
# (tests and older call sites import them from here).
from orchestrator.event_translator import (
    ToolCallStreamState as _FcStreamState,
    TranslationState as _TranslationState,
    TranslatorHooks as _TranslatorHooks,
    close_text_message as _close_text_message,
    function_call_events as _native_fc_events,
    text_message_events as _text_message_events,
    translate_update as _translate_update,
    wrap_sub_agent_events as _wrap_sub_agent_events,
)


# ── RESUME-2a: the prologue of a continuation run ───────────────────────────
# Spec: chat_run_continuity.md §4.12.4 item 2, case B. A late Approve of a
# parked plain card claims its row once (``pending_ask.claim_stored_call``),
# and the gateway starts a continuation run with the stored call. The run
# calls that ONE tool once, inside the stored-call yes, before the model.

#: The longest wait for the one call of a stored call while no card shows.
#: A card that shows then waits as each card waits (the park ends the run).
_RESUME_CALL_CAP_S = 60.0


def _resume_tool_of(agents: list[Any], name: str) -> Any | None:
    """The tool *name* of this run's OWN tool list, after the injection and
    the gate (``_gate_own_maf_tools``), or None. Never a tool that a module
    import gives: the CRM agent loads for one run as ``_agent_<run>_agents``,
    so only the run's own list holds the wrapped tool. A pack tool is in that
    list because ``_start_pack_turn`` holds the pack of the stored tool
    (review, P1-B). A Copilot agent keeps its tools in ``agent._tools``, which
    this never reads, so its stored call always gives ``tool_missing`` and
    runs nothing (fail closed)."""
    from acb_skills.tool_guard import tool_name as _guard_tool_name

    if not name:
        return None
    for ag in agents or []:
        pools: list[list[Any]] = []
        opts = getattr(ag, "default_options", None)
        if isinstance(opts, dict) and isinstance(opts.get("tools"), list):
            pools.append(opts["tools"])
        own = getattr(ag, "tools", None)
        if isinstance(own, list):
            pools.append(own)
        for pool in pools:
            for tool in pool:
                if _guard_tool_name(tool) == name:
                    return tool
    return None


def _same_reply_run(resume_call: dict[str, Any] | None) -> bool:
    """True when *resume_call*, the server's kwarg of :func:`run_agent_stream`,
    names a SAME-reply run (RESUME-2b, case A). Only JSON ``true`` counts.
    A late decline (RESUME-4a-2) is never one. Never a key of the event
    payload (R11)."""
    return (isinstance(resume_call, dict) and resume_call.get("same_reply") is True
            and resume_call.get("declined") is not True)


def _resume_tool_name(resume_call: dict[str, Any] | None) -> str:
    """The tool name of the stored call in *resume_call*, the server's kwarg
    of :func:`run_agent_stream`, or "". Never a key of the event payload
    (R11). RESUME-4a-2: a declined call gives "", so the run holds no pack
    for a tool that it must not call again."""
    if isinstance(resume_call, dict) and resume_call.get("declined") is True:
        return ""
    stored = resume_call.get("stored") if isinstance(resume_call, dict) else None
    name = stored.get("tool") if isinstance(stored, dict) else None
    return name if isinstance(name, str) else ""


def _resume_refusal(tool: Any, agent_name: str, stored: Any) -> str | None:
    """Why this run must not call *tool* for *stored*, or None.

    Each test fails closed: a stored call of another shape, no tool of that
    name in the run, a stored agent that is not this run's agent (a card of a
    delegated child run, C8), a tool that fails the tests of
    ``late_approve.may_take_late_yes`` (so an MCP tool with a borrowed name
    never runs), and a module that is not the stored module."""
    try:
        if not isinstance(stored, dict) or stored.get("v") != 1 \
                or stored.get("kind") != "confirmation":
            return "shape"
        if not isinstance(stored.get("arguments"), dict):
            return "arguments"
        if tool is None:
            return "tool_missing"
        label = _run_agent_label(agent_name)
        if str(stored.get("agent") or "") != label:
            return "agent"
        from acb_skills.late_approve import may_take_late_yes
        from acb_skills.stored_call import _module_of

        if not may_take_late_yes(tool):
            return "not_card_write"
        if _module_of(tool, label) != str(stored.get("module") or ""):
            return "module"
    except Exception:  # fail closed: nothing runs
        return "check_failed"
    return None


async def _call_stored_tool(tool: Any, arguments: dict[str, Any]) -> Any:
    """Call the WRAPPED function of *tool* once, with *arguments*. The
    wrapper (``_tool_injection._agated``) opens ``card_call``, so the B6 gate,
    the egress hold and the rules of a held chat apply, and the card of the
    call can take the stored-call yes."""
    import inspect as _inspect

    fn = getattr(tool, "func", tool)
    out = fn(**arguments)
    if _inspect.isawaitable(out):
        out = await out
    return out


async def _mark_native_session_stale(agent_name: str, thread_id: str | None) -> None:
    """RESUME-4a-1: drop each stored session of this continuation's thread.

    The bound ones are the run's org from the run binding (R5e) and the
    caller's thread. *agent_name* is for the log only: the thread holds the
    sessions of every agent, and each one lacks the reply. With ``MAF_NATIVE_SESSIONS`` off, no thread or no org, it sends
    no statement. Never raises: a fault logs its type only."""
    if not _native_sessions_enabled():
        return
    thread = str(thread_id or "").strip()
    org = _current_run_org() if thread else None
    if not thread or not org:
        return
    try:
        from orchestrator import native_session_store

        await native_session_store.mark_stale(
            organization_id=str(org), thread_id=thread,
        )
    except Exception as exc:
        _log.warning("native_session.mark_stale_failed", agent=agent_name,
                     error=type(exc).__name__)


async def _resume_prologue(
    agents: list[Any], agent_name: str, resume_call: dict[str, Any],
    event_payload: dict[str, Any], *, thread_id: str | None = None,
) -> AsyncIterator[str]:
    """Run the stored call of a continuation run, and set the run's input.

    *resume_call* is the SERVER's kwarg of :func:`run_agent_stream`, never a
    key of *event_payload* (R11): ``{"stored", "request_id", "title"}``. In
    order, it closes the old card for each tab (``confirmation_resolved``),
    finds the tool in the run's own list, refuses unless each test of
    :func:`_resume_refusal` passes, and calls the tool ONCE inside
    ``stored_call.resuming``. The step shows under the stored call id. Then
    the run's message is the note of ``chat_recovery.compose_resumed_call_note``,
    with the title and the result as fenced data. A refused call runs nothing,
    and the note tells the model to call the tool again, so the card asks
    again. It never raises a fault of the tool.

    RESUME-4a-1: FIRST, before the stored call and before the model, it
    marks the stored native session of *thread_id* stale
    (:func:`_mark_native_session_stale`). The run skips the session
    (``resume_note``), and its reply has no user row before it, so the next
    turn would load a session that lacks the reply. A mark before the run
    fails closed: a crash later in the run still leaves a miss, never a
    stale hit.

    RESUME-4a-2 (task 3478, D-RES-9): with ``declined`` True in
    *resume_call*, the member declined the card late. After the mark, it
    closes the old card as ``REJECT`` (the answer that a live decline of a
    confirmation card closes with), runs NO tool, and makes the run's
    message the note of a decline (``RESUMED_DECLINED``)."""
    await _mark_native_session_stale(agent_name, thread_id)
    from acb_skills.stored_call import resuming
    from gateway.chat_recovery import (
        RESUMED_APPROVED,
        RESUMED_CHANGED,
        RESUMED_DECLINED,
        RESUMED_NOT_RUN,
        RESUMED_SPENT,
        RESUMED_UNKNOWN,
        compose_resumed_call_note,
    )

    stored = resume_call.get("stored")
    request_id = str(resume_call.get("request_id") or "")
    title = str(resume_call.get("title") or "")
    declined = resume_call.get("declined") is True
    if request_id:
        from acb_skills.ask_tools import CONFIRMATION_RESOLVED

        yield _sse({
            "type": "CUSTOM", "name": CONFIRMATION_RESOLVED,
            "value": {"request_id": request_id,
                      "answer": "REJECT" if declined else "APPROVE"},
        })
    if declined:
        # No tool lookup and no call: the decline only reaches the model.
        _log.info("executor.resume_declined", agent=agent_name)
        _set_run_note(event_payload, compose_resumed_call_note(
            title, _declined_values(stored), RESUMED_DECLINED))
        return
    name = str(stored.get("tool") or "") if isinstance(stored, dict) else ""
    tool = _resume_tool_of(agents, name)
    why = _resume_refusal(tool, agent_name, stored)
    if why is not None:
        _log.info("executor.resume_refused", agent=agent_name, tool=name[:60], reason=why)
        note = compose_resumed_call_note(title, None, RESUMED_NOT_RUN)
    else:
        assert isinstance(stored, dict)
        arguments = dict(stored["arguments"])
        call_id = str(stored.get("call_id") or "") or f"call_resume_{uuid.uuid4().hex}"
        yield _sse({"type": "TOOL_CALL_START", "toolCallId": call_id, "toolCallName": name})
        try:
            _args_text = json.dumps(arguments, ensure_ascii=False)
        except (TypeError, ValueError):
            _args_text = ""
        if _args_text:
            yield _sse({"type": "TOOL_CALL_ARGS", "toolCallId": call_id,
                        "delta": _args_text})
        ok = True
        with resuming(stored) as state:
            task = asyncio.ensure_future(_call_stored_tool(tool, arguments))
            try:
                done, _ = await asyncio.wait({task}, timeout=_RESUME_CALL_CAP_S)
                if not done and state.card_shown:
                    # A new card waits on the member. Its own wait holds the
                    # run, and the park ends it.
                    await task
                elif not done:
                    task.cancel()
                    with contextlib.suppress(BaseException):
                        await task
                    raise TimeoutError
                result: Any = task.result()
            except asyncio.CancelledError:
                task.cancel()
                raise
            except TimeoutError:
                ok = False
                result = ("The tool did not finish within "
                          f"{int(_RESUME_CALL_CAP_S)} seconds. Check the record "
                          "before you act again.")
            except Exception as exc:  # the tool's fault is its answer
                ok = False
                result = f"The tool failed ({type(exc).__name__})."
        # Task 6012: the plan that the member approved goes to the model whole, apart from the result.
        result, plan = _plan_of_result(name, result)
        text = "" if result is None else str(result)
        from orchestrator.event_translator import capped_result

        yield _sse({"type": "TOOL_CALL_RESULT", "toolCallId": call_id,
                    "content": capped_result(text, ok), "success": ok})
        # P2-3: a claim that could not tell maps to the neutral note, never
        # to "spent" (which says that the change ran) or "approved".
        outcome = {"changed": RESUMED_CHANGED, "spent": RESUMED_SPENT,
                   "unknown": RESUMED_UNKNOWN}.get(state.outcome, RESUMED_APPROVED)
        _log.info("executor.resume_ran", agent=agent_name, tool=name[:60],
                  outcome=state.outcome or "no_card", ok=ok)
        note = compose_resumed_call_note(title, text, outcome, plan=plan)
    _set_run_note(event_payload, note)


def _plan_of_result(name: str, result: Any) -> tuple[Any, Any]:
    """*result* with no plan, and the plan that the member approved, or None (task 6012). Only a tool of
    ``late_approve.BUILD_TOOLS`` holds one, under ``manifest``. It counts only with the ``decision``
    ``approved``, or with ``approved_already`` (``studio_tools._plan_not_needed``: the plan is on record). The
    note says that the member approved it, so any other answer hands over none."""
    from acb_skills.late_approve import BUILD_TOOLS

    if name not in BUILD_TOOLS or not isinstance(result, dict) or not isinstance(result.get("manifest"), dict):
        return result, None
    approved = result.get("decision") == "approved" or result.get("approved_already") is True
    return {k: v for k, v in result.items() if k != "manifest"}, result["manifest"] if approved else None


def _set_run_note(event_payload: dict[str, Any], note: str) -> None:
    """Make the server's *note* the run's message, before any words."""
    existing = str(event_payload.get("message") or "").strip()
    event_payload["message"] = f"{note}\n\n{existing}" if existing else note


def _declined_values(stored: Any) -> str:
    """The tool and the values of a declined card, as text for the fence of
    the note (RESUME-4a-2). The note quotes it as data, never as a call."""
    if not isinstance(stored, dict):
        return ""
    try:
        values = json.dumps(stored.get("arguments") or {}, ensure_ascii=False,
                            sort_keys=True)
    except (TypeError, ValueError):
        values = ""
    return f"tool: {stored.get('tool') or ''}\nvalues: {values}"


async def run_agent_stream(
    agent_name: str,
    event_payload: dict[str, Any],
    *,
    run_id: str | None = None,
    thread_id: str | None = None,
    model: str | None = None,
    think_mode: str = "auto",
    organization_id: str | None = None,
    #: The signed-in member, from the route's session. See `_run_member`.
    session_user: str | None = None,
    #: True only when the caller's client DRAWS a card (a CUSTOM
    #: ``confirmation_requested`` event). See below.
    shows_cards: bool = False,
    #: WS-63 PZ-2: True when the caller's run boundary knows the room is the
    #: member's own. ``None`` keeps the parent's value. See `_RUN_SOLO_ROOM`.
    solo_room: bool | None = None,
    #: Task 6172: every member of the organization may read this chat.
    org_room: bool = False,
    #: PZ-39: ``(reply_id, prompt_id)``, the ids of THIS turn's own rows, set by
    #: the gateway route from its own mint. The greeting decision leaves them
    #: out of the gap. Empty means no decision.
    turn_row_ids: tuple[str, ...] = (),
    #: RESUME-2a: the stored call of a card that the member approved late,
    #: ``{"stored", "request_id", "title"}``. SERVER-ONLY: only the gateway's
    #: ``_resume_from_row`` sets it, from the claimed row. A key of
    #: *event_payload* never sets it (R11). See :func:`_resume_prologue`.
    #: RESUME-4a-2: ``"declined": True`` marks a late decline (no tool runs).
    resume_call: dict[str, Any] | None = None,
) -> AsyncIterator[str]:
    """Load a named agent and yield AG-UI SSE events while it runs.

    **Cards are opt-in** (review of PR #888, P2). A card tool parks the run
    until a member answers, so a stream that does not forward the card event
    would wait an hour with no output, and then tell the model the member
    said no. Only a caller whose client draws the card passes
    ``shows_cards=True`` (the web chat, ``gateway.routes.agent``). Every
    other run is inside ``ask_tools.refuse_cards_for_run``, as a WhatsApp run
    is: a card answers "no" at once, and an MCP tool that needs one is
    refused. Fence: ``tests/unit/test_maf_mcp_confirm.py`` (A19), which also
    fails when a new caller does not say ``shows_cards=``.

    The switch is a ContextVar, so it covers the tools of a MAF agent. A
    Copilot SDK tool that runs in a JSON-RPC thread reads a fresh context,
    so it is NOT covered. The email chat route that passed ``False`` is
    gone (WS-17 EM-G11f3). The chat pane of the Email app runs on
    ``/agent/run/stream``.

    Strategy (two-tier with automatic fallback):

    Tier 1 — MAF AG-UI streaming (preferred)
        If ``agent_framework.ag_ui`` exposes a ``stream_agent_response`` helper,
        delegate to it.  This forwards native TOOL_CALL_START / TOOL_CALL_ARGS /
        TOOL_CALL_END / TEXT_MESSAGE_CONTENT / RUN_FINISHED events — exactly what
        the Next.js translation layer already handles.

    Tier 2 — Instrumented batch fallback
        Wraps each tool function on the agent with a thin shim that pushes
        TOOL_CALL_START / TOOL_CALL_END events onto an asyncio.Queue while the
        main run executes in a background task.  The final text result is then
        word-streamed as TEXT_MESSAGE_CONTENT deltas so the UI renders the
        response progressively rather than all-at-once.

    Either way the caller (FastAPI StreamingResponse or the Next.js route) sees
    a standards-compliant AG-UI event stream.
    """
    _disable_agent_telemetry_once()
    run_id = run_id or str(uuid.uuid4())
    # WS-43t2 (§15.9.5): the thread id the CALLER named. A run with none
    # neither loads nor saves a native session.
    _caller_thread_id = thread_id
    # H-227: a thread that this executor mints, for a run with no chat and no
    # parent run, makes a batch run (see `_run_agent_inner`).
    from acb_skills.write_artifact import artifact_context as _ctx_now

    _batch_thread = not thread_id and not _ctx_now().get("session_id")
    # Task 6820: as in `_run_agent_inner`. A stream that shows cards has a
    # member who watches it, so a missing thread id never makes it a batch.
    _batch_chain = ((_batch_thread and not shows_cards)
                    or _ctx_now().get("batch_chain") is True)
    thread_id = thread_id or f"{agent_name}:{run_id}"

    settings = get_settings()

    # ── User context for tools/memory ──────────────────────────────────────
    # Bind the acting user HERE (inside the generator, before any agent task
    # spawns) from the payload, so user-scoped tools and memory see it: setting
    # it in the calling route doesn't survive into the streaming/agent execution
    # context. Released in this generator's finally — an identity that outlives
    # its run is the next run's identity, which is the bug this shape exists to
    # prevent (see _bind_memory_user_id).
    _identity_binding = _bind_run_identity(event_payload, agent_name)
    # Task 6368: the turn of the budget stop. A top run opens it, and a
    # nested run joins it. Closed in this generator's finally.
    _budget_turn = _budget_stop.open_turn()
    # Task 6367: the member's chat answer opens the count of the answer
    # limits. A nested run joins the count of its parent's turn.
    if _budget_turn.opened:
        _open_answer_count(organization_id)

    # ── Run correlation (E2 observability) ─────────────────────────────────
    # Bind run_id/thread_id/agent/user into structlog contextvars so EVERY log
    # line this run emits (across all tiers + injected tools on this context)
    # carries them — the thing that makes "show me all logs for run X / agent Y"
    # possible. Cleared in the finally below. The fifth field of decision D1's
    # stamp, `instance`, cannot be resolved yet (it needs loaded.config) and is
    # topped up by _bind_run_instance right after the load — this bind stays
    # here so a failure DURING the load is still correlated.
    _corr_source = "chat"
    _corr_user = ""
    try:
        from acb_common import bind_run_context
        # H-73: the session's member wins over the body's claim.
        _corr_user, _corr_verified = _run_member(event_payload, session_user)
        if isinstance(event_payload, dict):
            # Originating surface (chat / email / tasks / webhook / …) so the
            # live activity feed can attribute this run to the app that fired it.
            _corr_source = str(event_payload.get("source") or "").strip() or "chat"
        bind_run_context(
            run_id=run_id, thread_id=thread_id,
            agent=_run_agent_label(agent_name), user=_corr_user or None, source=_corr_source,
            member_verified=_corr_verified,
        )
    except Exception:
        pass

    # ── Tenant binding for this run's writes (WS-29 MT-1d / H4, slice 2 — DARK) ─
    # ``organization_id`` is stamped SERVER-SIDE by the gateway chat route from
    # the authenticated ``UserContext.organization_id`` — NEVER from
    # ``event_payload``, which is agent/client-visible and would be a tenant-
    # spoofing hole (R11, user_management_contract.md). Do NOT source the org
    # from ``event_payload`` here: ``_corr_user`` / ``_corr_source`` above read
    # the payload for correlation only, and the tenant deliberately does not.
    #
    # Two mechanisms, both dark this slice (no DB write is converted yet — the
    # refuse-on-missing behaviour lands with the write conversions behind
    # ``ACB_GRAPH_TENANT_BIND`` in later slices):
    #   1. ``_RUN_ORG[thread_id]`` — a plain dict the worker-thread writes read
    #      AFTER the ``loop.run_in_executor`` hop, where contextvars do not
    #      propagate (that hop is the whole reason this dict exists).
    #   2. ``bind_tenant(org)`` — so any async ``acb_common.tenant_session`` read
    #      on THIS run's own event loop resolves the tenant.
    _tenant_token = None
    # H-201 part 3: the org this run SET in _RUN_ORG, the only one it pops.
    _owned_org: str | None = None
    if organization_id:
        try:
            _owned_org = _claim_run_org(thread_id, organization_id)
        except RunTenantConflict as exc:
            # Before the generator's try, so undo what is bound so far: the
            # acting user and the run correlation.
            _unbind_run_identity(_identity_binding)
            _budget_stop.close_turn(_budget_turn)
            with contextlib.suppress(Exception):
                from acb_common import clear_run_context
                clear_run_context()
            _log.warning(
                "executor.run_tenant_conflict", agent=agent_name,
                thread_id=str(thread_id)[:40],
            )
            raise AgentRunError(
                str(exc), agent_name=agent_name, run_id=run_id, original=exc,
            ) from exc
        try:
            from acb_common.db import bind_tenant
            _tenant_token = bind_tenant(organization_id)
        except Exception:
            _tenant_token = None
    else:
        # No tenant resolved for this run. A chat run always has an authenticated
        # caller behind it, so this is a real plumbing gap; and the NON-chat
        # surfaces (email-automation, any source != "chat") are NOT wired to
        # thread org yet (slice 6). LOG the gap for EVERY source so both are
        # VISIBLE in logs (WS-29 slice 3, P1) — not refused (fail-closed refusal
        # is per-write, behind ACB_GRAPH_TENANT_BIND).
        _log.warning(
            "executor.run_missing_org",
            agent=agent_name, thread_id=thread_id, source=_corr_source,
        )
    # WS-29 slice 6a: sub-agent runs now inherit the parent's org (via the batch
    # path's organization_id, resolved by _resolve_sub_agent_org), and /copilot/
    # chat threads its org through run_detached. TODO(WS-29 slice 6b): email-
    # automation chat needs an RLS-scoped mailbox→org resolver. The WhatsApp
    # webhook has one since WS-20 WA-C1, and WA-C1b binds the other WhatsApp
    # paths. TODO(WS-29 slice 6c): the workflow cron
    # scheduler / orphan reconciler / schedule sweep resolve the owning record's
    # org and pass it into the batch path.

    # ── Live activity feed (E2): agent activation START ───────────────────────
    # Publish to the global bus so /observability shows this run the instant it
    # begins — across chat and every app. Best-effort; the matching END event is
    # emitted in the finally below. Duration is measured from here.
    import time as _time
    _activity_started = _time.monotonic()
    # Chat speed SPD-1: the ms of each setup step, up to the first request.
    _laps = _SetupLaps(_activity_started)
    try:
        from acb_common import publish_activity
        publish_activity(
            kind="agent", phase="start",
            agent=agent_name, run_id=run_id, thread_id=thread_id,
            user=(_corr_user or None), model=(model or None),
            source=_corr_source,
        )
    except Exception:
        pass

    # Tool-call activations (E2 granular observability): publish a kind:"tool"
    # event when the agent starts/finishes a tool so /observability can show the
    # EXACT tool on the agent's avatar. Best-effort; inherits agent/run context.
    def _emit_tool(_name: str, _phase: str) -> None:
        try:
            from acb_common import publish_activity
            publish_activity(
                kind="tool", phase=_phase, tool=_name,
                agent=agent_name, run_id=run_id, source=_corr_source,
            )
        except Exception:
            pass

    # ── Stream relay: tee all SSE events to Redis for reconnection support ─
    _relay_token = _stream_relay_thread_id.set(thread_id)
    # Cards are opt-in (see the docstring). Released in the same finally.
    from acb_skills.ask_tools import refuse_cards_for_run, release_cards_switch
    _cards_token = refuse_cards_for_run(not shows_cards)
    # WS-53 CRM-Q32-8: a fresh holder of the CRM questions that this run
    # asks, one object for the run, so a tool call in its own copy of the
    # context still counts. Released in the same finally.
    from acb_skills.crm_tools import open_asks_for_run, release_asks
    _asks_token = open_asks_for_run()
    # Task 3130: the write cards that a chat message of the member closed.
    # Released in the same finally.
    from acb_skills.ask_tools import open_closed_cards_for_run, release_closed_cards
    _closed_cards_token = open_closed_cards_for_run()
    # H-201 (§21.16): this run's artifact context lives in this token's scope.
    from acb_skills.write_artifact import (
        artifact_context,
        enter_artifact_context,
        reset_artifact_context,
    )
    # WS-43t2 (§15.9.5): a run that starts inside the artifact context of
    # another run is a delegation. Read it BEFORE this run opens its own. A
    # delegated run neither loads nor saves a native session.
    _delegated_run = bool(artifact_context().get("run_id"))
    # Task 3595 (PARK-LINE): the approved acts that ran in this reply. Only
    # a run that is not delegated opens the record, so a child run writes
    # into its parent's record. Released in the same finally.
    from acb_skills.ask_tools import release_approved_acts
    _approved_acts_token = _open_approved_acts(_delegated_run)
    # CRM-Q29: the member's own words of this turn, a source of the number
    # check. A delegated run takes its parent's words, never its payload.
    _member_words = _member_words_for_run(artifact_context(), event_payload)
    # WS-67 OA-1: the member's messages of the chat, for each delegated task.
    _member_turns = _member_turns_for_run(artifact_context(), event_payload)
    # WS-67 OA-4: a delegated run inherits its parent's kept corrections.
    _inherited_constraints = _inherited_chat_constraints(artifact_context())
    # TOF-2c: the surface of this run for the failure log. A delegated run
    # keeps the channel of the run that asked (tool_failure_log.md §4.2).
    _run_channel = failure_log.run_channel(
        artifact_context().get("channel"), _corr_source, agent=agent_name,
    )
    _artifact_token = enter_artifact_context()
    # H-236: decide this run's no_egress ONCE, before anything can fail, and
    # bind it. A covered agent's run is a covered run, whatever its parent.
    from acb_skills.write_artifact import artifact_context as _ctx_now
    from acb_skills.write_artifact import derive_artifact_context as _derive_ctx
    _stream_no_egress = _run_no_egress(agent_name, _ctx_now(), organization_id)
    # RX-1 (D169): a covered run keeps H-236 as it was, down the whole chain.
    _stream_cover = _covered_chain(agent_name, _ctx_now(), organization_id)
    _stream_marked = await _chat_marked(
        {**dict(_ctx_now()), "session_id": thread_id or run_id, "batch_thread": _batch_thread},
        organization_id)
    # SHARE-1c-5: the ONE object of the run, from the parent for a delegated run.
    # It goes in here, before the pack step, and again in the bind below, also
    # when no pack applies.
    from acb_skills import shared_app_text
    _shared_text = shared_app_text.run_binding(_ctx_now())
    _derive_ctx(
        no_egress=_stream_no_egress, covered_chain=_stream_cover, chat_marked=_stream_marked,
        batch_chain=_batch_chain, **_shared_text)
    if _stream_no_egress:
        _remember_no_egress_run(run_id)
    # WS-67 OA-7c (§4.2.2): layer (a) of the tool packs. The read of the
    # sticky packs starts as the FIRST statement of the main try below, so its
    # finally cancels it on every early end (fix round 2). The tenant is bound
    # above. None when packs are off, so no pack state is read.
    _pack_task: asyncio.Future[Any] | None = None
    _pack_apply: Any = None
    # Expose the run's model so sub-agents inherit the parent tier. Seed with the
    # raw requested model now; refined to the fully-resolved tier once known.
    _model_token = _active_run_model.set((model or "").strip() or None)
    # WS-63 PZ-2: the run boundary's solo-room bit. Released in the same finally.
    _solo_token = _bind_solo_room(solo_room)
    _org_room_token = _bind_org_room(solo_room, org_room)
    # WS-63 PZ-6a: the profile writes open only for a solo room, a verified
    # member and a run with no no_egress. A delegated run passes no
    # solo_room, so it binds False. Released in the same finally.
    _writes_token = _bind_profile_writes(
        solo_room is True and bool(_verified_run_member()) and not _stream_no_egress)
    # WS-45 S2: the run's tier policy. Set after the load, for a covered
    # agent only. None everywhere else.
    _tier_run: Any = None
    _relay_mark_inactive = None  # type: ignore[assignment]
    _relay_mark_active = None  # type: ignore[assignment]
    _relay_register_live = None  # type: ignore[assignment]
    _relay_unregister_live = None  # type: ignore[assignment]
    with contextlib.suppress(Exception):
        from orchestrator.stream_relay import (
            mark_active as _relay_mark_active,
            mark_inactive as _relay_mark_inactive,
            register_live_run as _relay_register_live,
            unregister_live_run as _relay_unregister_live,
        )
    # H-201 part 3: the relay mark and the RUN_STARTED yield run INSIDE the
    # main try below. A consumer that closes the stream at the first event, or
    # a cancel at the await, must still reach the finally, or this run's
    # _RUN_ORG entry leaks and no later run pops it.

    # Cross-worker HITL delivery (P1-2): register a "respond_input" applier so a
    # user's ask_user answer that arrives on a DIFFERENT worker is relayed here
    # (this worker owns the parked Future) and resolves it.  resolve_user_input
    # is keyed by request_id, so the applier just forwards.  Unregistered in the
    # finally alongside the relay tokens.
    try:
        from orchestrator.stream_relay import (
            register_control_command as _register_ctl,
        )

        # Task 4348 slice 2b-1: the run's server-side org, so an answer of
        # another org never reaches this run's question.
        _register_ctl(
            thread_id, "respond_input", _respond_input_applier(thread_id),
            organization_id=organization_id,
        )
    except Exception:
        pass

    # ── Resolve agent metadata ──────────────────────────────────────────────
    _registry_repo_name: str | None = None
    _registry_local_path: str | None = None
    _agent_runtime: str = "maf"
    try:
        from gateway.routes.agent import _AGENT_REGISTRY
        from gateway.routes.agent import _load_dynamic_agents
        _all = _load_dynamic_agents() + _AGENT_REGISTRY
        entry = next((e for e in _all if e["name"] == agent_name), None)
        if entry:
            raw = entry.get("repo_name") or ""
            # Pass the full org/repo slug — load_agent splits when needed
            _registry_repo_name = raw if raw else None
            _registry_local_path = entry.get("local_path")
            _agent_runtime = entry.get("agent_runtime", "maf")
    except ImportError:
        pass

    # B6 Phase-5 Tier 0: initialised here so the finally can always restore,
    # even if load_agent / build_integrations raises before creds are injected.
    _integration_env_token: IntegrationEnvToken = None
    # WS-8c: the MCP tools and clients this run opened. The finally closes
    # each one, however the run ends.
    _mcp_opened: list[Any] = []
    # Chat speed: the run's tier question, started early (see below). The
    # finally cancels it when the run ends before it is awaited.
    _tier_task: asyncio.Future[Any] | None = None
    # Chat speed (2026-10-30): the same task while a parallel start waits for
    # its answer, else None. The Tier 1 loop settles it (§4.3).
    _par_task: asyncio.Future[Any] | None = None
    # Chat speed SPD-1 part 2: the reads that start beside the load. The
    # finally cancels what the run did not await.
    _early: _EarlyReads | None = None
    # PZ-20b: the "used your profile" mark, held until the first output. The
    # Tier 1 path fills it after its compose step, and Tier 2 keeps it.
    _mark = _ProfileMarkHold()
    # WT-4: the pack-switch event, held with the profile mark (see below).
    _pack_switch: dict[str, Any] | None = None
    # STU-J3b-2a: the build scope of a Studio turn (`_open_build_scope`).
    # Closed in the same finally, so the key ends with the run.
    _build_stack = contextlib.ExitStack()

    try:
        # WS-67 OA-7c: the read of layer (a) runs beside the load, and the
        # apply awaits it. Inside the try, so a raise cannot leave it running.
        _pack_task = _start_pack_turn(
            agent_name, organization_id, thread_id, member=_corr_user,
            delegated=_delegated_run, solo_room=solo_room,
            batch_thread=_batch_thread, shows_cards=shows_cards,
            # RESUME-2a review, P1-B: the pack of the stored tool, from the
            # server's kwarg only (R11).
            resume_tool=_resume_tool_name(resume_call),
        )
        if _relay_mark_active is not None:
            with contextlib.suppress(Exception):
                # The SAME run that run_detached just marked: keep the actor,
                # source and floor it wrote (the #791 review P1).
                await _relay_mark_active(
                    thread_id, keep_run_facts=True, organization_id=organization_id,
                )
        # The org's live-run index (/chat/active-sessions), for a run that no
        # run_detached wraps. Server-side org and member only, never the body.
        if _relay_register_live is not None and thread_id:
            with contextlib.suppress(Exception):
                await _relay_register_live(
                    thread_id, organization_id=organization_id,
                    actor=session_user, token=run_id,
                    # The SAME run: keep the startedAt and runId that
                    # run_detached wrote. Only the token changes.
                    run_id=run_id, keep_run_facts=True,
                )

        # Fresh per-thread emit ordinal for this run (P1-5): the stream was just
        # reset, so the next event emitted is entry #1 in Redis.
        _thread_emit_seq[thread_id] = 0

        # Emit RUN_STARTED immediately so the UI can show ThinkingContainer at once.
        # RESUME-2b (review round 2, P2-a): the start of a SAME-reply run
        # (case A) carries `resumed`. It goes on in the parked run's stream
        # with the SAME run id, so only the mark tells part one's start from
        # a continuation's start (`stream_relay.parked_end_of`,
        # `chat_fold.same_reply_events`). A case B run starts a stream of its
        # own, so it is not marked. The flag comes from the server's kwarg
        # only (R11). Any other run sends the bytes of before.
        yield _sse({"type": "RUN_STARTED", "runId": run_id, "threadId": thread_id,
                    **({"resumed": True} if _same_reply_run(resume_call) else {})})
        _laps.lap("start")
        # CS-3a: the setup starts now, so the first phase goes, before the
        # load, the tier wait, the session load and the compose. The run's org
        # is bound above. A direct yield, never _nq: the phase is no output.
        _phases = _RunPhases.for_run()
        _phase_line = _phases.line(_run_phase.GATHERING)
        if _phase_line:
            yield _phase_line
        # Task 5843: the step lines of this run (CHAT_STEP_NARRATION_ORGS).
        # ONE decision. It sends the label event now, and the bind below
        # gives the per-turn context its rule. A direct yield, never _nq: the
        # label is no output. With the flag off, no byte changes.
        _narrate = _step_narration_slot(
            agent_name, organization_id=organization_id,
            delegated=_delegated_run, shows_cards=shows_cards,
            batch_thread=_batch_thread,
        )
        if _narrate:
            yield _sse(_step_narration.narration_event())

        # §15.4: refused as absent unless a first-party admin runs it. The
        # RUN_ERROR then reads like an agent that cannot load.
        await _assert_may_run_agent(agent_name)
        _laps.lap("access")
        # WS-61 KB-4a: the orchestrator's Knowledge index block is read
        # before the per-turn context, because sync code builds that context.
        # SPD-1 part 2: it starts here with two other reads, beside the load,
        # and `_early.settle()` awaits it before the first reader.
        # HRD-11a: the item in focus of this chat. Its one Redis read starts
        # here too, only for a run of _chat_focus_slot (CHAT_FOCUS_ORGS).
        _focus_slot = _chat_focus_slot(
            agent_name, organization_id=organization_id, thread_id=thread_id,
            delegated=_delegated_run, shows_cards=shows_cards,
            batch_thread=_batch_thread,
        )
        _early = _EarlyReads.start(
            agent_name, no_egress=_stream_no_egress, focus_slot=_focus_slot)
        _laps.lap("early_start")
        with await _load_agent_off_loop(
            agent_name,
            run_id=run_id,
            repo_name=_registry_repo_name,
            local_path=_registry_local_path,
        ) as loaded:
            _laps.lap("load")
            mandatory = loaded.config.get("integrations", [])
            optional = loaded.config.get("optional_integrations", [])
            # One access lookup for the run. The integrations below and the
            # MCP servers of a native agent (WS-8c) read the same answer.
            _authorizer = await _integration_authorizer(
                event_payload, thread_id, session_user=session_user,
            )
            _laps.lap("authorizer")
            # Filter BEFORE the env injection below, so a credential the
            # acting member may not use never enters the run's environment at
            # all — not merely absent from state["integrations"].
            integrations, integration_warnings = build_integrations(
                mandatory, optional, settings,
                is_authorized=_authorizer,
            )
            # B6 Phase-5 Tier 0: scope creds to this run; token restored in the
            # finally below so they don't linger in the shared process env.
            _integration_env_token = _bind_run_credentials(integrations)
            agents = loaded.build_agents()
            # Honour .github/agents/<name>.agent.md (Copilot SDK definition):
            # override instructions + capture model, BEFORE tool injection so
            # the platform-tools addendum appends on top of the authored body.
            _agent_md_spec = _apply_agent_md_overrides(
                agents, loaded.agent_dir, agent_name,
            )
            _laps.lap("build")
            # WS-67 OA-7c: the packs of this turn go in here, BEFORE
            # `_inject_agent_tools`. Each pack tool carries `__cc_gated__`, so
            # the injection gates none twice. The build reads the server's
            # run context: the bound tenant, the chat, the member and the H-236
            # answer. Each run builds its packs again (condition 1).
            _pack_ctx = {**dict(_ctx_now()), "run_id": run_id,
                         "session_id": thread_id or run_id, "agent_name": agent_name,
                         "member": _corr_user, "batch_thread": _batch_thread,
                         "no_egress": _stream_no_egress}
            # WS-STU I10c-1: the skills that a broken connection of the
            # member kept out of this turn go in a holder, also when no pack
            # loads. The bind below puts them in the run binding.
            # WS-STU BRAIN-1: the index of the member's apps, in the same way.
            from orchestrator import _app_index
            from orchestrator._tool_injection import skill_reconnect_scope

            with skill_reconnect_scope() as _skill_reconnect, _app_index.scope() as _apps:
                _pack_apply = await _apply_pack_turn(
                    _pack_task, agents, _pack_ctx,
                    agent_name=agent_name,
                    tool_scope=_merged_tool_scope(
                        loaded.config.get("tool_scope") or None, _agent_md_spec,
                    ),
                    agent_config=loaded.config,
                    is_authorized=_authorizer,
                )
            # WT-4: the switch line, read-only on the hold mark.
            _pack_switch = await _pack_switch_event(
                _pack_task, _pack_apply, _pack_ctx, agent_name=agent_name)
            _laps.lap("packs")
            _apply_own_tool_scope(
                agents, loaded.config.get("own_tool_scope") or None,
            )
            # CRM-C7: no CRM record write in Mirror mode, read as the member.
            await _drop_mirror_record_writes(agents)
            _laps.lap("crm_mirror")
            _own_tools = _count_agent_tools(agents)  # WS-8o
            _run_tools = _inject_agent_tools(
                agents,
                # .agent.md's VS Code tools widen (never narrow) the scope, so a
                # declared capability like `codebase` resolves to a real tool.
                tool_scope=_merged_tool_scope(
                    loaded.config.get("tool_scope") or None, _agent_md_spec,
                ),
                agent_name=agent_name,
                agent_config=loaded.config,  # floor_opt_out, and the D85 seam
                no_egress=_stream_no_egress,  # H-236
                # HRD-14b: only a top-level streamed run gets the paste frame.
                # A delegated run's input is a task that a model wrote.
                paste_frame=not _delegated_run,
                # FORGE-W4: only the member's own chat starts a coding agent.
                member_chat=not _delegated_run,
            )  # inject call_agent / call_agent_background
            _laps.lap("inject")
            # CRM-Q32-5: the CRM facts block, read as the member.
            # CRM-Q32-8: the holder of this run learns whether the run still
            # holds the reply of a question card (`mark_run`).
            _run_tools = await _add_crm_facts_block(
                agents, _run_tools, no_egress=_stream_no_egress, mark_run=True,
                facts=_early.crm_facts)
            _laps.lap("crm_facts")
            _log_agent_tools_resolved(agent_name, agents, _own_tools)
            agents = _log_request_tools_view(agents, agent_name)
            if _pack_apply is not None:
                # WS-67 OA-7c: the true tool count beside the estimate of the
                # cap. Pack names stay out of `_run_tools` (OA-9c reads the
                # record of the packs instead).
                _log_pack_request_tools(agents)
            # Inject MCP servers from the registry into every agent at runtime.
            # H-236: an MCP server reaches outside the platform, so a
            # no_egress run gets none. WS-8c: the org is the gateway's
            # server-side stamp (never the payload), a native agent's servers
            # pass the run's grant check, and the finally closes them.
            # MCP-NC1 (amends H-299): in a VERIFIED member's run, an MCP tool
            # that can change data runs with no card. A run with no member
            # (no authority), a body's claim of a member, or a batch run has
            # nobody behind it, so such a tool is refused there.
            # B1b-6 S4: a tool that a kept skill brings runs only when its LIVE
            # item hashes to the approval, with the cleaned cached text.
            from orchestrator._tool_injection import skill_mcp_pins

            _skill_pins = skill_mcp_pins(_pack_apply)
            _api_names: frozenset[str] = frozenset()
            for _a in agents if not _stream_no_egress else []:
                await _inject_mcp_servers(
                    _a, agent_name,
                    organization_id=organization_id,
                    is_authorized=_authorizer,
                    opened=_mcp_opened,
                    member_present=_authorizer is not None and not _batch_thread
                    and bool(_verified_run_member()),
                    skill_pins=_skill_pins,
                    # LNK-OPEN-k: the session that bind_artifact_context
                    # names below. A link row marks it at the attach.
                    session_ctx={"session_id": thread_id or run_id,
                                 "batch_thread": _batch_thread},
                )
                # API-4 (api_connections.md §2.4): the shared API tools, with
                # the same org and grant check. It needs a verified member, and
                # it attaches nothing in a batch run.
                _api_names |= await _inject_api_connections(
                    _a, agent_name,
                    organization_id=organization_id,
                    is_authorized=_authorizer,
                    batch_thread=_batch_thread,
                    no_egress=_stream_no_egress,
                )
            # API-10c-S (task 5435): the API tools that attached join
            # `run_tools`, so a spawn job may name them (`parse_jobs`).
            _run_tools = frozenset(_run_tools) | _api_names
            if _pack_apply is not None and agents:
                # TOF-5a-1: a skill whose MCP server did not attach is a log
                # line. TOF-5a-2 closes the gap.
                from orchestrator._tool_injection import _log_skill_mcp_unattached

                _log_skill_mcp_unattached(_pack_apply, agents[0])
            _laps.lap("mcp")

            # Per-session workspace override (Custom Apps builder sessions):
            # resolved once here, reused for the artifact context and the
            # Copilot working directory below so both stay consistent.
            _session_ws = _session_workspace_override(thread_id, loaded.config)

            # Tenant partition for a personal/team agent ('' = shared). Must
            # resolve BEFORE the artifact context, the visible-folder mkdir
            # and the rehydrate below — all three must agree on the same
            # directory, or one person's files surface in another's run.
            _agent_instance = _own_instance(
                loaded.config, agent_name, _corr_user, event_payload,
            )
            # Attribution (WS-6a): every log line and every model activation
            # from here on carries the partition this run is executing in, and
            # the presence snapshot published at start (which predates the
            # load, so it has no instance) is patched to match.
            _bind_run_instance(_agent_instance, run_id)
            _bind_run_app(loaded.config)
            # H-201 part 3: a shared agent works in its tenant dir. The tenant
            # is the run binding, never the event payload. No tenant raises
            # RunWorkspaceRefused, which ends the run with a RUN_ERROR.
            _run_org = organization_id or _current_run_org()
            _effective_ws, _store_instance = _resolve_run_workspace(
                loaded.agent_dir, loaded.config,
                session_override=_session_ws,
                instance=_agent_instance,
                organization_id=_run_org,
            )
            _git_dir = _git_dir_for(
                loaded.agent_dir, _effective_ws, _store_instance,
            )
            # H-363: the HEAD before this turn, for every tier. The end-of-turn
            # push step pushes only the commits after it.
            _run_base_head = await _get_current_head(_git_dir) if _git_dir else ""
            _laps.lap("workspace")
            # H-201 (§21.16): a shared run's partition is its tenant key,
            # o:<org>, which exists only now. Stamp it, so the logs and the
            # presence snapshot show where this run works.
            if _store_instance != _agent_instance:
                _bind_run_instance(_store_instance, run_id)

            # Set write_artifact context so the tool knows which session to
            # report files to and where the workspace root lives.
            # H-201: THIS run's own ContextVar value. A concurrent run in the
            # same process cannot see it or change it. The token taken at the
            # top of this generator restores the earlier value in the finally.
            from acb_skills.write_artifact import bind_artifact_context
            bind_artifact_context(
                session_id=thread_id or run_id,
                agent_name=agent_name,
                run_id=run_id,
                workspace_root=_effective_ws,
                member_message=_member_words,  # CRM-Q29
                member_turns=_member_turns,  # WS-67 OA-1
                **_inherited_constraints,  # WS-67 OA-4
                batch_thread=_batch_thread,  # H-227
                batch_chain=_batch_chain,  # task 6820
                # The blob-store partition every write-through must carry —
                # keeping disk and store on the SAME tenant key (migration
                # 136). A shared agent's tenant dir carries o:<org>.
                instance=_store_instance,
                # The member a delegated run inherits (P2-c): the session's
                # member, else the claim, as `_run_member` resolved it.
                member=_corr_user,
                # Declared+resolved integrations for this run — read by
                # list_integrations (discoverability) and code_tools
                # (_script_env grants a script exactly these creds).
                integrations=sorted(integrations),
                integration_warnings=dict(integration_warnings),
                gateway_url=str(
                    getattr(settings, "gateway_base_url", "http://127.0.0.1:8000")
                ),
                # GATEWAY_INTERNAL_TOKEN only, with no LLM-key rung (WS-24b).
                gateway_token=internal_service_token(),
                # D85, two halves. ``shell_tools_withheld``: the injected
                # shell tools are withheld (a cover may lift it).
                # ``host_shell_refused``: the Copilot CLI's own shell, which
                # runs on the host, is refused (a cover never lifts it).
                shell_tools_withheld=bool(_withheld_shell_tools(
                    agent_name, loaded.config,
                )),
                host_shell_refused=_host_shell_refused(
                    agent_name, loaded.config,
                ),
                # The push gate (2026-10-19): may this member push agent
                # code? From the run binding. Fence:
                # test_chat_autopush_reviewer_gate.py.
                agent_push_allowed=await _agent_push_binding(
                    _host_shell_refused(agent_name, loaded.config),
                ),
                # H-236: False for a top-level run. A covered run does not
                # bind True for itself: its delegations compute it from
                # covers(), and the sandbox middleware withholds its own.
                no_egress=_stream_no_egress,
                covered_chain=_stream_cover,
                chat_marked=_stream_marked,
                # WS-45 S1: the effort mode, so the System-1 `decide` reads
                # its threshold from the run binding (ai_tier_routing.md §5).
                think_mode=think_mode or "auto",
                # The run's platform tools after every narrowing, for
                # ``write_artifact.run_holds_tool`` (§14.10).
                run_tools=_run_tools,
                # TOF-2c: the surface that a failure record of this run takes.
                channel=_run_channel,
                **_shared_text,  # SHARE-1c-5: also with no applied pack
            )
            if _pack_apply is not None:
                # WS-67 OA-7c: the bind above replaced the context, so the
                # run key of the pack calls and the record of the packs go in
                # now, before any tool can run. A delegated run drops both.
                _derive_ctx(**_pack_apply.context())
                # STU-J3b-2a: a Studio turn sends `X-CC-Build` on each model
                # call, so the Console can stop the build at its cap.
                await _open_build_scope(
                    _build_stack, _pack_apply, _caller_thread_id,
                    delegated=_delegated_run)
            # WS-STU I10c-1: the skills to reconnect, with or without a pack
            # apply. No entry adds no key (``_skill_reconnect_block``).
            from orchestrator._tool_injection import skill_reconnect_binding

            _derive_ctx(**skill_reconnect_binding(_skill_reconnect), **_app_index.binding(_apps))
            # Task 5843: the decision of the label event above, bound with
            # this run's id. The bind above replaced the context, so it goes
            # in now. `_step_narration_block` reads it. Off: no key.
            if _narrate:
                _derive_ctx(**{_STEP_NARRATION_KEY: run_id})
            _laps.lap("bind")

            # Chat speed (2026-10-25): the tier question asks System 1, and it
            # took 1.3 to 3.0 s in production. Its inputs are final once the
            # run is bound, so it starts here and runs beside the email
            # context, the rehydrate and the skills step below. The tier site
            # awaits it, as before. The finally cancels it on an early end.
            def _ask_run_tier(_ag: Any) -> Any:
                return _tier_policy_for_run(
                    agent_name, _ag,
                    run_id=run_id, thread_id=thread_id, model=model,
                    think_mode=think_mode, event_payload=event_payload,
                    config=loaded.config,
                    agent_md_model=(
                        (_agent_md_spec.model or "").strip()
                        if _agent_md_spec is not None else ""
                    ),
                    is_copilot=_is_copilot_built(_ag, _agent_runtime),
                    # The member's own turn: read the effort from their words.
                    effort_from_text=True,
                    # WS-67 OA-7f: the packs that layer (a) did not load.
                    pack_offer=_pack_loader_offer(_ag),
                    # Task 3592: `waited_ms` counts from `_tier_wait.start()`.
                    wait=_tier_wait,
                )

            _tier_wait = _TierWait()

            if agents:
                _tier_task = asyncio.ensure_future(_ask_run_tier(agents[0]))
            # SPD-1 part 2: the knowledge index and the mailbox list that
            # started beside the load are in their caches before any reader.
            await _early.settle()
            _laps.lap("early_reads")
            # §7.1.1: the mailboxes and the email working set of this chat,
            # read now that the session is bound, for the sync context.
            await _prime_email_context(agent_name)
            _laps.lap("email_context")
            # WS-67 OA-4: this chat's kept corrections and limits, beside the
            # working set, for the sync context and each delegated task.
            await _prime_chat_constraints(agent_name)
            _laps.lap("constraints")
            # HRD-11a: bind the item in focus that the early read found, for
            # the sync context and the writes of this turn. With the flag off
            # there is no slot, and this binds nothing.
            await _prime_chat_focus(_focus_slot, _early.focus)
            _laps.lap("focus")
            # MEM-11: the guidance of the task in focus, read as the member
            # through the reader of the MCP edge. With the flag off, or no
            # task in focus, this binds nothing.
            await _prime_chat_guidance(agent_name)
            _laps.lap("guidance")
            # MEM-10: the member's own glossary terms of the run's org, read
            # through the reader of the Notes route. With the flag off, or a
            # shared room, this binds nothing.
            await _prime_chat_glossary(agent_name)
            _laps.lap("glossary")
            # PZ-57b: the topics that the member watches, read through the one
            # reader of the concerns. Only the member's own web chat. With the
            # flag off, a shared room, a batch or a delegated run, this binds
            # nothing.
            await _prime_chat_concerns(
                agent_name, delegated=_delegated_run, shows_cards=shows_cards,
                batch_thread=_batch_thread,
            )
            _laps.lap("concerns")
            # WS-63 PZ-34 (§15.4): the briefing of the member's other chats,
            # bound for this run only, for the sync context. A delegated, a
            # batch or a card-less run (WhatsApp) gets none. One second at
            # most, and a fault costs the block, never the turn.
            await _prime_member_briefing(
                agent_name, organization_id=organization_id, thread_id=thread_id,
                delegated=_delegated_run, shows_cards=shows_cards,
                batch_thread=_batch_thread,
            )
            _laps.lap("briefing")
            # PZ-39: whether this turn opens a conversation, from the stored
            # rows of this chat. A fault costs the greeting, never the turn.
            await _prime_greet_due(
                agent_name, organization_id=organization_id, thread_id=thread_id,
                delegated=_delegated_run, shows_cards=shows_cards,
                batch_thread=_batch_thread, turn_ids=turn_row_ids,
            )
            # WS-63 PZ-43 (§16.6): the member's birthday, festivals and work
            # anniversary, for the sync context. Dark behind CELEBRATIONS_ORGS.
            await _prime_celebrations(
                agent_name, organization_id=organization_id, thread_id=thread_id,
                delegated=_delegated_run, shows_cards=shows_cards,
                batch_thread=_batch_thread,
            )
            # Task 3594: the sent acts of this chat, from the card record, for
            # the sync context. Dark behind CHAT_CARD_RECORD_ORGS. One second
            # at most, and a fault costs the line, never the turn.
            await _prime_sent_acts(
                agent_name, organization_id=organization_id, thread_id=thread_id,
                delegated=_delegated_run, batch_thread=_batch_thread,
            )
            try:
                # Ensure the three visible workspace directories exist so the
                # Files Viewer sidebar shows them even before the agent writes
                # its first artefact.
                _ws_root = Path(_effective_ws)
                for _d in ("inputs", "outputs", "agent-data"):
                    (_ws_root / _d).mkdir(parents=True, exist_ok=True)
            except Exception:
                pass

            # Rehydrate durable folders from the authoritative blob store before
            # the agent runs (store is source of truth). Best-effort. The
            # instance selects WHICH partition — restoring the shared one into
            # a tenant dir would put other people's notes in this run. A
            # session-override run keeps restoring into the agent's own dir
            # (never the app workspace), exactly as before.
            # H-201 part 3: a shared agent restores o:<org>, and this tenant's
            # older '' rows, into its tenant dir. Never into the clone.
            try:
                from acb_memory import rehydrate_workspace
                _rt = _rehydrate_target(
                    loaded.agent_dir, _agent_instance, _run_org,
                )
                if _rt is not None:
                    await rehydrate_workspace(
                        agent_name, _rt[0], instance=_rt[1],
                        organization_id=_run_org, legacy_instance=_rt[2],
                    )
            except Exception:
                pass
            _laps.lap("rehydrate")

            # Skills-as-an-index bodies (QM-2) — see the MAF path above for
            # why this sits after the rehydrate. No-op while the switch is off.
            materialize_skill_bodies_for_agent(
                agent_name, _effective_ws,
                tool_scope=_merged_tool_scope(
                    loaded.config.get("tool_scope") or None, _agent_md_spec,
                ),
                agent_config=loaded.config,
            )
            _laps.lap("skills")

            if not agents:
                raise ValueError(f"Agent {agent_name!r}: build_agents() returned empty list.")

            agent = agents[0]

            # Detect Copilot-SDK-backed agents by capability, NOT the registry
            # runtime label. An agent built with GitHubCopilotAgent but
            # declared runtime "maf" (task-manager's config.json says "maf",
            # and apis-config was one until 2026-10-03) still needs BYOK
            # provider routing, or
            # agent.run() opens a NATIVE Copilot session (→ 402). The label
            # still counts too: "github-copilot" forces this path even for a
            # genuine MAF agent, which has no ``_default_options``, and the
            # BYOK block below then fails on it. Computed BEFORE session
            # restore so every session-continuity gate below keys on
            # capability too — gating on the label made mislabeled Copilot
            # agents silently skip session resume (re-injecting history every
            # turn) and the ask_user/working_directory wiring (audit
            # follow-up, 2026-07-22).
            _is_copilot_sdk = _is_copilot_built(agent, _agent_runtime)
            # WS-43h (review P3): the runtime of THIS run, from the built
            # object, for the log lines. The label can differ: app-builder
            # is labelled "maf", and its factory builds a Copilot agent for
            # an org outside `app_builder:<org>`.
            _run_runtime = "github-copilot" if _is_copilot_sdk else "maf"
            # WS-43t2: the stored session of a native run. Tier 1 loads it,
            # and Tier 2 reuses it when Tier 1 fails before any output.
            _session_turn: Any = None

            # ── Session continuity: restore Copilot SDK session if available ─
            # Storing the service_session_id allows MAF's _get_or_create_session
            # to call resume_session() instead of create_session(), maintaining
            # server-side conversation state across browser restarts.
            _copilot_session_id: str | None = None
            if _is_copilot_sdk and thread_id:
                _copilot_session_id = _get_stored_session_id(thread_id)
                if _copilot_session_id:
                    _log.debug("executor.session_restore",
                               thread_id=thread_id,
                               copilot_session=_copilot_session_id[:12])

            # Install the permission handler of each GitHubCopilotAgent before
            # ANY execution path (B6). It ALWAYS carries the D85 shell guard,
            # also when the agent's factory set its own handler.
            for _a in agents:
                _install_copilot_permission_handler(_a)

            # ── BYOK early detection (must happen BEFORE tier selection) ────
            # When a LiteLLM model is requested (contains '/' or starts with
            # 'tier') AND the agent uses the GitHub Copilot SDK runtime, the
            # BYOK provider must be configured on the agent before any MAF
            # streaming path runs — otherwise the Copilot SDK session will
            # reject the unknown model name.
            #
            # Model priority:
            #   1. Request ``model`` parameter (explicit user override)
            #   2. Global ``copilot_chat_model`` setting (env / .env)
            #   3. Agent's ``model_tier`` from config.json (per-agent default)
            #
            # WS-45 S2 (D90): an agent that AI_TIER_ROUTING covers takes its
            # tier from the policy instead, and ignores 1 and 2. None for
            # every other agent, so this block runs as before.
            _tier_wait_started = time.monotonic()
            # Chat speed (2026-10-30, ai_tier_routing.md §4.3): with
            # AI_TURN_KIND_PARALLEL on, a native agent of the member's own
            # stream does not wait. The run starts as a provisional `chat`
            # turn, and the Tier 1 loop takes the answer (`_par_task`). The
            # one yield lets an answer that needs no request (a short
            # message, Max, a pinned tier) settle first. Flag off: the
            # await below, as before.
            if (
                _tier_task is not None and not _is_copilot_sdk
                and not _delegated_run and hasattr(agent, "run")
                and _turn_kind_parallel(agent_name)
            ):
                await asyncio.sleep(0)
                if not _tier_task.done():
                    _tier_run = _provisional_tier_policy(
                        agent_name, agent, run_id=run_id, thread_id=thread_id,
                        think_mode=think_mode, event_payload=event_payload,
                        config=loaded.config,
                        agent_md_model=(
                            (_agent_md_spec.model or "").strip()
                            if _agent_md_spec is not None else ""
                        ),
                    )
                    if _tier_run is not None:
                        _par_task = _tier_task
            if _par_task is None:
                # Task 3592: the run waits here, so `waited_ms` counts from now.
                _tier_wait.start()
                _tier_run = await (
                    _tier_task if _tier_task is not None else _ask_run_tier(agent)
                )
            # WS-67 OA-7f: layer (c). The packs that System 1 asked for load
            # before the first model request, through the guarded builder.
            _apply_turn_pack_items(agents, _tier_run)
            _laps.lap("tier_wait")
            # Chat speed: the setup of the run, up to the first model request.
            # `tier_wait_ms` is what the tier question still cost after the
            # overlap. Fence: tests/unit/test_chat_speed_slice2.py.
            _log.info(
                "executor.run_setup_ms", agent=agent_name, run_id=run_id,
                setup_ms=round((time.monotonic() - _activity_started) * 1000),
                tier_wait_ms=round((time.monotonic() - _tier_wait_started) * 1000),
                **({"tier_parallel": True} if _par_task is not None else {}),
            )
            # Owner, 2026-10-07: a covered chat sends `think_mode` "auto", and
            # the member's words may raise it to `thinking`. The run then
            # takes that effort everywhere `think_mode` reaches: the reasoning
            # effort below, and the bound context that the System-1 threshold
            # and a sub-agent read. None, or the same effort, changes nothing.
            if _tier_run is not None:
                from acb_skills.tier_policy import normalise_effort as _norm_effort

                if _tier_run.effort != _norm_effort(think_mode):
                    think_mode = _tier_run.effort
                    _derive_ctx(think_mode=think_mode)
            _requested_model_early = (model or "").strip()
            _configured_model_early = (
                getattr(settings, "copilot_chat_model", "") or ""
            ).strip()
            _agent_model_tier = (
                loaded.config.get("model_tier") or ""
            ).strip()
            # .github/agents/<name>.agent.md model wins over config.json's
            # model_tier (the repo's authored choice) but never over an
            # explicit request/global override, keeping BYOK routing intact.
            _agent_md_model = (
                (_agent_md_spec.model or "").strip()
                if _agent_md_spec is not None
                else ""
            )
            _final_model_early = (
                _requested_model_early
                or _configured_model_early
                or _agent_md_model
                or _agent_model_tier
            )
            if _tier_run is not None:
                _final_model_early = _tier_run.run_tier()
            # BYOK-by-default: route every Copilot SDK agent through the LiteLLM
            # gateway and normalise any bare/empty model to the default tier.
            _final_model_early, _is_byok_early = _byok_default_model(
                _final_model_early, settings,
            )
            # Refine the run's model ContextVar to the fully-resolved tier so
            # sub-agents spawned during this run inherit it (call_agent etc.).
            # WS-45 S2: a covered run publishes the agent's DEFAULT tier, not
            # the turn's tier. A sub-agent has no policy of its own until S4,
            # and a code turn would put every request of a fan-out on
            # tier-powerful.
            if _tier_run is not None:
                _active_run_model.set(_tier_run.default)
            elif _final_model_early:
                _active_run_model.set(_final_model_early)
            _byok_provider_early: dict[str, Any] | None = None
            _byok_model_id_early = _final_model_early
            if _is_byok_early and _is_copilot_sdk:
                _gw_base = (
                    getattr(settings, "litellm_base_url", "")
                    or "http://127.0.0.1:8080"
                ).rstrip("/")
                # A /v1 call, so the LLM API key and NEVER the identity token
                # (`Settings.llm_api_key`, the key of _model_resolution).
                # require_llm_api_auth accepts it. WS-24b removed the
                # identity token from this provider config.
                _gw_key = (
                    getattr(settings, "llm_api_key", "")
                    or getattr(settings, "litellm_master_key", "")
                    or "sk-local"
                ).strip()
                _byok_provider_early = {
                    "type": "openai",
                    "base_url": f"{_gw_base}/v1",
                    "api_key": _gw_key,
                }
                agent._default_options["provider"] = _byok_provider_early
                agent._default_options["model"] = _byok_model_id_early
                _log.info(
                    "executor.copilot_maf_byok_early",
                    agent=agent_name,
                    runtime=_run_runtime,
                    model=_byok_model_id_early,
                    base_url=_gw_base,
                )
            elif _final_model_early and _is_copilot_sdk:
                agent._default_options["model"] = _final_model_early
            elif _final_model_early and not _is_copilot_sdk:
                # Native MAF agent (e.g. email-assistant, orchestrator): make it
                # honour the resolved tier via default_options["model"] — the
                # Tier-1 stream_agent_response path otherwise keeps the build-time
                # client model and silently ignores the requested tier.
                try:
                    _apply_model_for_maf_agent(
                        agent, _final_model_early, settings,
                    )
                    _log.info(
                        "executor.maf_model_override",
                        agent=agent_name,
                        runtime=_run_runtime,
                        model=_final_model_early,
                    )
                except Exception:
                    pass
            # WS-45 S2 (§4.5): a Copilot SDK agent cannot switch per request,
            # so it keeps the turn's tier for the whole run. Log it and tell
            # the chat once. A native agent's middleware does it per request.
            if _tier_run is not None and _is_copilot_sdk:
                yield _sse(_tier_run.announce_run())

            # ── Reasoning depth (chat UI "thinking" toggle) ─────────────
            # Applied at the SAME seam as the model, and to every agent this
            # run loaded, so a named agent honours the toggle on either
            # runtime.  Until now this was handled only on /copilot/chat, so
            # the control silently did nothing for named agents
            # (agent_architecture.md §11.1.1).  "auto" is a no-op.
            if think_mode and think_mode != "auto":
                for _ag in agents:
                    try:
                        if _apply_thinking_mode_for_agent(_ag, think_mode):
                            _log.info(
                                "executor.think_mode_applied",
                                agent=agent_name,
                                runtime=_run_runtime,
                                think_mode=think_mode,
                            )
                    except Exception:  # never break a run over a rendering hint
                        pass

            # ── Set working directory for Copilot SDK agents ────────────
            # The Copilot SDK CLI defaults to the gateway CWD unless
            # working_directory is explicitly set.  Point it at the agent's
            # effective workspace (clone dir, workspace_root from config,
            # tenant state dir, or the session-bound Custom Apps workspace) —
            # the SAME path resolved above for the artifact context, so shell
            # commands, file I/O and the write-through all agree on one root.
            _effective_agent_dir = _effective_ws
            if _is_copilot_sdk:
                for _ag in agents:
                    try:
                        if (
                            hasattr(_ag, "_default_options")
                            and _ag._default_options is not None
                        ):
                            _ag._default_options[
                                "working_directory"
                            ] = _effective_agent_dir
                            # Native HITL: register the blocking ask_user
                            # handler bound to this run's relay thread so the
                            # agent can pause for human input mid-turn.
                            _ag._default_options[
                                "on_user_input_request"
                            ] = _make_user_input_handler(thread_id)
                    except Exception:
                        pass
            # If the user switches models mid-thread, the Copilot SDK
            # session is bound to the old model.  Invalidate the stored
            # session so a new one is created with the new model.  The
            # conversation continuity fallback prepends messages[] history
            # so the LLM sees full context despite the new session.
            if (_is_copilot_sdk
                    and _copilot_session_id
                    and _final_model_early
                    and thread_id):
                _prev_model = _copilot_model_store.get(thread_id)
                if _prev_model and _prev_model != _final_model_early:
                    _log.info(
                        "executor.model_switch",
                        agent=agent_name,
                        previous=_prev_model,
                        requested=_final_model_early,
                    )
                    _copilot_session_id = None  # force new session

            # RESUME-2a (chat_run_continuity.md §4.12.4 item 2): a
            # continuation run calls the stored call of the card that the
            # member approved, once, with the run's own wrapped tool, and its
            # input becomes the server's note. After the bind of the org, the
            # member and the relay thread, after the tool injection and the
            # gate, and before the compose. Only the kwarg sets it (R11).
            if resume_call is not None:
                async for _resume_line in _resume_prologue(
                    agents, agent_name, resume_call, event_payload,
                    thread_id=_caller_thread_id,
                ):
                    yield _resume_line
                # HRD-13: the stored call ran with no middleware, so the claim
                # check abstains on its acts (`answer_claims.RESUMED_KEY`).
                _derive_ctx(resumed_call=True)

            # ── Tier 1: native MAF agent live streaming ─────────────────────
            # The intended ``agent_framework.ag_ui.stream_agent_response`` is not
            # exported by the installed ``agent_framework_ag_ui``, and the Tier
            # 1.5 Copilot path below is gated to Copilot-SDK agents.  Without this
            # branch a native MAF agent (e.g. email-assistant) falls to the Tier
            # 2 BATCH path: no streamed reasoning, and the answer appears only
            # once the whole run finishes.  Here we stream MAF's native run and
            # translate its content deltas into the SAME AG-UI events the Copilot
            # path emits — live text, reasoning, and tool calls — while draining
            # ``_active_run_queue`` so injected-tool events (artifacts / todos /
            # elicitation) still surface live.
            #
            # Safety net: if streaming raises BEFORE emitting anything, fall
            # through to the proven Tier 2 batch path below.
            if not _is_copilot_sdk and hasattr(agent, "run"):
                _laps.lap("model_prep")
                # WS-43t2: with the flag on, load this run's stored session.
                # It logs ONE outcome line. None means no session at all.
                _session_turn = await _begin_native_session(
                    agent, agent_name, event_payload, integrations,
                    run_id=run_id, caller_thread_id=_caller_thread_id,
                    delegated=_delegated_run, instance=_agent_instance,
                    resumed=resume_call is not None,
                )
                _laps.lap("session_load")
                # WS-43t1: flag OFF returns today's string and no provider.
                # Flag ON returns structured turns, and a context provider
                # that _agent_for_run attaches to THIS run only (§15.9.5).
                # A loaded session makes the input the current turn only.
                _native_input, _native_ctx = _compose_maf_run(
                    agent_name, run_id, event_payload, integrations,
                    native=True, session_turn=_session_turn,
                    agent=agent,
                )
                # HRD-14b: the shape of the input, in the run binding, and
                # ONE log line for the run, with the flag off too.
                _note_paste_shape(
                    _native_input, _session_turn, agent_name=agent_name,
                    run_id=run_id, thread_id=_caller_thread_id,
                    solo_room=solo_room, delegated=_delegated_run,
                )
                _laps.lap("compose")
                # PZ-20b: the compose step read the profile, so the cache
                # serves the mark. After the access check, so a refused run
                # has none. The hold sends it with the first output only.
                _mark = _ProfileMarkHold(_profile_used_event(agent_name))
                _mark.add(_pack_switch)  # WT-4: one line, with the first output
                # Chat speed SPD-1: the steps of a native run's setup, logged
                # once, just before its stream opens.
                _laps.log(agent_name, run_id)
                # Context-pressure notice (audit CX6): eviction was silent —
                # a long conversation just degraded as oldest turns dropped.
                # Surface one unobtrusive progress line so the user knows.
                try:
                    from acb_llm.context import last_fit_stats
                    _fit = last_fit_stats.get() or {}
                    if _fit.get("dropped_turns"):
                        yield _sse({
                            "type": "PROGRESS_UPDATE",
                            "message": (
                                "Long conversation: the oldest "
                                f"{_fit['dropped_turns']} turn(s) no longer "
                                "fit the model's context and were left out."
                            ),
                        })
                except Exception:
                    pass
                _nq: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
                _nq_token = _active_run_queue.set(_nq)
                _n_emitted = False
                # WS-45 S2: ai.route events of a step with no output yet.
                _held_routes: list[dict[str, Any]] = []
                # Canonical translation state (message lifecycle + tool-call
                # id dedup) — shared mapping with every other stream path.
                _t_state = _TranslationState(run_id)
                # Task 5808: the last few update shapes, and whether the run
                # streamed any text, for a run that ends with no closing text.
                _n_shapes: list[list[Any]] = []
                _n_any_text = False
                # RUN-CEIL-1 (task 4718): what a run that its credits stop
                # did, for its last line and for the session.
                _n_steps = _RunSteps()
                _n_updates: list[Any] = []
                # Idle watchdog: if the native stream yields no update for this
                # many seconds, treat the agent as stalled and error out rather
                # than hold the SSE open until the HTTP-level abort (~5 min).
                _native_idle = False
                _native_idle_after = 0.0
                try:
                    async with contextlib.AsyncExitStack() as _nstack:
                        if hasattr(type(agent), "__aenter__"):
                            await _nstack.enter_async_context(agent)
                        # WS-45 S2: a covered run's view also carries the
                        # tier policy. None leaves the view as it was.
                        # WS-43t2: the view carries the session history too.
                        def _open_native_stream() -> Any:
                            return _with_tier_policy(
                                _agent_for_run(
                                    agent, _native_ctx,
                                    history=_native_session_history(_session_turn),
                                ),
                                _tier_run,
                            ).run(
                                _native_input, stream=True,
                                **_native_session_run_kwargs(_session_turn),
                            ).__aiter__()

                        # Chat speed (2026-10-30): an answer that came before
                        # the stream opens moves the turn now. No request
                        # went out, so nothing is cancelled.
                        if _par_task is not None and _par_task.done():
                            if _parallel_moved(_tier_run, _par_task, fresh=True):
                                think_mode, _final_model_early = _apply_parallel_tier(
                                    agents, _tier_run, think_mode, settings,
                                    agent_name=agent_name,
                                )
                            _apply_turn_pack_items(agents, _tier_run)
                            _par_task = None
                        _agen = _open_native_stream()
                        # CS-3a: the model request opens with the first pull
                        # below, so the second phase goes. A direct yield,
                        # never _nq. No output can leave between
                        # `_n_emitted = False` above and here, so the guard is
                        # a defense only. The `_sent` set of _RunPhases stops a
                        # second `asking`: a parallel restart opens its stream
                        # in the loop and `continue`s, and never comes here.
                        if not _n_emitted:
                            _phase_line = _phases.line(_run_phase.ASKING)
                            if _phase_line:
                                yield _phase_line
                        # Race the agent's next update against the injected-tool
                        # event queue. A BLOCKING tool (ask_questions HITL) puts
                        # its card on _nq then parks awaiting the user; the old
                        # code only drained _nq *between* agent updates, so the
                        # card never surfaced and the idle watchdog killed the
                        # run. Draining concurrently makes HITL work on native MAF.
                        _hitl_names = (
                            "elicitation_requested",
                            "confirmation_requested",
                            "user_input_requested",
                        )

                        def _is_hitl_event(ev: dict[str, Any]) -> bool:
                            """True when *ev* parks the run awaiting the user.

                            Besides the dedicated HITL card events, a
                            ``generative_ui`` event whose spec carries a
                            ``request_id`` is a BLOCKING emit_generative_ui
                            (hitl:true) — the tool is parked on a Future, so
                            the idle watchdog must grant the 3600s HITL budget,
                            not the 600s tool-open one.
                            """
                            name = ev.get("name")
                            if name in _hitl_names:
                                return True
                            if name == "generative_ui":
                                val = ev.get("value")
                                return isinstance(val, dict) and bool(
                                    val.get("request_id")
                                )
                            return False
                        # Idle budgets + tier-selection now come from the shared
                        # WatchdogPolicy (see idle-watchdog block below).
                        _tools_open = 0
                        # STL-7 and SBX-21b: the rows of the pack loaders and
                        # of the inline user tools stay off the stream of an
                        # org on a flag. Each event goes through ``_hides``
                        # first, and the bookkeeping below still counts it,
                        # so the watchdog and the loop guard see each frame.
                        # The queue events (a write card) never pass it.
                        _hides = _quiet_pack_calls(_quiet_names())
                        # Loop detection: a model can wedge itself calling the
                        # SAME tool with the SAME args over and over (bad plan,
                        # ignored error). Track a per-call signature (name+args)
                        # and abort the run when one repeats too many times, so
                        # a loop surfaces as an error instead of burning tokens
                        # until the idle/HTTP timeout. Thresholds are generous —
                        # legitimate retries with identical args are rare.
                        _loop_max = int(
                            os.environ.get("TOOL_LOOP_MAX_REPEATS", "5")
                        )
                        _tc_name: dict[str, str] = {}
                        _tc_args: dict[str, str] = {}
                        _loop_detector = _LoopDetector(max_repeats=_loop_max)
                        _loop_tripped = False
                        _next_task: "asyncio.Task[Any] | None" = None
                        _hitl_pending = False
                        while True:
                            if _next_task is None:
                                _next_task = asyncio.ensure_future(
                                    _agen.__anext__()
                                )
                            _q_task = asyncio.ensure_future(_nq.get())
                            # Tiered idle watchdog (unified policy): 3600s while
                            # a HITL question is pending, 600s while a tool is in
                            # flight, else 120s — selection owned by
                            # WatchdogPolicy.idle_timeout so value + ordering
                            # can't drift across paths.
                            _wait_to = _WATCHDOG.idle_timeout(
                                hitl_pending=_hitl_pending,
                                tools_open=_tools_open,
                            )
                            _waiting: set[Any] = {_next_task, _q_task}
                            if _par_task is not None:
                                # Chat speed (2026-10-30): wake for the answer.
                                _waiting.add(_par_task)
                            _done, _ = await asyncio.wait(
                                _waiting,
                                timeout=_wait_to,
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                            if _q_task not in _done:
                                _q_task.cancel()
                            if not _done:
                                # Genuine stall: no update, no event in window.
                                _native_idle = True
                                _native_idle_after = _wait_to
                                _next_task.cancel()
                                with contextlib.suppress(Exception):
                                    await _agen.aclose()
                                break
                            # Surface queued injected-tool / HITL events at once
                            # (this is what delivers a blocked tool's card live).
                            if _q_task in _done:
                                try:
                                    _qev = _q_task.result()
                                except Exception:
                                    _qev = None
                                while _qev is not None:
                                    # WS-45 S2: an ai.route event is not
                                    # output. Hold it until the step gives
                                    # output, so a Tier 1 fault before any
                                    # output still falls back to Tier 2.
                                    # CRM-Q29: a hold beat only resets the
                                    # wait above, and shows nothing.
                                    if _is_hold_beat(_qev):
                                        pass
                                    elif _is_route_event(_qev) and not _n_emitted:
                                        _held_routes.append(_qev)
                                    else:
                                        for _hr in _held_routes:
                                            yield _sse(_hr)
                                        _held_routes.clear()
                                        _n_emitted = True
                                        if _par_task is not None:
                                            # The first output: no restart.
                                            _tier_run.seal()
                                        if _is_hitl_event(_qev):
                                            _hitl_pending = True
                                        yield _sse(_qev)
                                        for _ml in _mark.after(_qev):
                                            yield _ml
                                    _qev = (
                                        _nq.get_nowait()
                                        if not _nq.empty() else None
                                    )
                            # Chat speed (2026-10-30, ai_tier_routing.md
                            # §4.3): the answer of a parallel start. It is
                            # taken only while the pull is in flight, so the
                            # cancel lands inside the stream and closes the
                            # request. A moved answer before any output starts
                            # the turn again, once. Otherwise the turn goes on.
                            if (
                                _par_task is not None and _par_task.done()
                                and _next_task not in _done
                            ):
                                _parked: list[Any] = []
                                while not _nq.empty():
                                    _parked.append(_nq.get_nowait())
                                if any(
                                    _pe and not _is_hold_beat(_pe)
                                    and not _is_route_event(_pe)
                                    for _pe in _parked
                                ):
                                    # Output waits on the queue: it seals.
                                    _tier_run.seal()
                                _moved = _parallel_moved(_tier_run, _par_task)
                                _par_task = None
                                if not _moved:
                                    for _pe in _parked:
                                        _nq.put_nowait(_pe)
                                else:
                                    # The request streamed nothing that left
                                    # the run. Its route events and beats go.
                                    # The old pull is ONE __anext__ call. It is
                                    # cancelled, and nothing reads it or pulls
                                    # its stream again, so two streams never
                                    # both yield. A slow teardown is logged,
                                    # and the turn goes on without it.
                                    _next_task.cancel()
                                    _next_task.add_done_callback(_drop_pull_result)
                                    _gone, _ = await asyncio.wait(
                                        {_next_task}, timeout=_RESTART_TEARDOWN_S,
                                    )
                                    if not _gone:
                                        _log.warning(
                                            "ai_route.restart_teardown_slow",
                                            agent=agent_name, run_id=run_id,
                                            waited_s=_RESTART_TEARDOWN_S,
                                        )
                                    _next_task = None
                                    _held_routes.clear()
                                    _n_updates.clear()
                                    _t_state = _TranslationState(run_id)
                                    think_mode, _final_model_early = _apply_parallel_tier(
                                        agents, _tier_run, think_mode, settings,
                                        agent_name=agent_name,
                                    )
                                    _apply_turn_pack_items(agents, _tier_run)
                                    _agen = _open_native_stream()
                                    continue
                            if _next_task not in _done:
                                continue
                            try:
                                _u = _next_task.result()
                            except StopAsyncIteration:
                                break
                            except ValueError as _ve:
                                # Defense-in-depth for the agent_framework
                                # streaming-telemetry teardown bug: its cleanup
                                # hook resets a ContextVar in a different async
                                # context and raises "Token was created in a
                                # different Context" AT END OF STREAM — after the
                                # answer already streamed. Treat that benign
                                # teardown error as a clean end-of-stream so a
                                # successful run is never reported as RUN_ERROR.
                                # (Root cause is removed by
                                # _disable_agent_telemetry_once; this guards any
                                # residual / re-enabled case.)
                                if "different Context" in str(_ve):
                                    _log.warning(
                                        "executor.native_maf_telemetry_teardown",
                                        agent=agent_name,
                                    )
                                    break
                                raise
                            _next_task = None
                            _keep_shape(_n_shapes, _update_shape(_u))
                            _n_updates.append(_u)
                            # Agent advanced (e.g. the HITL answer arrived) — no
                            # longer parked on a question.
                            _hitl_pending = False
                            for _ev in _translate_update(_u, _t_state):
                                _et = _ev.get("type")
                                if _et == "TEXT_MESSAGE_START":
                                    _n_any_text = True
                                _hidden = _hides(_ev)
                                # Watchdog bookkeeping: a new logical tool
                                # call in flight parks the agent, so the idle
                                # watchdog backs off (a long tool/sub-agent
                                # isn't a stall); results re-tighten it.
                                if _et == "TOOL_CALL_START":
                                    _tools_open += 1
                                    _n_emitted = True
                                    _cid = str(_ev.get("toolCallId") or "")
                                    _tc_name[_cid] = str(
                                        _ev.get("toolCallName") or "tool"
                                    )
                                    _tc_args[_cid] = str(_ev.get("args") or "")
                                    _emit_tool(_tc_name[_cid], "start")
                                elif _et == "TOOL_CALL_ARGS":
                                    _cid = str(_ev.get("toolCallId") or "")
                                    _tc_args[_cid] = _tc_args.get(_cid, "") + str(
                                        _ev.get("delta") or ""
                                    )
                                elif _et == "TOOL_CALL_RESULT":
                                    _tools_open = max(0, _tools_open - 1)
                                    # Loop detection: bump this call's signature
                                    # count; trip when the SAME name+args repeats
                                    # past the threshold.
                                    _cid = str(_ev.get("toolCallId") or "")
                                    if _loop_detector.record(
                                        _tc_name.get(_cid, "tool"),
                                        _tc_args.get(_cid, ""),
                                    ):
                                        _loop_tripped = True
                                    _emit_tool(_tc_name.get(_cid, "tool"), "end")
                                    _tc_name.pop(_cid, None)
                                    _tc_args.pop(_cid, None)
                                else:
                                    _n_emitted = True
                                if _par_task is not None:
                                    # The first output: no restart (2026-10-30).
                                    _tier_run.seal()
                                if _hidden:
                                    # STL-7: counted above, never sent.
                                    continue
                                if _et == "TOOL_CALL_START":
                                    _n_steps.started(_ev)
                                elif _et == "TOOL_CALL_RESULT":
                                    _n_steps.ended(_ev)
                                # WS-45 S2: the step gave output, so the held
                                # ai.route events describe a real step. They
                                # go out first.
                                for _hr in _held_routes:
                                    yield _sse(_hr)
                                _held_routes.clear()
                                yield _sse(_ev)
                                for _ml in _mark.after(_ev):
                                    yield _ml
                            if _loop_tripped:
                                _log.warning(
                                    "executor.native_maf_tool_loop_detected",
                                    agent=agent_name, repeats=_loop_max,
                                )
                                yield _sse(run_error_event(
                                    run_id=run_id, code="unknown",
                                    where="native_maf_tool_loop",
                                    message=(
                                        "Agent stopped: the same tool was "
                                        f"called with identical arguments "
                                        f"{_loop_max} times (loop detected)."
                                    ),
                                ))
                                # _next_task is None here in the normal flow
                                # (reset after .result() above); it is only a
                                # live task if the trip path ever moves before
                                # the reset. Guard it — an unconditional
                                # .cancel() crashed the loop-trip path with
                                # AttributeError and skipped the aclose().
                                if _next_task is not None:
                                    _next_task.cancel()
                                with contextlib.suppress(Exception):
                                    await _agen.aclose()
                                break
                            # Surface injected-tool events (write_artifact,
                            # manage_todo_list, …) emitted during this update.
                            while not _nq.empty():
                                _qev = _nq.get_nowait()
                                if not _qev or _is_hold_beat(_qev):
                                    continue
                                if _is_route_event(_qev) and not _n_emitted:
                                    _held_routes.append(_qev)
                                    continue
                                for _hr in _held_routes:
                                    yield _sse(_hr)
                                _held_routes.clear()
                                _n_emitted = True
                                if _par_task is not None:
                                    _tier_run.seal()
                                if _is_hitl_event(_qev):
                                    _hitl_pending = True
                                yield _sse(_qev)
                                for _ml in _mark.after(_qev):
                                    yield _ml
                    # Chat speed (2026-10-30): the stream ended before the
                    # answer was taken. The turn is over, so an answer that
                    # came is late. The finally cancels one that did not.
                    if _par_task is not None:
                        _tier_run.seal()
                        if _par_task.done():
                            _parallel_moved(_tier_run, _par_task)
                        _par_task = None
                    # Drain any events that landed as the stream closed.
                    # The stream ended without a fault, so a held ai.route
                    # event goes out first.
                    for _hr in _held_routes:
                        yield _sse(_hr)
                    _held_routes.clear()
                    while not _nq.empty():
                        _qev = _nq.get_nowait()
                        if _qev and not _is_hold_beat(_qev):
                            yield _sse(_qev)
                            for _ml in _mark.after(_qev):
                                yield _ml
                    # Task 5808: the open segment says the run ended on text.
                    _n_ended_on_text = bool(_t_state.text_started)
                    for _ev in _close_text_message(_t_state):
                        yield _sse(_ev)
                    if _native_idle:
                        _log.warning(
                            "executor.native_maf_stream_idle_timeout",
                            agent=agent_name, idle_seconds=_native_idle_after,
                        )
                        for _push_ev in _push_note_events(
                            _drop_agent_push(run_id, "the turn stopped"),
                        ):
                            yield _sse(_push_ev)
                        yield _sse(run_error_event(
                            run_id=run_id, code="timeout",
                            where="native_maf_idle",
                            message=(
                                "Agent produced no output for "
                                f"{int(_native_idle_after)}s and was stopped "
                                "(possible stall)."
                            ),
                        ))
                    elif not _loop_tripped:
                        # Task 5808: a run that did tool work and wrote no
                        # text never ends on an empty reply.
                        _nt_events, _nt_log = _native_no_text_end(
                            run_id=run_id, ended_on_text=_n_ended_on_text,
                            any_text=_n_any_text,
                            tool_calls=len(_t_state.fc.seen),
                            last_tool=str(_t_state.fc.last_name or ""),
                            hitl_pending=bool(_hitl_pending),
                        )
                        if _nt_log:
                            _log.warning(
                                "executor.native_no_text",
                                agent=agent_name, run_id=run_id,
                                any_text=_n_any_text,
                                tools=len(_t_state.fc.seen),
                                last_tool=_t_state.fc.last_name or None,
                                closing_line=bool(_nt_events),
                                last_updates=[f"{s}x{n}" for s, n in _n_shapes],
                            )
                        # Task 6369: with CHAT_EMPTY_CLOSE_ORGS on, ONE more
                        # call with tools off writes the answer from the tool
                        # results. The closing line goes only if it fails.
                        if _nt_events and _chat_empty_close_on():
                            from orchestrator import chat_empty_close as _cec

                            _cl: dict[str, Any] = {}
                            try:
                                # A loaded session gives the earlier turns.
                                _cl_msgs = _cec.closing_messages(
                                    _native_input, _n_updates,
                                    _cec.session_messages(_session_turn),
                                )
                                _cl_view = _with_tier_policy(
                                    _agent_for_run(agent, _native_ctx), _tier_run,
                                )
                            except Exception as _cl_exc:
                                _cl = {"ok": False, "chars": 0,
                                       "reason": type(_cl_exc).__name__}
                            else:
                                async for _ev in _cec.closing_answer_events(
                                    _cl_view, _cl_msgs, run_id, _cl,
                                ):
                                    yield _sse(_ev)
                            _log.warning(
                                "executor.native_no_text_closed",
                                agent=agent_name, run_id=run_id,
                                ok=bool(_cl.get("ok")),
                                chars=int(_cl.get("chars") or 0),
                                reason=_cl.get("reason") or None,
                            )
                            if _cl.get("ok"):
                                _nt_events = []
                                _close_native_session(
                                    _session_turn, str(_cl.get("text") or ""),
                                )
                        for _ev in _nt_events:
                            yield _sse(_ev)
                        # WS-43t2: only a run that finished saves its
                        # session, and before RUN_FINISHED, so a quick next
                        # turn finds it. The save never fails the run.
                        # Task 3130: the session holds the "Not done" line.
                        _card_line = _take_card_line()
                        _close_native_session(_session_turn, _card_line)
                        await _finish_native_session(_session_turn)
                        # WS-53 CRM-Q33: the note of a CRM total that the
                        # answer left out goes in before the end.
                        # H-363: the one end-of-turn push step.
                        for _push_ev in _push_note_events(await _settle_agent_push(
                            agent_name, _git_dir, run_id,
                            since_sha=_run_base_head or None, thread_id=thread_id,
                        )):
                            yield _sse(_push_ev)
                        for _note_ev in _crm_note_events():
                            yield _sse(_note_ev)
                        # Task 3130: the "Not done" line comes last.
                        for _card_ev in _closed_card_events(_card_line, run_id):
                            yield _sse(_card_ev)
                        # A loop trip already emitted its terminal RUN_ERROR
                        # inline — don't follow it with a RUN_FINISHED that
                        # would make the client render the run as successful.
                        yield _sse({
                            "type": "RUN_FINISHED", "runId": run_id,
                            "threadId": thread_id,
                        })
                    _active_run_queue.reset(_nq_token)
                    return
                except Exception as _nexc:
                    with contextlib.suppress(Exception):
                        _active_run_queue.reset(_nq_token)
                    if _n_emitted:
                        _log.exception(
                            "executor.native_maf_stream_error",
                            agent=agent_name,
                        )
                        # Close any open text message first so the UI bubble
                        # doesn't hang in "streaming" before the error lands.
                        for _ev in _close_text_message(_t_state):
                            yield _sse(_ev)
                        # RUN-CEIL-1 (task 4718): a run that its credits stop
                        # keeps its work, and never ends on an empty reply.
                        for _ev in await _answer_cap_end(
                            _nexc, _n_steps, _session_turn, _n_updates,
                        ):
                            yield _sse(_ev)
                        yield _sse(run_error_event(
                            _nexc, run_id=run_id, where="native_maf_stream",
                        ))
                        return
                    _n_budget = budget_code(_nexc)
                    if _n_budget is not None:
                        # Task 6368: the budget refused the first send. Tier 2
                        # would send the same turn again, so the turn ends
                        # here. The RUN_ERROR carries the budget code, and the
                        # chat shows its one line. An answer cap ends with the
                        # server's own stop line first (RUN-CEIL-1).
                        _held_routes.clear()
                        _budget_stop.note(_n_budget)
                        _log.warning(
                            "executor.native_maf_budget_stop",
                            agent=agent_name, run_id=run_id, code=_n_budget,
                            error_type=type(_nexc).__name__,
                        )
                        for _ev in _close_text_message(_t_state):
                            yield _sse(_ev)
                        for _ev in await _answer_cap_end(
                            _nexc, _n_steps, _session_turn, _n_updates,
                        ):
                            yield _sse(_ev)
                        yield _sse(run_error_event(
                            _nexc, run_id=run_id, code=_n_budget,
                            where="native_maf_stream",
                        ))
                        return
                    if classify_run_error(_nexc) == "ai_unavailable":
                        # AO-3 (incident 2026-11-17): the Router could not
                        # answer (a 502 or a 503), so every step of its chain
                        # refused or it was down. Tier 2 asks the same Router
                        # for the same chain, so it would only add a second
                        # wait, and a buffered vendor 400 there reads as
                        # `model_refused`. The turn ends here, and the chat
                        # shows the resting card. The held routes go with it.
                        _held_routes.clear()
                        _log.warning(
                            "executor.native_maf_ai_unavailable",
                            agent=agent_name, run_id=run_id,
                            error_type=type(_nexc).__name__,
                        )
                        for _ev in _close_text_message(_t_state):
                            yield _sse(_ev)
                        yield _sse(run_error_event(
                            _nexc, run_id=run_id, code="ai_unavailable",
                            where="native_maf_stream",
                        ))
                        return
                    # Nothing emitted yet — fall through to Tier 2 batch.
                    # WS-45 S2: the held ai.route events go, and the policy
                    # counts again from the first request, so Tier 2 sends
                    # the chat one event for each step.
                    _held_routes.clear()
                    # Chat speed (2026-10-30): no output left the run, so the
                    # turn can still take the answer of its parallel start.
                    # Tier 2 waits for it, as a run with the flag off does.
                    if _par_task is not None:
                        _tier_wait.start()
                        await asyncio.wait({_par_task})
                        if _parallel_moved(_tier_run, _par_task, fresh=True):
                            think_mode, _final_model_early = _apply_parallel_tier(
                                agents, _tier_run, think_mode, settings,
                                agent_name=agent_name,
                            )
                        _apply_turn_pack_items(agents, _tier_run)
                        _par_task = None
                    if _tier_run is not None:
                        _tier_run.restart()
                    # `rejected_fields` names what a 422 refused. `error` is
                    # redacted: a 422's `input` can hold member messages.
                    _log.warning(
                        "executor.native_maf_stream_fallback",
                        agent=agent_name,
                        error_type=type(_nexc).__name__,
                        error=_redacted_fallback_error(_nexc),
                        rejected_fields=_rejected_request_fields(_nexc),
                    )

            # ── Tier 1.5: GitHubCopilotAgent native streaming ───────────────
            # agent.run(stream=True) uses _stream_updates() which subscribes to
            # the Copilot session event bus — no 60s timeout, genuine token-by-
            # token streaming, live tool events.  This is the correct path for
            # any GitHub-sourced agent.
            #
            # BYOK provider + model already resolved in the early-detection
            # block above (before Tier 1).  Reuse those values here so the
            # GitHub Copilot SDK path doesn't duplicate the lookup.
            #
            # Queue-based approach (not direct yield): the agent runs in a
            # background task that pushes events to a queue.  The main loop
            # drains the queue and yields SSE.  This allows tool calls
            # (including call_agent sub-delegation) to push SUB_AGENT_* events
            # into the same queue while the main loop is waiting — giving
            # real-time visibility of sub-agent progress in the UI.

            # ── GitHub Copilot path (MAF-wrapped via MetoriteCopilotAgent) ─
            # Covers BOTH github-copilot-runtime agents and Copilot-SDK agents
            # registered as "maf" (e.g. email-assistant) so they get BYOK
            # provider forwarding instead of a native Copilot session.
            if _is_copilot_sdk:
                from orchestrator.copilot_agent import MetoriteCopilotAgent

                # Patch the loaded agent with enhanced BYOK + streaming methods.
                agent.start = MetoriteCopilotAgent.start.__get__(
                    agent, type(agent)
                )
                agent._create_session = MetoriteCopilotAgent._create_session.__get__(
                    agent, type(agent)
                )
                agent._resume_session = MetoriteCopilotAgent._resume_session.__get__(
                    agent, type(agent)
                )
                agent._stream_updates = MetoriteCopilotAgent._stream_updates.__get__(
                    agent, type(agent)
                )

                # BO-7 phase 2: containerize the App Workshop app-builder's
                # session (no-op for every other agent — see docstring).
                # _effective_agent_dir IS _session_ws here whenever it applies
                # (_resolve_effective_agent_dir gives the session override
                # full precedence), so it's always the Custom App workspace,
                # never the app-builder's own clone.
                await _maybe_sandbox_session_workspace(
                    thread_id=thread_id,
                    session_ws=_session_ws,
                    effective_agent_dir=_effective_agent_dir,
                    agent_dir=loaded.agent_dir,
                    agent=agent,
                    settings=settings,
                )
                # H-201 (§21.16): the SDK runs tool calls and permission
                # requests with no context of this run. Carry it in, AFTER
                # the sandbox step set permission_check_root.
                from orchestrator.copilot_agent import carry_run_context
                for _a in agents:
                    carry_run_context(_a)

                # Install push guard + capture HEAD for post-run commit detection.
                await _install_push_guard(_git_dir)
                _stream_head_before = await _get_current_head(_git_dir)

                # BYOK provider + model already resolved in the early-
                # detection block.  Reuse pre-computed values.
                _is_byok = _is_byok_early
                _byok_provider = _byok_provider_early
                _byok_model_id = _byok_model_id_early

                # The permission handler (B6), always with the D85 guard. A
                # no-op here: the install above already guarded it.
                _install_copilot_permission_handler(agent)

                _msg_text = event_payload.get("message") or event_payload.get("user_query") or ""

                # ── Conversation continuity fallback ──────────────────────
                # If no stored Copilot SDK session exists for this thread
                # (first message, or session record was lost due to gateway
                # restart / Copilot CLI process death), the Copilot SDK will
                # create a brand-new session that only sees _msg_text — losing
                # all prior conversation context.
                #
                # As a safety net, prepend recent conversation history from
                # the payload's messages[] array.  When the session IS alive
                # (_copilot_session_id found), this block is skipped — the
                # Copilot SDK already has full history in its session state.
                #
                # Stale session (gateway restart / Copilot CLI death): handled
                # via _session_retry_attempted in the streaming block below —
                # on resume failure the run retries with a fresh session and
                # history injected from messages[].
                if not _copilot_session_id:
                    _prior = event_payload.get("messages") or []
                    if _prior:
                        # Budgeted to the model's REAL window. This used to be a
                        # flat last-30 x 600 chars — which contradicted its own
                        # comment about diffs/file contents being "meaningless
                        # when cut to a few sentences" by cutting them to 600.
                        # This path runs on every session rebuild (e.g. after a
                        # gateway restart), so it decides how much of the thread
                        # a resumed chat actually remembers.
                        _rendered = _render_history_block(
                            _prior, _msg_text, _active_run_model.get() or "",
                        )
                        if _rendered:
                            _msg_text = (
                                "## Prior conversation (for context)\n"
                                + _rendered
                                + f"\n\n## Current message\n{_msg_text}"
                            )
                            _log.debug(
                                "executor.copilot_context_fallback",
                                agent=agent_name,
                                history_chars=len(_rendered),
                            )

                # ── Memory context injection (pre-enriched by the route handler) ──
                _memory_context = event_payload.get("memory_context") or ""
                if _memory_context:
                    try:
                        # Prompt-cache boundary marker (specs Phase 3.1): the
                        # sentinel separates the stable prefix (instructions +
                        # tool addendum) from the dynamic memory block so the
                        # acb_llm.prompt_cache transform can put a cache_control
                        # breakpoint at exactly this point for Anthropic tiers.
                        # It is consumed (Anthropic) or stripped (others) before
                        # the request leaves the gateway — never seen by the LLM.
                        from acb_llm.prompt_cache import (
                            CACHE_BREAK as _CACHE_BREAK,
                        )
                        _opts = agent.default_options
                        if isinstance(_opts, dict):
                            _existing = (
                                _opts.get("instructions")
                                or _opts.get("system_message")
                                or ""
                            )
                            _merged = (
                                f"{_existing}\n{_CACHE_BREAK}\n{_memory_context}"
                            )
                            # MAF Agent base class uses "instructions"
                            _opts["instructions"] = _merged

                            # GitHubCopilotAgent uses "system_message" in
                            # a SEPARATE _default_options dict.  Merge with
                            # any existing content (tool addendum injected
                            # earlier by _inject_agent_tools) rather than
                            # overwriting — otherwise the tool guidance
                            # addendum that tells the LLM about call_agent,
                            # web_search, write_artifact, etc. is lost.
                            _copilot_opts = getattr(
                                agent, "_default_options", None
                            )
                            if isinstance(_copilot_opts, dict):
                                _existing_copilot = _copilot_opts.get(
                                    "system_message"
                                )
                                if isinstance(_existing_copilot, dict):
                                    # Preserve mode:'append'; extend content.
                                    # Sentinel marks the stable/dynamic boundary
                                    # (base instructions + addendum stay stable;
                                    # memory is the dynamic suffix).
                                    _prev = (
                                        _existing_copilot.get("content")
                                        or ""
                                    )
                                    _copilot_opts["system_message"] = {
                                        "mode": "append",
                                        "content": (
                                            f"{_prev}\n{_CACHE_BREAK}"
                                            f"\n{_memory_context}"
                                        ),
                                    }
                                elif isinstance(_existing_copilot, str):
                                    _copilot_opts["system_message"] = (
                                        f"{_existing_copilot}\n{_CACHE_BREAK}\n"
                                        f"{_memory_context}"
                                    )
                                else:
                                    _copilot_opts["system_message"] = (
                                        _merged
                                    )
                    except Exception:
                        pass

                # ── Thinking mode (Auto / Thinking / Max) ──
                # reasoning_effort unlocks the model's full token-level
                # chain-of-thought stream (ASSISTANT_REASONING_DELTA) — the
                # same verbose stream-of-consciousness VS Code Copilot shows.
                # Without it most models emit only sparse fragments, so Auto
                # defaults to "low" rather than omitting it entirely.
                # _create_session() retries without the option if the model
                # rejects it, so unsupported models degrade gracefully.
                _think_mode = event_payload.get("think_mode") or "auto"
                # A covered run takes the policy's effort, which the member's
                # words may have raised (owner, 2026-10-07).
                if _tier_run is not None:
                    _think_mode = _tier_run.effort
                try:
                    _opts = agent.default_options
                    if isinstance(_opts, dict):
                        _effort = {"thinking": "medium", "max": "high"}.get(
                            _think_mode, "low"
                        )
                        _opts["reasoning_effort"] = _effort
                except Exception:
                    pass

                # Canonical translation state — same mapping as every other
                # stream path (core_loop_unification Phase 2).
                _t15_state = _TranslationState(run_id)
                _todo_tracker = _TodoTracker()
                # Last tool STARTED on this run. A turn that ends on a blocking
                # HITL tool has no closing text by design — the question card is
                # the output — so the no-text handler needs the name to tell
                # "waiting for the user" apart from "the answer went missing".
                _t15_last_tool: str = ""

                # ── Tier-1.5 translator hooks ─────────────────────────────
                # The Copilot path's extras live here, NOT in divergent
                # mapping copies: TODO_LIST interception + the blocking
                # elicitation bridge on function_call, and elicitation
                # cleanup on function_result.  The native path must NOT get
                # these — its injected tools push TODO_LIST / elicitation
                # events themselves via _active_run_queue, so hook-driven
                # interception would double-emit.
                def _t15_fc_extras(
                    _tc_id: str, _tc_name: str, _tc_args: Any, _args_str: str,
                ) -> list[dict[str, Any]]:
                    _extra: list[dict[str, Any]] = []
                    _emitted_todo = False
                    # granular observability: mark this tool as the agent's current
                    # one (cleared on the agent-run end event / TTL on the client).
                    _emit_tool(_tc_name, "start")
                    # Structured todo-list tracking — two paths to the same
                    # TODO_LIST event: manage_todo_list (primary) and the
                    # legacy sql-on-todos fallback via _TodoTracker.
                    if _tc_name == "manage_todo_list":
                        _todos = _unwrap_json_param(
                            _tc_args.get("todoList", "[]")
                            if isinstance(_tc_args, dict) else "[]",
                            "todoList",
                        )
                        if isinstance(_todos, list):
                            _cleaned: list[dict] = []
                            for _t in _todos:
                                if isinstance(_t, dict):
                                    _cleaned.append({
                                        "id": str(_t.get("id", "")),
                                        "title": str(_t.get("title", "")),
                                        "status": str(
                                            _t.get("status", "not-started")
                                        ),
                                    })
                            _extra.append(
                                {"type": "TODO_LIST", "todos": _cleaned}
                            )
                            _emitted_todo = True
                    # HITL elicitation — validate before rendering, then park
                    # a Future so the ask_questions tool blocks until the
                    # user answers (without this the tool returns via Path B,
                    # the LLM stops with no text, and the chat "dies").
                    if _tc_name == "ask_questions":
                        try:
                            _qs = _unwrap_json_param(
                                _tc_args.get("questions", "[]")
                                if isinstance(_tc_args, dict) else "[]",
                                "questions",
                            )
                            _valid: list[dict] = []
                            if isinstance(_qs, list):
                                for _qi, _q in enumerate(_qs):
                                    if not isinstance(_q, dict):
                                        continue
                                    # Cut at a word, with an ellipsis: the
                                    # same cut as the tool's own path.
                                    _qh = _clip_words(
                                        str(_q.get("header", f"Q{_qi + 1}")),
                                        _QUESTION_HEADER_MAX,
                                    )
                                    _qt = _clip_words(
                                        str(_q.get("question", "")),
                                        _QUESTION_TEXT_MAX,
                                    )
                                    if not _qt:
                                        continue
                                    _entry: dict[str, Any] = {
                                        "header": _qh,
                                        "question": _qt,
                                        "multiSelect": bool(
                                            _q.get("multiSelect", False)
                                        ),
                                        "allowFreeformInput": bool(
                                            _q.get("allowFreeformInput", True)
                                        ),
                                        "options": (
                                            _q.get("options")
                                            if isinstance(
                                                _q.get("options"), list
                                            ) and len(_q["options"]) > 0
                                            else None
                                        ),
                                    }
                                    # The tool's own path keeps this key
                                    # the same way (``acb_skills.ask_tools``).
                                    if _q.get("required") is False:
                                        _entry["required"] = False
                                    # WS-53 CRM-Q32-8: the id of a CRM
                                    # question card, as the tool keeps it.
                                    from acb_skills.ask_tools import (
                                        card_default as _card_default,
                                    )
                                    from acb_skills.ask_tools import (
                                        crm_card_tag as _crm_tag,
                                    )
                                    # The stated default, as the tool keeps
                                    # it. The card draws it, so a "Not now"
                                    # names only what the member saw.
                                    if _card_default(_q):
                                        _entry["default"] = _card_default(_q)
                                    if _crm_tag(_q):
                                        _entry["crm_question"] = _crm_tag(_q)
                                    else:
                                        # ASK-1: every question card takes
                                        # typed text. Only a CRM card keeps
                                        # the model's choice.
                                        _entry["allowFreeformInput"] = True
                                    _valid.append(_entry)
                            if _valid:
                                _req_id = uuid.uuid4().hex
                                _active_elicitation_request_id.set(_req_id)
                                _loop = asyncio.get_running_loop()
                                _fut: "asyncio.Future[dict[str, Any]]" = (
                                    _loop.create_future()
                                )
                                _pending_user_input[_req_id] = _fut
                                # Map tool_call_id → elicitation so cleanup
                                # only fires for the matching result.
                                _elicitation_tc_ids[_req_id] = _tc_id
                                _log.debug(
                                    "executor.elicitation_parked",
                                    request_id=_req_id[:12],
                                    question_count=len(_valid),
                                    tool_call_id=_tc_id[:12],
                                )
                                _extra.append({
                                    "type": "CUSTOM",
                                    "name": "elicitation_requested",
                                    "value": {
                                        "questions": _valid,
                                        "request_id": _req_id,
                                    },
                                })
                        except Exception:
                            pass
                    if not _emitted_todo and _todo_tracker.feed(
                        _tc_name, _tc_args,
                    ):
                        _extra.append({
                            "type": "TODO_LIST",
                            "todos": _todo_tracker.snapshot(),
                        })
                    return _extra

                def _t15_fr_cleanup(_tc_id: str) -> None:
                    # Elicitation-bridge cleanup: only clear when this
                    # function_result belongs to the pending ask_questions
                    # call (matched by tool_call_id) — clearing on ANY result
                    # raced a second tool's completion against the parked
                    # Future.
                    _elic_id = _active_elicitation_request_id.get(None)
                    if not _elic_id:
                        return
                    _elic_tc_id = _elicitation_tc_ids.get(_elic_id)
                    if _elic_tc_id is None or _elic_tc_id == _tc_id:
                        _active_elicitation_request_id.set(None)
                        _pending_user_input.pop(_elic_id, None)
                        _elicitation_tc_ids.pop(_elic_id, None)
                        _log.debug(
                            "executor.elicitation_cleaned",
                            request_id=_elic_id[:12],
                            tool_call_id=_tc_id[:12],
                        )

                _t15_hooks = _TranslatorHooks(
                    extra_function_call_events=_t15_fc_extras,
                    on_function_result=_t15_fr_cleanup,
                )

                # Retry state — set to True after a stale-session recovery so
                # the second attempt is never retried again (max 1 retry).
                _session_retry_attempted = False
                _effective_msg = _msg_text

                # ── Inner async generator: one Copilot streaming attempt ───
                # Extracted so the retry loop below can call it twice without
                # duplicating the ~100-line event-translation body.
                # _agent_sess=None forces a new Copilot SDK session;
                # passing a session object resumes an existing one.
                async def _run_copilot_attempt(
                    _eff: str, _agent_sess: Any
                ) -> AsyncIterator[str]:  # type: ignore[return]
                    nonlocal _t15_last_tool
                    async with agent:
                        _run_opts_inner: dict[str, Any] = {}
                        if _is_byok and _byok_provider:
                            _run_opts_inner["model"] = _byok_model_id
                        elif _final_model_early:
                            _run_opts_inner["model"] = _final_model_early
                        # ── Forward max_tokens to prevent model truncation ─
                        _copilot_max_tok = os.environ.get(
                            "COPILOT_MAX_OUTPUT_TOKENS", ""
                        ).strip()
                        if _copilot_max_tok:
                            _run_opts_inner["max_tokens"] = int(_copilot_max_tok)
                        _stream = agent.run(
                            _eff, stream=True,
                            options=_run_opts_inner if _run_opts_inner else None,
                            session=_agent_sess,
                        )
                        # STL-7 and SBX-21b: the rows of the pack loaders and
                        # of the inline user tools stay off the stream of an
                        # org on a flag.
                        _hides = _quiet_pack_calls(_quiet_names())
                        async for _update in _stream:
                            # ONE canonical mapping (event_translator);
                            # Copilot extras (TODO_LIST interception,
                            # elicitation bridge, cleanup) arrive via the
                            # _t15_hooks defined above — not a divergent
                            # copy of the translation.
                            for _ev in _translate_update(
                                _update, _t15_state, _t15_hooks,
                            ):
                                # Remember the last tool STARTED. Read off the
                                # emitted events rather than the translator's
                                # own state so every path counts — a native SDK
                                # tool (ask_user) and a platform tool reach the
                                # stream through different translator branches,
                                # and only the emitted event is common to both.
                                _hidden = _hides(_ev)
                                if _ev.get("type") == "TOOL_CALL_START":
                                    _t15_last_tool = str(
                                        _ev.get("toolCallName") or ""
                                    )
                                if _hidden:
                                    continue
                                yield _sse(_ev)

                        # ── Save Copilot session ID before context exits ──
                        # The CopilotClient is closed when async with agent:
                        # exits.  Capture the session ID while still inside
                        # the context manager block.  Gated on capability, not
                        # the registry label — this whole attempt only runs
                        # for Copilot-SDK agents, and label-gating meant a
                        # "maf"-labelled Copilot agent never saved (or later
                        # resumed) its session.
                        if _is_copilot_sdk and thread_id:
                            try:
                                _last_sid = await agent._client.get_last_session_id()
                                _log.info(
                                    "executor.store_copilot_session",
                                    thread_id=thread_id[:12],
                                    sid=str(_last_sid)[:12] if _last_sid else "None",
                                )
                                if _last_sid:
                                    _store_session_id(thread_id, _last_sid)
                                    # Record the model used for this session
                                    # so future requests can detect switches.
                                    _copilot_model_store[thread_id] = (
                                        _final_model_early
                                    )
                            except Exception:
                                _log.exception("executor.store_session_failed")

                # ── Artifact / CUSTOM event relay ────────────────────────
                # Create a queue and expose it so tools (write_artifact,
                # emit_generative_ui, …) can push CUSTOM events into this SSE
                # stream.  The Copilot SDK dispatches tool callables from its
                # JSON-RPC read thread with a FRESH context, so the ContextVar
                # alone is invisible inside those tools — register the queue in
                # the plain _RUN_QUEUES registry (keyed by the session id the
                # tools already hold) as well, so resolve_run_queue() finds it.
                _artifact_queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
                _t15_token = _active_run_queue.set(_artifact_queue)
                _t15_qkey = thread_id or run_id
                _register_run_queue(_t15_qkey, _artifact_queue)

                # ── Retry loop: at most 2 attempts ─────────────────────────
                # Attempt 0: normal run (may use a stored Copilot session).
                # Attempt 1 (only if attempt 0 raised a stale-session error):
                #   cleared stale session + history injected as context.
                for _attempt in range(2):
                    _ag_sess: Any = None
                    # Nothing streamed to the user yet in THIS attempt. A
                    # genuine stale-session resume fails inside the SDK's
                    # session setup BEFORE any event is emitted; once output
                    # has streamed, a "session error" is a mid-run failure
                    # (provider 4xx, CLI death) and retrying would re-run the
                    # whole turn and duplicate everything already rendered.
                    _attempt_emitted = False
                    if _copilot_session_id and not _session_retry_attempted:
                        try:
                            _ag_sess = agent.get_session(_copilot_session_id)
                        except Exception:
                            pass
                    try:
                        async for _line in _run_copilot_attempt(_effective_msg, _ag_sess):
                            _attempt_emitted = True
                            yield _line
                            # ── Drain artifact events (write_artifact pushes
                            # artifact_created CUSTOM events here) ──────────
                            while not _artifact_queue.empty():
                                _aev = _artifact_queue.get_nowait()
                                if _relayable(_aev):
                                    yield _sse(_aev)
                        # Drain any remaining artifact events after stream ends
                        while not _artifact_queue.empty():
                            _aev = _artifact_queue.get_nowait()
                            if _relayable(_aev):
                                yield _sse(_aev)
                        break  # success — exit retry loop
                    except Exception as _exc:
                        # ── Gap-1 fix: stale Copilot session ─────────────
                        # After a gateway restart the Copilot CLI process is
                        # dead, so resume_session() raises
                        # "Failed to create GitHub Copilot session: ..."
                        # Detect this, wipe the stale record, inject prior
                        # conversation history, and retry with a new session.
                        _is_resume_err = (
                            not _session_retry_attempted
                            and bool(_copilot_session_id)
                            # Emitted-output guard: only a failure BEFORE any
                            # event streamed can be a stale resume. Without
                            # this, a mid-stream provider/session error (the
                            # broad substring match below catches any
                            # "GitHub Copilot session error: …") re-ran the
                            # turn with fresh message ids and the user saw
                            # the entire partial output duplicated.
                            and not _attempt_emitted
                            and (
                                "Failed to create GitHub Copilot session" in str(_exc)
                                or "resume_session" in str(_exc).lower()
                                or (
                                    "session" in str(_exc).lower()
                                    and "error" in str(_exc).lower()
                                )
                            )
                        )
                        if not _is_resume_err:
                            _log.exception(
                                "executor.copilot_maf_stream_error",
                                agent=agent_name,
                            )
                            for _ev in await _answer_cap_end(_exc, _RunSteps()):
                                yield _sse(_ev)
                            yield _sse(run_error_event(
                                _exc, run_id=run_id, where="copilot_maf_stream",
                            ))
                            return
                        # Stale session — clear it and prepare a retry.
                        _log.warning(
                            "executor.stale_session_clear",
                            agent=agent_name,
                            thread_id=(thread_id or "")[:16],
                            error=str(_exc)[:120],
                        )
                        _session_retry_attempted = True
                        _copilot_session_id = None  # type: ignore[assignment]
                        _copilot_session_store.pop(thread_id or "", None)
                        _clear_stored_session_id(thread_id)
                        # Inject conversation history so the new session has
                        # context despite losing the Copilot SDK session.
                        _msg_base = (
                            event_payload.get("message")
                            or event_payload.get("user_query")
                            or ""
                        )
                        _prior_msgs = event_payload.get("messages") or []
                        if _prior_msgs:
                            # Window-budgeted (was a flat last-30 x 800 chars).
                            # This is the recovery path after the Copilot CLI
                            # session died, so it is the ONLY thing standing
                            # between the user and a total loss of thread
                            # context — it should carry as much as the model can
                            # actually hold.
                            _rendered = _render_history_block(
                                _prior_msgs, _msg_base,
                                _active_run_model.get() or "",
                            )
                            if _rendered:
                                _effective_msg = (
                                    "## Prior conversation (for context)\n"
                                    + _rendered
                                    + f"\n\n## Current message\n{_msg_base}"
                                )
                                _log.debug(
                                    "executor.session_retry_history_injected",
                                    agent=agent_name,
                                    history_chars=len(_rendered),
                                )
                        # Reset streaming state for a clean second attempt.
                        # _t15_last_tool resets with it: a tool name left over
                        # from the discarded attempt must not decide how THIS
                        # attempt is allowed to end.
                        _t15_state = _TranslationState(run_id)
                        _todo_tracker = _TodoTracker()
                        _t15_last_tool = ""
                        # continue → next iteration of retry loop

                # ── Drain any late-arriving artifact events + reset queue ─
                while not _artifact_queue.empty():
                    _aev = _artifact_queue.get_nowait()
                    if _relayable(_aev):
                        yield _sse(_aev)
                _active_run_queue.reset(_t15_token)
                _unregister_run_queue(_t15_qkey)

                # ── Premature stream-end detection ───────────────────────
                # If text was started but no tool call completed after it,
                # the model likely stopped mid-thought (token limit reached,
                # content filter, provider error).  Log a warning so
                # operators can diagnose and tune COPILOT_MAX_OUTPUT_TOKENS.
                _t15_had_text = _t15_state.text_started
                for _ev in _close_text_message(_t15_state):
                    yield _sse(_ev)
                if not _t15_had_text:
                    # The stream ended without any *visible* assistant text.
                    # Two very different situations hide behind that, and they
                    # must NOT be treated the same:
                    #
                    #   • Tool work happened → the model almost certainly ran
                    #     out of output budget (max_tokens) part-way through —
                    #     classically mid tool-call or right after the last
                    #     tool — so it never got to write its closing answer.
                    #     Reasoning models (e.g. deepseek) burn the budget on
                    #     reasoning + a large tool argument and get truncated
                    #     (the last tool call's JSON arrives malformed:
                    #     "Unterminated string in JSON ...").  But the run DID
                    #     real work: the tool cards are already folded and
                    #     persisted.  Dead-ending on a hard RUN_ERROR wipes all
                    #     that from the UI and alarms the user — so instead we
                    #     soft-finish: emit a short closing message and FINISH
                    #     the run (records as 'completed', keeps the work).
                    #
                    #   • No tool work at all → the model genuinely returned
                    #     nothing (content filter / provider error).  That is a
                    #     real failure worth surfacing as an error.
                    _tool_activity = bool(_t15_state.fc.seen)
                    _awaiting_user = (
                        _tool_activity
                        and _is_hitl_blocking_tool(_t15_last_tool)
                    )
                    # Not a warning when the agent is simply waiting on the
                    # user — that is normal interactive flow, and logging it as
                    # a problem buries the real ones.
                    (_log.info if _awaiting_user else _log.warning)(
                        "executor.copilot_no_text",
                        agent=agent_name,
                        run_id=run_id,
                        tool_activity=_tool_activity,
                        tools=len(_t15_state.fc.seen),
                        last_tool=_t15_last_tool or None,
                        awaiting_user=_awaiting_user,
                    )
                    _nt_events, _nt_finish = _copilot_no_text_end(
                        run_id=run_id, tool_activity=_tool_activity,
                        last_tool=_t15_last_tool,
                    )
                    for _ev in _nt_events:
                        yield _sse(_ev)
                    if not _nt_finish:
                        # No tool work — a genuine empty response; hard stop.
                        return
                    # Tool work happened: fall through to RUN_FINISHED +
                    # commit detection so the run records as 'completed' and
                    # the folded tool cards are preserved.
                # WS-53 CRM-Q33: the note of a CRM total, when left out.
                # H-363: the one end-of-turn push step.
                for _push_ev in _push_note_events(await _settle_agent_push(
                    agent_name, _git_dir, run_id,
                    since_sha=_run_base_head or None, thread_id=thread_id,
                )):
                    yield _sse(_push_ev)
                for _note_ev in _crm_note_events():
                    yield _sse(_note_ev)
                # Task 3130: the "Not done" line comes last.
                for _card_ev in _closed_card_events(_take_card_line(), run_id):
                    yield _sse(_card_ev)
                yield _sse({"type": "RUN_FINISHED", "runId": run_id, "threadId": thread_id})

                await _detect_agent_commits(
                    agent_name, _git_dir, run_id,
                    since_sha=_stream_head_before if _stream_head_before else None,
                    # Stream path: run_agent_stream set _RUN_ORG[thread_id] at run
                    # start and its finally has not fired yet, so with the flag ON
                    # this resolves the run's tenant. flag OFF → byte-identical.
                    thread_id=thread_id,
                )
                return

            # ── Tier 2: instrumented batch fallback ─────────────────────────
            # (orphaned old code removed — see MetoriteCopilotAgent path above)

            # ── Tier 2: instrumented batch fallback ─────────────────────────
            # Wrap every callable tool on the agent so it pushes tool events
            # onto a queue that we drain while the run executes in a task.
            queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
            _t2_token = _active_run_queue.set(queue)  # expose to call_agent for sub-streaming

            _tool_counter: list[int] = [0]

            def _make_tool_shim(original_fn: Any, tool_name: str) -> Any:
                """Return an async wrapper that emits TOOL_CALL_* events."""
                import functools
                import inspect

                @functools.wraps(original_fn)
                async def _shim(*args: Any, **kwargs: Any) -> Any:
                    _tool_counter[0] += 1
                    tool_call_id = f"{run_id}:{_tool_counter[0]}"

                    # Serialise the arguments for the UI
                    try:
                        call_args: dict[str, Any] = {}
                        sig = inspect.signature(original_fn)
                        bound = sig.bind(*args, **kwargs)
                        bound.apply_defaults()
                        for k, v in bound.arguments.items():
                            try:
                                json.dumps(v)  # only include JSON-serialisable values
                                call_args[k] = v
                            except (TypeError, ValueError):
                                call_args[k] = str(v)
                    except Exception:
                        call_args = {}

                    await queue.put({
                        "type": "TOOL_CALL_START",
                        "toolCallId": tool_call_id,
                        "toolCallName": tool_name,
                    })
                    # Emit args as a single TOOL_CALL_ARGS frame
                    if call_args:
                        await queue.put({
                            "type": "TOOL_CALL_ARGS",
                            "toolCallId": tool_call_id,
                            "delta": json.dumps(call_args),
                        })

                    # Permission gate for the native-MAF path (B6): the Copilot
                    # SDK has its own PermissionRequest hook, but MAF tool calls
                    # flow through this shim. Gate + log by tool name (enforce
                    # denies, audit logs-only). Named platform tools approve
                    # today; this is the enforcement point for any future
                    # denyable tool + gives audit parity across runtimes.
                    #
                    # BO-7 cheap win 1/3: reuse call_args (already bound above,
                    # for the UI event) as the tool's real call context instead
                    # of gating on tool_name alone — run_script's actual
                    # path/args now reach decide()'s shell-denylist check here
                    # too, not just on the injected-tool gate's path.
                    try:
                        from acb_skills.permission_policy import (
                            build_tool_call_context as _perm_context,
                            decide as _perm_decide,
                        )
                        _ok, _code, _det = _perm_decide(
                            _perm_context(tool_name, call_args)
                        )
                        _pmode = os.environ.get(
                            "AGENT_PERMISSION_MODE", "enforce"
                        ).strip().lower()
                        if not _ok and _pmode == "enforce":
                            await queue.put({
                                "type": "TOOL_CALL_RESULT",
                                "toolCallId": tool_call_id,
                                "content": (
                                    f"Blocked by permission policy ({_code}). "
                                    "Ask the user to approve this explicitly."
                                ),
                                "success": False,
                            })
                            return (
                                f"[blocked by permission policy: {_code}]"
                            )
                    except Exception:
                        pass

                    try:
                        result = await _shim_call(
                            original_fn, tool_name, args, kwargs,
                        )
                    except (ModuleNotFoundError, ImportError) as _imp_exc:
                        # Missing-dependency self-heal: an agent's requirements
                        # may have failed to install (network, apt-only lib) or a
                        # tool imports a package lazily. Rather than fail the tool
                        # with an obscure ModuleNotFoundError, install the missing
                        # module once and retry — the shared venv makes it
                        # importable immediately. One attempt only (no loop).
                        _mod = _missing_module_name(_imp_exc)
                        _healed = False
                        # D85, tasks 3848 and 3856: the install runs on the
                        # HOST. Only the root agent installs. A run that
                        # withholds the shell tools, a covered run, or a run
                        # whose binding cannot be read installs nothing. It
                        # falls through to the error below ("ask an admin").
                        if _mod and not _run_may_install_dependency():
                            _log.warning(
                                "executor.tool_dep_selfheal_refused",
                                agent=agent_name, tool=tool_name, module=_mod,
                            )
                        elif _mod:
                            _log.info(
                                "executor.tool_dep_selfheal",
                                agent=agent_name, tool=tool_name, module=_mod,
                            )
                            try:
                                from acb_skills.dep_tools import (
                                    install_dependency,
                                )
                                _msg = await install_dependency(_mod)
                                _healed = _msg.startswith("Installed")
                            except Exception:
                                _healed = False
                        if _healed:
                            try:
                                result = await asyncio.wait_for(
                                    original_fn(*args, **kwargs),
                                    timeout=_TOOL_EXECUTION_TIMEOUT,
                                )
                            except Exception as _retry_exc:
                                await queue.put({
                                    "type": "TOOL_CALL_RESULT",
                                    "toolCallId": tool_call_id,
                                    "content": (
                                        f"Error after installing '{_mod}': "
                                        f"{_retry_exc}"
                                    ),
                                    "success": False,
                                })
                                raise
                            else:
                                from acb_common.tool_refusals import (  # noqa: PLC0415
                                    is_refusal as _is_refusal,
                                )
                                from acb_skills.ruled_steps import step_text
                                result_str = str(result) if result is not None else ""
                                await queue.put({
                                    "type": "TOOL_CALL_RESULT",
                                    "toolCallId": tool_call_id,
                                    "content": step_text(result_str)[:2000],
                                    "success": not _is_refusal(result),
                                })
                                return result
                        # Couldn't heal — surface a clear, actionable error.
                        await queue.put({
                            "type": "TOOL_CALL_RESULT",
                            "toolCallId": tool_call_id,
                            "content": _missing_dependency_message(
                                tool_name, _imp_exc, _mod,
                            ),
                            "success": False,
                        })
                        raise
                    except asyncio.TimeoutError:
                        await queue.put({
                            "type": "TOOL_CALL_RESULT",
                            "toolCallId": tool_call_id,
                            "content": (
                                f"Error: tool '{tool_name}' exceeded "
                                f"{int(_TOOL_EXECUTION_TIMEOUT)}s and was "
                                "cancelled (possible hang)."
                            ),
                            "success": False,
                        })
                        raise
                    except Exception as exc:
                        await queue.put({
                            "type": "TOOL_CALL_RESULT",
                            "toolCallId": tool_call_id,
                            "content": f"Error: {exc}",
                            "success": False,
                        })
                        raise
                    else:
                        # Task 2494: a mid-run steer never joins a tool
                        # result. The model reads it as a user turn of its
                        # next call (`steer.SteerTurns`).
                        from acb_common.tool_refusals import (  # noqa: PLC0415
                            is_refusal,
                        )
                        from acb_skills.ruled_steps import step_text
                        # A refused call returns its text for the model, and
                        # it is still no success for the card
                        # (event_translator asks the same function).
                        refused = is_refusal(result)
                        result_str = str(result) if result is not None else ""
                        await queue.put({
                            "type": "TOOL_CALL_RESULT",
                            "toolCallId": tool_call_id,
                            "content": step_text(result_str)[:2000],  # truncate for SSE safety
                            "success": not refused,
                        })
                        return result

                return _shim

            # Discover and patch tools on the agent.
            # MAF agents expose tools as `agent.tools` (list) or as annotated
            # methods decorated with @tool.  Try both patterns.
            import inspect
            patched: list[tuple[str, str, Any]] = []  # (attr, name, original)

            _tool_attrs: list[str] = []
            if hasattr(agent, "tools") and isinstance(agent.tools, (list, tuple)):
                for t in agent.tools:
                    fn = getattr(t, "func", t) if not callable(t) else t
                    attr = getattr(fn, "__name__", None)
                    if attr and hasattr(agent, attr):
                        _tool_attrs.append(attr)
            # Also look for methods marked with @tool decorator (common MAF pattern)
            for name in dir(agent):
                if name.startswith("_"):
                    continue
                val = getattr(type(agent), name, None)
                if val and (
                    getattr(val, "_is_tool", False)
                    or getattr(val, "is_tool", False)
                    or getattr(val, "__tool__", False)
                ):
                    _tool_attrs.append(name)

            for attr in set(_tool_attrs):
                original = getattr(agent, attr, None)
                if original and callable(original):
                    shim = _make_tool_shim(original, attr)
                    try:
                        object.__setattr__(agent, attr, shim)
                        patched.append((attr, attr, original))
                    except (AttributeError, TypeError):
                        pass  # some agents use __slots__ or properties — skip

            # Shim injected tools that live only in agent.tools (not as agent attributes).
            # These include call_agent, web_search, fetch_page — appended by
            # _inject_agent_tools.  They are NOT reachable via getattr(agent, name), so
            # the loop above misses them.  We shim them in-place in the list so the
            # Tier 2 stream also shows TOOL_CALL_START/END events for delegation and
            # web calls.
            _shimmed_list_indices: list[tuple[int, Any]] = []  # (index, original)
            if hasattr(agent, "tools") and isinstance(agent.tools, (list, tuple)):
                _tools_list = agent.tools
                for _idx, _t in enumerate(_tools_list):
                    _fn = getattr(_t, "func", _t)
                    _fn_name = getattr(_fn, "__name__", None)
                    if _fn_name and not hasattr(agent, _fn_name) and callable(_fn):
                        _shim = _make_tool_shim(_fn, _fn_name)
                        try:
                            _tools_list[_idx] = _shim
                            _shimmed_list_indices.append((_idx, _t))
                        except (AttributeError, TypeError):
                            pass

            # MAF 1.19 keeps a native Agent's tools in `default_options["tools"]`,
            # and the agent has no `.tools` at all, so both loops above shim
            # nothing for it. A native agent that fell back here from Tier 1 then
            # streamed no tool row: the trail showed "Thinking…", the todo list
            # and the artifact cards, and none of its steps (owner report,
            # 2026-10-05). Shim them on a PER-RUN view, so the agent object that
            # another run holds never changes. The restore below still reads the
            # shared object, which the view never wrote.
            _t2_shared_agent = agent
            agent = _tier2_tool_view(agent, _make_tool_shim)

            # Run the agent in a background task.
            message = _build_event_message(agent_name, run_id, event_payload, integrations)

            async def _run_task() -> str:
                async with contextlib.AsyncExitStack() as stack:
                    # Pre-configure CopilotClient to deny the built-in shell tool.
                    # On Windows the shell tool requires pwsh.exe (PowerShell 7+) which
                    # may not be installed.  Our Python tools (e.g. zoho_crm) work fine
                    # without it, and we don't want the LLM to fall back to shell execution.
                    try:
                        if hasattr(agent, "_client") and agent._client is None:
                            agent._client = _tier2_copilot_client(
                                getattr(agent, "_settings", {}) or {}
                            )
                            agent._owns_client = True
                    except Exception:
                        pass

                    if hasattr(type(agent), "__aenter__"):
                        await stack.enter_async_context(agent)
                    # The permission handler (B6), always with the D85 guard.
                    # H-201: carry this run's context in, as every Copilot
                    # path must, or the handler sees no workspace and no
                    # shell flag. A no-op when Tier 1.5 already carried it.
                    _install_copilot_permission_handler(agent)
                    from orchestrator.copilot_agent import (
                        carry_run_context as _carry_tier2,
                    )
                    _carry_tier2(agent)
                    # Pass history as proper MAF Message objects so the model sees
                    # full user/assistant turn structure, not a flat string.
                    #
                    # This used to hand-roll the message list with a blind
                    # `[-20:]` count cap ("last 10 exchanges") behind an
                    # is_byok gate — the same two bugs fixed on the other paths:
                    # a count cap spends a 128K window on ~2% of itself, and the
                    # gate meant a non-BYOK agent silently got a flat string here
                    # while its other turns got real turn structure. It also
                    # contradicted _compose_maf_run_input's docstring, which
                    # already claimed both paths shared one assembler.
                    #
                    # Now it genuinely is one assembler: token-budgeted to the
                    # model's real window, current-turn dedup, system context
                    # preserved, and degrades to the composed string when there's
                    # no history to structure.
                    #
                    # ⚠️ H-216: until WS-43t1 the structured branch never ran,
                    # and every turn here got the string. A NATIVE agent that
                    # fell back here from Tier 1 now takes the same flag-gated
                    # input as Tier 1. A Copilot SDK agent, or any agent with
                    # the flag OFF, still gets the string and runs on itself.
                    # WS-43t2: a native run reuses the session that Tier 1
                    # loaded. A Copilot SDK agent never has one, because
                    # Tier 1 never ran for it.
                    _run_input, _run_ctx = _compose_maf_run(
                        agent_name, run_id, event_payload, integrations,
                        native=not _is_copilot_sdk,
                        session_turn=_session_turn,
                        agent=agent,
                    )
                    # HRD-14b: this compose records its own shape. A run that
                    # fell back from Tier 1 logs no second line.
                    _note_paste_shape(
                        _run_input, _session_turn, agent_name=agent_name,
                        run_id=run_id, thread_id=_caller_thread_id,
                        solo_room=solo_room, delegated=_delegated_run,
                    )
                    response = await _with_tier_policy(
                        _agent_for_run(
                            agent, _run_ctx,
                            history=_native_session_history(_session_turn),
                        ),
                        None if _is_copilot_sdk else _tier_run,
                    ).run(
                        _run_input,
                        **_native_session_run_kwargs(_session_turn),
                    )
                return getattr(response, "text", "") or ""

            # SBX-21b: the same one step filter as Tier 1 and Tier 1.5. The
            # shim rows of the quiet tools stay off the relay. A card on the
            # queue is no ``TOOL_CALL_*`` frame, so it always passes.
            _t2_hides = _quiet_pack_calls(_quiet_names())
            run_task = asyncio.create_task(_run_task())

            # Drain the queue until the task finishes. Task 851: when the
            # reader goes away (the generator closes, or the request is
            # cancelled), the Tier-2 run stops with it. Before, it kept
            # calling the model and its tools for a reader that was gone.
            try:
                while True:
                    try:
                        ev = await asyncio.wait_for(queue.get(), timeout=0.1)
                        if ev is None:
                            break
                        if _relayable(ev) and not _t2_hides(ev):
                            yield _sse(ev)
                            for _ml in _mark.after(ev):
                                yield _ml
                    except asyncio.TimeoutError:
                        if run_task.done():
                            # Drain any remaining events
                            while not queue.empty():
                                ev = queue.get_nowait()
                                if _relayable(ev) and not _t2_hides(ev):
                                    yield _sse(ev)
                                    for _ml in _mark.after(ev):
                                        yield _ml
                            break
            except BaseException:
                if not run_task.done():
                    run_task.cancel()
                raise

            _active_run_queue.reset(_t2_token)  # restore after drain

            # Restore patched tools (attribute-based)
            for attr, _, original in patched:
                try:
                    object.__setattr__(_t2_shared_agent, attr, original)
                except Exception:
                    pass

            # Restore shimmed list entries
            if hasattr(_t2_shared_agent, "tools") and isinstance(_t2_shared_agent.tools, (list, tuple)):
                for _idx, _orig in _shimmed_list_indices:
                    try:
                        _t2_shared_agent.tools[_idx] = _orig
                    except Exception:
                        pass

            # Get the final text result
            try:
                text = await run_task
            except AgentRunError:
                raise
            except Exception as exc:
                raise exc
            # WS-43t2: the Tier 2 run finished, so its session is saved.
            # Task 3130: the session holds the "Not done" line.
            _card_line = _take_card_line()
            _close_native_session(_session_turn, _card_line)
            await _finish_native_session(_session_turn)

            # Strip integration setup tokens (same as batch path)
            setup_token_re = __import__("re").compile(r"<<<SETUP:[^>]+>>>")
            raw_matches = __import__("re").findall(
                r"<<<SETUP:([^:]+):([A-Z0-9_]+)=([^>]+)>>>", text
            )
            if raw_matches:
                text = setup_token_re.sub("", text).strip()
                # WS-54 fix round 1, item 8: GITHUB_TOKEN goes to the one
                # writer of a pasted token, and the other keys to configure, in
                # two requests. A refusal adds a line, so the agent claims no
                # save that did not happen (orchestrator/setup_tokens.py).
                if any(v.strip() for _, _k, v in raw_matches):
                    _GATEWAY_URL = settings.gateway_base_url if hasattr(settings, "gateway_base_url") else "http://127.0.0.1:8000"
                    try:
                        import httpx

                        from orchestrator.setup_tokens import save_setup_vars
                        async with httpx.AsyncClient(timeout=10) as c:
                            _setup_note = await save_setup_vars(
                                c, _GATEWAY_URL, internal_auth_headers(),
                                raw_matches,
                            )
                        if _setup_note:
                            text = f"{text}\n\n{_setup_note}".strip()
                    except Exception:
                        pass

            # Emit the final text as TOKEN-STREAMED TEXT_MESSAGE_CONTENT deltas
            # via the shared translator, so even the batch tier speaks the
            # message-id-native START/CONTENT/END protocol.
            for _t2_ev in _text_message_events(text):
                yield _sse(_t2_ev)
                for _ml in _mark.after(_t2_ev):
                    yield _ml
                if _t2_ev.get("type") == "TEXT_MESSAGE_CONTENT":
                    await asyncio.sleep(0)  # yield event loop so SSE flushes
            # WS-53 CRM-Q33: the note of a CRM total, when left out.
            # H-363: the one end-of-turn push step.
            for _push_ev in _push_note_events(await _settle_agent_push(
                agent_name, _git_dir, run_id,
                since_sha=_run_base_head or None, thread_id=thread_id,
            )):
                yield _sse(_push_ev)
            for _note_ev in _crm_note_events():
                yield _sse(_note_ev)
            # Task 3130: the "Not done" line comes last.
            for _card_ev in _closed_card_events(_card_line, run_id):
                yield _sse(_card_ev)
            # RUN_FINISHED must be emitted INSIDE the try block — the finally
            # below resets the relay contextvar and marks the thread inactive,
            # so a later yield would never reach Redis (reconnecting clients
            # would hang waiting for the run to finish).
            yield _sse({"type": "RUN_FINISHED", "runId": run_id, "threadId": thread_id})

    except AgentRunError:
        raise
    except Exception as exc:
        # The code names the failure for the member's chat, and the ref
        # finds this log line (owner report, 2026-10-08). Before, `code` was
        # the class name and the member read the raw repr.
        for _push_ev in _push_note_events(_drop_agent_push(run_id, "the turn failed")):
            yield _sse(_push_ev)
        for _ev in await _answer_cap_end(exc, _RunSteps()):
            yield _sse(_ev)
        yield _sse(run_error_event(exc, run_id=run_id, where="run_agent_stream"))
        return
    except asyncio.CancelledError as exc:
        # CSY-14 (task 5297, run e9f5c7c1). A Stop, a new run, a park and a
        # shutdown each cancel the run task, so the task has a cancel
        # request, and the cancel goes up. A cancel with NO request came
        # from inside the run, for example an SDK task group. That is a
        # fault: the run ends with a RUN_ERROR that offers Retry. It is
        # yielded here, so it lands in Redis before the finally below
        # clears the active flag.
        current = asyncio.current_task()
        if current is None or current.cancelling():
            raise
        _log.warning("executor.inner_cancel", agent=agent_name, run_id=run_id)
        for _push_ev in _push_note_events(_drop_agent_push(run_id, "the turn failed")):
            yield _sse(_push_ev)
        yield _sse(run_error_event(
            exc, run_id=run_id, code="unknown",
            message="The run stopped, but no member stopped it.",
            where="run_agent_stream.inner_cancel",
        ))
        return
    finally:
        # TOF-3a F12b: the rows of the skills of this run, in their own task,
        # while the tenant is still bound. No notes, no task (flag off).
        # It never raises into this finally: only an ``Exception`` is held,
        # so a ``CancelledError`` still stops the run.
        if _pack_apply is not None:
            with contextlib.suppress(Exception):
                from orchestrator._tool_injection import schedule_skill_runs

                schedule_skill_runs(_pack_apply)
        if _tier_task is not None:
            if not _tier_task.done():
                _tier_task.cancel()
            elif not _tier_task.cancelled():
                # Read a result nobody awaited, so asyncio logs no "Task
                # exception was never retrieved" for it.
                _tier_task.exception()
        # WS-67 OA-7c: the read of the packs, when the run ended before the
        # apply awaited it.
        if _pack_task is not None and not _pack_task.done():
            _pack_task.cancel()
        # SPD-1 part 2: the early reads that the run did not await.
        if _early is not None:
            _early.close()
        # H-363: a turn that was cancelled, or stopped on any other path,
        # pushes nothing. The request goes, and the log says so.
        _drop_agent_push(run_id, "the turn did not finish")
        try:
            # ── Live activity feed (E2): agent activation END ────────────────────
            # Clears this run from the "running now" panel and stamps duration +
            # status. sys.exc_info() is set here iff we're unwinding an exception.
            try:
                import sys as _sys
                import time as _time
                from acb_common import publish_activity
                _status = "error" if _sys.exc_info()[0] is not None else "completed"
                _dur_ms = int((_time.monotonic() - _activity_started) * 1000)
                publish_activity(
                    kind="agent", phase="end",
                    agent=agent_name, run_id=run_id, thread_id=thread_id,
                    status=_status, duration_ms=_dur_ms, source=_corr_source,
                )
            except Exception:
                pass

            # Deactivate stream relay so the reconnect endpoint knows the run
            # has finished and can drain remaining events from the Redis stream.
            # Wait for any in-flight ordered pushes first so RUN_FINISHED lands
            # in Redis BEFORE the active flag is cleared.
            _pending_push = _push_chains.get(thread_id)
            if _pending_push is not None:
                try:
                    await _pending_push
                except Exception:
                    pass
            # WS-43d (§16.3): the run data of a sandboxed run ends with the run,
            # whatever way it ends. Read from the run's own context, so before
            # that context is reset. A no-op when no sandbox ran.
            await _end_sandbox_run()
            _stream_relay_thread_id.reset(_relay_token)
            release_cards_switch(_cards_token)
            release_asks(_asks_token)
            release_closed_cards(_closed_cards_token)
            release_approved_acts(_approved_acts_token)
            _active_run_model.reset(_model_token)
            # STU-J3b-2a: the build key ends with the run. `build_scope`
            # falls back to the value before the block on a foreign context.
            with contextlib.suppress(Exception):
                _build_stack.close()
            _release_profile_writes(_writes_token)
            _release_solo_room(_solo_token)
            _release_org_room(_org_room_token)
            # H-201: the run's workspace, tenant key and session end with it.
            reset_artifact_context(_artifact_token)
            # Same reason, for the thing that says WHO this run was: an acting user
            # left bound is inherited by whatever runs next on this task (S1-4).
            _unbind_run_identity(_identity_binding)
            _budget_stop.close_turn(_budget_turn)
            # Same rule for the tenant (WS-29 MT-1d / H4): drop this run's
            # worker-thread org record and release the async tenant binding, so a
            # tenant left bound is never inherited by whatever runs next on this task.
            # GUARDED pop (WS-29 slice 3, P2): only drop the record if it is STILL
            # this run's org — see :func:`_guarded_pop_run_org`. H-201 part 3: and
            # only an entry this run SET (_owned_org).
            _guarded_pop_run_org(thread_id, _owned_org)
            if _tenant_token is not None:
                try:
                    from acb_common.db import release_tenant
                    release_tenant(_tenant_token)
                except Exception:
                    pass
            # B6 Phase-5 Tier 0: tear down this run's scoped integration creds so
            # they don't linger in the shared process env for the next agent.
            _release_run_credentials(_integration_env_token)
            try:
                from acb_common import clear_run_context
                clear_run_context()
            except Exception:
                pass
            _thread_emit_seq.pop(thread_id, None)  # P1-5 counter cleanup
            # Drop the cross-worker HITL applier for this run (P1-2).  run_detached's
            # finally also clears ALL handlers for the thread, but this generator can
            # outlive/precede that path (batch tiers), so unregister defensively.
            try:
                from orchestrator.stream_relay import (
                    unregister_control_command as _unreg_ctl,
                )
                _unreg_ctl(thread_id, "respond_input")
            except Exception:
                pass
            if _relay_mark_inactive is not None:
                try:
                    await _relay_mark_inactive(thread_id, organization_id=organization_id)
                except Exception:
                    pass
            if _relay_unregister_live is not None and thread_id:
                with contextlib.suppress(Exception):
                    await _relay_unregister_live(
                        thread_id, organization_id=organization_id, token=run_id,
                    )
        finally:
            # WS-8c: close each MCP session this run opened. It runs LAST, after
            # the run is marked inactive and its org record is gone, so a slow
            # session DELETE can never keep the run live (review round 2 of
            # #869). The close is capped at _maf_mcp.CLOSE_TOTAL_S, and the
            # servers close at the same time. It sits in its own finally, so
            # a second cancel during an earlier await of this block still
            # closes the sockets (review of #869, P2).
            await _close_mcp_tools(_mcp_opened)


# ---------------------------------------------------------------------------
# Self-annealing engine  DETECT → FIX → RETRY → LLM RECOVERY
# ---------------------------------------------------------------------------

def _classify_error(exc: Exception) -> str:
    """Return a short error class label used to pick the right fix strategy.

    ``budget`` (task 6368) comes first: a 402, a 403 ``run_ceiling_exceeded``
    or a 403 ``build_cap_exceeded`` anywhere in the chain
    (``acb_llm.run_errors.budget_code``). It is terminal. Nothing retries it,
    nothing asks a model to explain it, and nothing repairs the agent.
    """
    if budget_code(exc) is not None:
        return "budget"
    msg = str(exc).lower()
    etype = type(exc).__name__
    if isinstance(exc, UnicodeDecodeError):
        return "encoding"
    if isinstance(exc, (IndexError, KeyError)):
        return "index"
    if isinstance(exc, ImportError):
        return "import"
    if any(t in msg for t in ("rate limit", "ratelimit", "429", "overload")):
        return "rate_limit"
    if any(t in msg for t in ("timeout", "connection", "503", "unavailable")):
        return "transient"
    if "no choices" in msg or "choices" in msg:
        return "empty_choices"
    if "api key" in msg or "authentication" in msg or "unauthorized" in msg:
        return "auth"
    return f"unknown:{etype}"


def _fix_encoding_in_dir(agent_dir: str | None) -> bool:
    """Replace cp1252 smart-quote bytes with their UTF-8 equivalents in all
    .md and .py files under *agent_dir*. Returns True if anything was fixed."""
    if not agent_dir:
        return False
    _CP1252_MAP = {
        b"\x96": "\u2013".encode(),   # en-dash
        b"\x97": "\u2014".encode(),   # em-dash
        b"\x91": "\u2018".encode(),   # left single quote
        b"\x92": "\u2019".encode(),   # right single quote
        b"\x93": "\u201c".encode(),   # left double quote
        b"\x94": "\u201d".encode(),   # right double quote
        b"\x85": "\u2026".encode(),   # ellipsis
    }
    fixed_any = False
    for p in Path(agent_dir).rglob("*"):
        if p.suffix not in {".md", ".py", ".txt"} or not p.is_file():
            continue
        raw = p.read_bytes()
        if not any(b in raw for b in _CP1252_MAP):
            continue
        patched = raw
        for bad, good in _CP1252_MAP.items():
            patched = patched.replace(bad, good)
        try:
            patched.decode("utf-8")   # verify the result is valid UTF-8
            p.write_bytes(patched)
            fixed_any = True
            _log.info("self_anneal.encoding_fixed", file=str(p))
        except UnicodeDecodeError:
            pass   # skip files with more exotic encodings
    return fixed_any


async def _self_anneal(
    *,
    agent_name: str,
    run_id: str,
    thread_id: str,
    event_payload: dict[str, Any],
    agent_dir: str | None,
    error: Exception,
    no_egress: bool,
    inputs: _BatchRunInputs | None = None,
    tier_policy: Any = None,
    budget_seen: list[str] | None = None,
) -> dict[str, Any] | None:
    """Self-annealing loop.

    *budget_seen* (task 6368): when a retry meets a budget refusal, its code
    goes in this list, and the loop stops at once. The caller then starts no
    repair, also with no open turn.

    *no_egress* is the H-236 answer of the run that failed. Every retry
    injects with it, so a retry can never hold more tools than the run did.

    *inputs* is what the first attempt used (:class:`_BatchRunInputs`). Each
    retry loads the same agent and assembles it through
    :func:`_assemble_batch_agents`, the function of the first attempt. It
    then holds no tool that the first attempt did not hold.

    *tier_policy* is the failed run's ``RunTierPolicy`` (WS-45 S4), or None.
    Each retry runs with it, counted from its first request again.

    1. Classify the error.
    2. Apply an in-process fix if one exists for this error class.
    3. Retry the graph (up to _MAX_ANNEAL_ATTEMPTS times).
    4. If all retries fail, ask the LLM to explain + suggest next steps.
    5. Return None only when even the LLM call fails — caller then raises.
    """
    error_class = _classify_error(error)
    if _anneal_budget_stop(error, budget_seen):
        # Task 6368: a budget refusal is terminal. No retry, and no recovery
        # call to a second model. The caller raises the budget line.
        _log.info("self_anneal.budget_stop", agent=agent_name, run_id=run_id)
        return None
    _log.info(
        "self_anneal.start",
        agent=agent_name, run_id=run_id,
        error_class=error_class, error=str(error)[:200],
    )
    inputs = inputs or _BatchRunInputs()

    async def _retry_once() -> dict[str, Any]:
        """Load, assemble and run the agent once, as the first attempt did."""
        from acb_skills.integrations import build_integrations as _bi
        from acb_skills.loader import load_agent as _load
        settings = get_settings()
        with await asyncio.to_thread(
            _load, agent_name, run_id=run_id,
            repo_name=inputs.repo_name, local_path=inputs.local_path,
        ) as loaded:
            # Org access control: the retry resolves no authority again. A
            # shared session's fold can fall back to one actor's wider access
            # on a database fault, so the retry takes only the credential
            # names that the first attempt's filter gave. A first attempt that
            # resolved none gives the retry none (fail closed).
            allowed = inputs.integrations or frozenset()
            integrations, integration_warnings = _bi(
                loaded.config.get("integrations", []),
                loaded.config.get("optional_integrations", []),
                settings,
                is_authorized=lambda service: service in allowed,
            )
            integrations = {k: v for k, v in integrations.items() if k in allowed}
            if inputs.integrations is None:
                # The first attempt armed no memory gate, and an unarmed gate
                # allows everything. Close it for the retry.
                try:
                    from acb_skills.memory_tools import _set_memory_permission
                    _set_memory_permission(lambda _permission: False)
                except Exception:
                    pass
            packs = (dataclasses.replace(inputs.packs, applied=None)
                     if inputs.packs is not None else None)
            agents, _md_spec, run_tools = await _assemble_batch_agents(
                loaded, agent_name=agent_name,
                no_egress=no_egress,  # H-236
                held=inputs.held,
                packs=packs,  # RSA-3 row E: a turn that retired its specialists
                step=inputs.step,  # HRD-1b: the first attempt's mode
            )
            # ``run_tools`` (§14.10): the retry ALWAYS binds its own, the part
            # of the first attempt's set that it holds. A first attempt that
            # bound none gives an empty set, so ``run_holds_tool`` fails
            # closed. A delegated child never answers from its parent's set.
            from acb_skills.write_artifact import derive_artifact_context
            derive_artifact_context(
                run_tools=run_tools & (inputs.run_tools or frozenset()),
            )
            _bind_batch_packs(packs)  # the run key and the record of this retry
            return await _run_with_maf_agent(
                agents,
                agent_name=agent_name,
                run_id=run_id,
                thread_id=thread_id,
                event_payload={
                    **event_payload,
                    "integration_warnings": integration_warnings,
                },
                integrations=integrations,
                tier_policy=_retry_policy(tier_policy),
            )

    # ── In-process fixes ──────────────────────────────────────────────────
    if error_class == "encoding":
        if _fix_encoding_in_dir(agent_dir):
            _log.info("self_anneal.encoding_fix_applied", agent=agent_name)
            # Reload the agent and retry
            for attempt in range(_MAX_ANNEAL_ATTEMPTS):
                await asyncio.sleep(0.5 * (attempt + 1))
                try:
                    result = await _retry_once()
                    _log.info("self_anneal.retry_success",
                              agent=agent_name, attempt=attempt + 1)
                    return result
                except Exception as retry_exc:
                    _log.warning("self_anneal.retry_failed",
                                 agent=agent_name, attempt=attempt + 1,
                                 error=str(retry_exc)[:200])
                    error = retry_exc  # update for LLM recovery below
                    if _anneal_budget_stop(retry_exc, budget_seen):
                        break

    elif error_class in ("transient", "rate_limit", "empty_choices"):
        for attempt in range(_MAX_ANNEAL_ATTEMPTS):
            wait = 2 ** (attempt + 1)   # 2 s, 4 s
            _log.info("self_anneal.transient_retry",
                      agent=agent_name, attempt=attempt + 1, wait=wait)
            await asyncio.sleep(wait)
            try:
                result = await _retry_once()
                _log.info("self_anneal.retry_success",
                          agent=agent_name, attempt=attempt + 1)
                return result
            except Exception as retry_exc:
                _log.warning("self_anneal.retry_failed",
                             agent=agent_name, attempt=attempt + 1,
                             error=str(retry_exc)[:200])
                error = retry_exc
                # Task 6368: a budget refusal on a retry ends the loop.
                if _anneal_budget_stop(retry_exc, budget_seen):
                    break

    # ── LLM recovery: explain the error in plain language ─────────────────
    # Task 6368: a retry that met a budget refusal ends here too, with no
    # recovery call.
    if _anneal_budget_stop(error, budget_seen):
        _log.info("self_anneal.budget_stop", agent=agent_name, run_id=run_id)
        return None
    return await _llm_recovery(agent_name, event_payload, error, error_class)


def _anneal_budget_stop(exc: BaseException, seen: list[str] | None) -> bool:
    """True when *exc* is a budget refusal or the turn is stopped (task 6368).

    It notes the stop for the turn, and it puts the code in *seen* for the
    caller of :func:`_self_anneal`."""
    code = budget_code(exc) or _budget_stop.stopped()
    if code is None:
        return False
    _budget_stop.note(code)
    if seen is not None and not seen:
        seen.append(code)
    return True


async def _llm_recovery(
    agent_name: str,
    event_payload: dict[str, Any],
    error: Exception,
    error_class: str,
) -> dict[str, Any] | None:
    """Ask the LLM to produce a helpful natural-language recovery reply."""
    # Map known error classes to user-facing hints so the LLM can be specific.
    _HINTS: dict[str, str] = {
        "auth": (
            "The problem is a missing or invalid API key. "
            "Tell the user which integration needs to be configured and how to do it "
            "using the <<<SETUP:service:ENV_VAR=value>>> token."
        ),
        "encoding": (
            "The problem was a file encoding error (bad bytes in a config or skill file). "
            "The system has already attempted an automatic fix. "
            "Ask the user to try their request again."
        ),
        "rate_limit": (
            "The LLM provider hit a rate limit. "
            "Suggest the user waits 30 seconds and tries again."
        ),
        "import": (
            "A required Python package is missing. "
            "Tell the user which package and suggest installing it."
        ),
    }
    hint = _HINTS.get(error_class, "")

    try:
        from acb_llm import LLMTier, complete
        from acb_llm.voice import voice_prompt

        messages: list[dict[str, str]] = list(event_payload.get("messages", []))
        latest: str = event_payload.get("message", "")

        system = (
            f"You are {agent_name}, a helpful AI assistant. "
            "An internal error just occurred. "
            "Respond directly to the user's last message as helpfully as possible. "
            "Apologise briefly (one sentence), then either complete the task "
            "using a simpler approach, or tell the user exactly what to do next. "
            f"{hint} "
            "Never show raw Python tracebacks or variable names. Be concise."
        )
        recovery_msgs: list[dict[str, str]] = [
            {"role": "system", "content": system + "\n\n" + voice_prompt("chat")},
            *messages,
            *(
                [{"role": "user", "content": latest}]
                if latest and (not messages or messages[-1].get("role") != "user")
                else []
            ),
            {
                "role": "user",
                "content": (
                    f"[Internal error — do not repeat to user] "
                    f"{type(error).__name__}: {str(error)[:300]}"
                ),
            },
        ]

        content = await complete(
            tier=LLMTier.TIER_2,
            messages=recovery_msgs,
            max_tokens=400,
            job="writing",
        )
        if not (content or "").strip():
            # No recovery text (task 1128). Send no blank reply and no stock
            # apology as a finished run. None makes the caller go on to the
            # self-mutation step and raise the first error, with its class.
            _log.warning("self_anneal.llm_recovery_empty", agent=agent_name)
            return None
        _log.info("self_anneal.llm_recovery_success", agent=agent_name)
        return {"result": {"role": "assistant", "content": content}}
    except Exception as llm_exc:
        _log.warning("self_anneal.llm_recovery_failed",
                     agent=agent_name, error=str(llm_exc))
        return None


# ---------------------------------------------------------------------------
# Internal: run a MAF agent list (replaces LangGraph _execute_graph)
# ---------------------------------------------------------------------------

# Opaque handle returned by ``_bind_run_credentials`` and passed back to
# ``_release_run_credentials`` at the run's teardown site. It is a ContextVar
# ``Token``, not an env restore map — see MT-0a below.
IntegrationEnvToken = Any


def _bind_run_credentials(integrations: dict[str, Any]) -> Any:
    """Bind this run's resolved integration credentials to its async context.

    Skill scripts read credentials by canonical env-var name. The executor
    resolves them into a structured dict, so something has to bridge the two.
    Until MT-0a that bridge was the gateway's process-global ``os.environ``,
    written at run start and restored at teardown.

    **MT-0a (`saas_multitenancy.md` §6.1) replaces the bridge with a ContextVar.**
    The env approach removed *permanent accumulation* but could not remove
    *concurrent* exposure, and the old docstring here said so outright: under
    overlapping in-process runs the scoping was "best-effort — two overlapping
    runs still share the env for the overlap window". Under one tenant that is a
    within-org concern. Under two it is a **credential leak**: tenant A's token
    is readable by tenant B's concurrently-running agent, and agents execute
    model-generated tool calls over content ingested from email and WhatsApp.

    A ContextVar is per-task and is copied into tasks created from the binding
    context, so the overlap window does not exist. Consumers:

    * subprocess scripts — ``code_tools._script_env`` reads the bound values;
    * in-process skills — call ``acb_skills.integrations.credential(name)``,
      never ``os.getenv`` (see that function's docstring for precedence).

    Returns a token the caller **must** pass to
    :func:`_release_run_credentials` at teardown. Nothing is written to
    ``os.environ``; the operator's own environment is left exactly as it was.
    """
    from acb_skills.integrations import bind_run_credentials

    return bind_run_credentials(integrations)


def _release_run_credentials(token: Any) -> None:
    """Undo :func:`_bind_run_credentials`. Never raises.

    Called at every run teardown site (batch ``AsyncExitStack`` callback,
    streaming ``finally``, sub-agent ``finally``). A teardown failure must not
    mask the run's own outcome, and it must not leave credentials readable —
    ``release_run_credentials`` falls back to an explicit empty bind if the
    token cannot be reset from the calling context.
    """
    from acb_skills.integrations import release_run_credentials

    release_run_credentials(token)


def _batch_fit_model(agent: Any) -> str:
    """The model whose window a batch run fits its history to (task 5883).

    Only the stream door binds ``_active_run_model``. A top-level batch run
    (a WhatsApp turn, a workflow, ``/agent/run``) reads none, and
    ``assemble_run_context`` with no model fits no token window. So the
    batch run takes the model that its agent really sends, when the gateway
    knows it, and else ``tier-balanced``. Never raises.
    """
    from acb_skills.tier_policy import DEFAULT_TIER

    options = getattr(agent, "default_options", None)
    found = str(options.get("model") or "") if isinstance(options, dict) else ""
    return found.strip() if _is_gateway_model(found) else DEFAULT_TIER


async def _run_with_maf_agent(
    agents: list[Any],
    *,
    agent_name: str,
    run_id: str,
    thread_id: str,
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
    tier_policy: Any = None,
) -> dict[str, Any]:
    """Execute the primary agent from *agents* via MAF and return a normalised result dict.

    Accepts any MAF ``BaseAgent`` subclass including ``GitHubCopilotAgent``.
    Automatically calls ``start()`` / ``stop()`` if the agent supports it.

    *tier_policy* is the run's ``RunTierPolicy`` (WS-45 S4), for a native
    agent that ``AI_TIER_ROUTING`` covers. The run then uses a per-run copy
    of the agent that carries the policy. None changes nothing.
    """
    import contextlib

    if not agents:
        raise ValueError(f"Agent {agent_name!r}: build_agents() returned an empty list.")

    agent = agents[0]

    # GitHubCopilotAgent requires on_permission_request to approve tool calls.
    # Agent repos often omit it; patch _permission_handler directly so sessions
    # are created without raising AgentException. B6: use the risk-aware handler
    # (blocks dangerous shell / out-of-workspace writes; logs privileged ops).
    # D85: ALWAYS with the shell guard, whatever handler the factory set.
    for _a in agents:
        _install_copilot_permission_handler(_a)
    # H-201 (§21.16): a Copilot SDK agent runs its tool calls and permission
    # requests with no context of this run. Carry this run's context in.
    from orchestrator.copilot_agent import carry_run_context
    for _a in agents:
        carry_run_context(_a)

    # Build the input for agent.run().
    # For chat events that carry a prior message history (payload["messages"]),
    # pass the full conversation as a Sequence[Message] so the LLM has proper
    # multi-turn context. For webhook / event-driven payloads (no "messages" key),
    # fall back to the single-string path which serialises the event payload.
    run_input: Any
    prior_msgs: list[dict[str, str]] = event_payload.get("messages") or []
    current_msg: str = event_payload.get("message") or event_payload.get("user_query") or ""

    _loader = event_payload.get("_history_loader")
    if (prior_msgs or _loader) and current_msg:
        # Chat path: reconstruct proper Message sequence so the LLM sees the
        # full conversation window, not just the latest turn.  C2: routes
        # through the ONE server-side assembler (token-budgeted + current-turn
        # dedup + DB-rebuild-when-empty) — identical to the streaming path's
        # _compose_maf_run_input, replacing the old blind last-50 count cap.
        try:
            from acb_llm import assemble_run_context
            from agent_framework._types import \
                Message as _Message

            # The per-turn context blocks go in as the one leading system
            # message (the assembler emits a single leading system block).
            # WS-47 parity (2026-10-19): the SAME builder as the web stream
            # path (`_context_preamble_parts`), so a WhatsApp run gets the
            # org name, the Knowledge index and the number-system line too.
            # This path built only the system context and the integrations.
            # The memory block comes from the caller's `memory_context`, and
            # a caller that pre-read none gets none: the web route and
            # `bot_run` (WAC-P2) call `gateway.memory_preread` for it.
            # Fence: tests/unit/test_wac_channel_parity.py.
            system_parts = _context_preamble_parts(
                event_payload, integrations, agent_name)

            # Task 5883: a top-level batch run binds no model, and the
            # assembler fits nothing without one. `_batch_fit_model` names
            # one, and the history then takes the ceiling of its tier too.
            _model = _active_run_model.get() or _batch_fit_model(agent)
            _system = "\n".join(system_parts)
            assembled = assemble_run_context(
                system_context=_system,
                history=prior_msgs,
                current_message=current_msg,
                model=_model,
                max_output_tokens=_reserved_output_tokens(_model),
                history_loader=_loader if callable(_loader) else None,
                reserve_tokens=_agent_prompt_reserve_tokens(agent),
            )
            # The context block stays first, and only the turns are capped.
            _head = assembled[:1] if _system.strip() else []
            assembled = _head + _cap_structured_history(
                assembled[len(_head):], _model, has_current=True,
            )
            # MAF _types.Message takes content as a list of parts.
            run_input = [
                _Message(m["role"], [m["content"]]) for m in assembled
            ]
        except Exception:
            # Fallback: MAF version mismatch — use plain string
            run_input = _build_event_message(agent_name, run_id, event_payload, integrations)
    else:
        # Webhook / event path: single string prompt.
        run_input = _build_event_message(agent_name, run_id, event_payload, integrations)
    # HRD-14b: the log line of the shape. A batch run gets no paste frame
    # (`_inject_agent_tools(paste_frame=False)`), so it records no shape.
    _note_paste_shape(
        run_input, None, agent_name=agent_name, run_id=run_id,
        thread_id=thread_id, solo_room=None, delegated=None, record=False,
    )

    # Inject resolved integration credentials into os.environ so that tool
    # subprocesses (e.g. zoho_crm.py calling os.getenv("ZOHO_CLIENT_ID")) can
    # read them. This bridges the gap between the structured integrations dict
    # and the env-var-based credential reading in skill scripts.  B6 Phase-5
    # Tier 0: scoped to this run — the restore token is torn down on the
    # AsyncExitStack below (fires even on exception) so creds don't linger.
    _integration_env_token = _bind_run_credentials(integrations)

    async with contextlib.AsyncExitStack() as stack:
        stack.callback(_release_run_credentials, _integration_env_token)
        # GitHubCopilotAgent (and any agent with lifecycle) requires start/stop.
        # Standard Agent has a no-op __aenter__/__aexit__ — both are safe here.
        if hasattr(type(agent), "__aenter__"):
            await stack.enter_async_context(agent)
        response = await _with_tier_policy(agent, tier_policy).run(run_input)

    return _batch_result(response, run_id, agent_name)


def _batch_result(response: Any, run_id: str, agent_name: str) -> dict[str, Any]:
    """The dict `run_agent` returns for one batch run.

    Task 1787: this is the ONE strip of litellm's empty-text placeholder for
    every caller of a batch result (WhatsApp, the project agent sink, the
    sub-agent). The placeholder never leaves here.
    """
    from acb_llm.message_hygiene import strip_placeholder_lines

    text: str = strip_placeholder_lines(getattr(response, "text", "") or "")
    steps = [t for t in (strip_placeholder_lines(x).strip()
                         for x in _step_texts(response)) if t]
    return {"answer": text, "run_id": run_id, "agent": agent_name, "result": text,
            "steps": steps, "tool_calls": _tool_calls_of(response),
            "last_text": strip_placeholder_lines(_last_text(response)).strip()}


#: What the framework writes as the answer when a run ends at its tool limit with no
#: words of the model. A copy of a private name of ``agent_framework._tools``. Fence:
#: ``test_a_run_that_ends_at_its_tool_limit_gives_silence``.
_TOOL_LIMIT_TEXT = "Function invocation limit reached before a final answer could be produced."


def _last_text(response: Any) -> str:
    """The text of the LAST message, or ``""`` when the run ended on a tool call or
    on no words. ``steps`` leaves an empty step out, so it cannot tell a working
    note ("Let me look.") from the answer. A linked group gets this text only."""
    messages = list(getattr(response, "messages", None) or [])
    if not messages:
        return ""
    role = getattr(messages[-1], "role", "")
    if str(getattr(role, "value", role) or "") != "assistant":
        return ""
    if any(getattr(c, "type", None) == "function_call"
           for c in getattr(messages[-1], "contents", None) or []):
        return ""
    text = str(getattr(messages[-1], "text", "") or "")
    return "" if text.strip() == _TOOL_LIMIT_TEXT else text


def _tool_calls_of(response: Any) -> list[dict[str, Any]]:
    """Each tool call of a batch run, in order: ``{"id", "name", "args",
    "result", "success"}``. The result is whole, never capped here.

    A batch run streams nothing, so a delegated MAF run showed no step and no
    card in the one assistant (§7.1.1). ``_run_sub_agent_streaming`` sends
    these as ``SUB_AGENT_TOOL_CALL_*`` events, and it builds the email
    working set from them. Never raises.
    """
    import json as _json

    calls: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    try:
        from orchestrator.event_translator import tool_result_fields

        for message in list(getattr(response, "messages", None) or []):
            for content in list(getattr(message, "contents", None) or []):
                ctype = getattr(content, "type", None)
                cid = str(getattr(content, "call_id", "") or "")
                if ctype == "function_call" and cid:
                    raw = getattr(content, "arguments", None)
                    if isinstance(raw, str):
                        try:
                            raw = _json.loads(raw) if raw.strip() else {}
                        except ValueError:
                            raw = {}
                    if cid not in calls:
                        order.append(cid)
                    calls[cid] = {"id": cid, "name": str(getattr(content, "name", "") or "tool"),
                                  "args": raw if isinstance(raw, dict) else {},
                                  "result": "", "success": True}
                elif ctype == "function_result" and cid in calls:
                    # The one mapping of the stream (task 3599): MAF's own
                    # "not found" never reaches the member's trail.
                    text, success = tool_result_fields(content)
                    calls[cid]["result"] = text
                    calls[cid]["success"] = success
    except Exception:
        _log.warning("executor.tool_calls_unread")
    return [calls[c] for c in order]


def _step_texts(response: Any) -> list[str]:
    """The text of each assistant message that has any, in order.

    MAF's ``AgentResponse.text`` joins every message's text with no
    separator. One step that writes a line and calls a tool, then a step
    that writes the answer, joins as "…NagarTwo blocks…" (WS-47, 2026-10-15).
    ``bot_run`` builds its one WhatsApp text from these steps. Every other
    caller keeps ``result``, unchanged.
    """
    steps: list[str] = []
    for message in list(getattr(response, "messages", None) or []):
        role = getattr(message, "role", "")
        if str(getattr(role, "value", role) or "") != "assistant":
            continue
        text = str(getattr(message, "text", "") or "").strip()
        if text:
            steps.append(text)
    return steps


def _compose_maf_run_input(
    agent_name: str,
    run_id: str,
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
) -> Any:
    """Build the input of a MAF ``agent.run(...)`` with ``MAF_NATIVE_SESSIONS`` OFF.

    It is the composed prompt string of :func:`_build_event_message`, which
    folds in the integrations, ``memory_context``, ``system_context`` and the
    budgeted history. It is this string on every run, with or without history.

    H-216: this function used to carry a structured branch. It built
    ``Message(role=..., content=...)``, MAF 1.19 refused the keyword, and the
    ``except`` returned this same string. So every native turn ran on the
    string, and the flag-off path keeps exactly that. The repaired structured
    branch lives in :func:`_compose_maf_run`, behind the flag (WS-43t1,
    ``maf_coding_engine.md`` §15.9).

    ⚠️ The assembler still runs when there is history, and its result is
    discarded, as it always was. Two things read what the call leaves behind:
    the Tier 1 "Long conversation" notice reads ``last_fit_stats``, and the
    route's ``_history_loader`` is called. Dropping the call would change a
    flag-off run.
    """
    message = _build_event_message(agent_name, run_id, event_payload, integrations)
    history_msgs = event_payload.get("messages") or []
    _loader = event_payload.get("_history_loader")
    if history_msgs or _loader:
        try:
            from acb_llm import assemble_run_context
            _model = _active_run_model.get() or ""
            assemble_run_context(
                system_context=event_payload.get("system_context") or "",
                history=history_msgs,
                current_message=(
                    event_payload.get("message")
                    or event_payload.get("user_query")
                    or ""
                ),
                model=_model,
                max_output_tokens=_reserved_output_tokens(_model),
                history_loader=_loader if callable(_loader) else None,
                # Task 5883: the result is discarded, and this runs on the
                # event loop. So it keeps the old bound of 50 turns, and not
                # MAX_HISTORY_TURNS, which would count a 300,000-token thread
                # for about half a second on each turn. The string path's own
                # bound is `_render_history_block`.
                max_turns=50,
            )
        except Exception:
            pass
    return message


def _native_sessions_enabled() -> bool:
    """The one reader of ``MAF_NATIVE_SESSIONS`` (``maf_native_sessions``).

    Default OFF, and OFF means no change (``maf_coding_engine.md`` §15.9.8).
    A settings failure reads as OFF.
    """
    try:
        return bool(getattr(get_settings(), "maf_native_sessions", False))
    except Exception:
        return False


def _note_paste_shape(
    run_input: Any,
    session_turn: Any,
    *,
    agent_name: str,
    run_id: str,
    thread_id: str | None,
    solo_room: bool | None,
    delegated: bool | None,
    record: bool = True,
) -> None:
    """Record the shape of a run input, and write ONE log line (HRD-14b).

    Spec: ``chat_failure_modes.md`` §4.7b, "The measure". The shape is
    ``string`` for a string input (each fall back and each failed compose
    too), ``session`` for a list with a usable stored session, and ``list``
    for any other list. *record* puts it in the run binding
    (``paste_frame.record_shape``), which the paste middleware reads for THIS
    run id only. The line writes with ``CHAT_PASTE_FRAME_ORGS`` off too, so
    the owner reads the coverage before the flip: the shape, ``bound`` (False
    is a door that binds nothing), the room, a delegated run and the door. A
    run that composes twice (a Tier 1 fall back) writes one line. Never
    raises.

    The batch door (``record=False``, ``_run_with_maf_agent``) never gets the
    middleware, so its line says ``bound=False`` and ``door="batch"``, also
    when it inherits the raw parts of a parent run. A *delegated* of None
    reads the run binding: a sub-run (``sub_run``) is delegated. So a
    delegated run never counts as covered. A self-anneal retry of a batch run
    writes a second line."""
    try:
        from acb_skills import paste_frame
        from acb_skills.write_artifact import artifact_context

        if isinstance(run_input, str):
            shape = "string"
        elif session_turn is not None and getattr(session_turn, "usable", False):
            shape = "session"
        else:
            shape = "list"
        first = paste_frame.record_shape(run_id, shape) if record else True
        if not first:
            return
        if delegated is None:
            delegated = artifact_context().get("sub_run") is True
        room = "solo" if solo_room is True else "shared" if solo_room is False else "unknown"
        _log.info(
            "paste_frame.shape", agent=agent_name, run_id=run_id,
            thread_id=str(thread_id or "")[:40], shape=shape,
            bound=record and not delegated and paste_frame.raw_parts() is not None,
            room=room, delegated=delegated, door="stream" if record else "batch",
            flag=paste_frame.paste_frame_on(_current_run_org()),
        )
    except Exception as exc:  # a log line never fails a run
        with contextlib.suppress(Exception):
            _log.warning("paste_frame.shape_failed", error=type(exc).__name__)


def _compose_maf_run(
    agent_name: str,
    run_id: str,
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
    *,
    native: bool,
    session_turn: Any = None,
    agent: Any = None,
) -> tuple[Any, Any]:
    """Build the input of a MAF run, and the provider of its context.

    Returns ``(run_input, provider)``. Call ``run`` on
    ``_agent_for_run(agent, provider)``, never on the agent with the input
    alone, or the run loses its memory.

    * ``native`` False (a Copilot SDK agent), or ``MAF_NATIVE_SESSIONS`` OFF
      (the default): ``(_compose_maf_run_input(...), None)``. Today's string,
      byte for byte, and the agent itself.
    * ON, with history (the browser's ``messages`` or the route's loader) and
      a current turn: the earlier turns and the current turn as a
      ``list[Message]``, each built with ``Message(role=..., contents=[...])``
      (H-216). The per-turn context (integrations, ``memory_context``,
      ``system_context`` and so the persona) goes to a per-run
      :class:`RunContextProvider`, NEVER into the message list. WS-43t2 stores
      the input messages, and the member's memory must never be stored
      (§15.9.5).
    * ON, with no history or no current turn: the flag-off string. A payload
      with no current turn is an event, and the string serialises it.
    * ON, on any failure: the composed string and no provider. The string
      already carries the memory.

    The bound (§15.9.6): ``assemble_run_context`` fits the model's window, with
    the context block counted, and :func:`_cap_structured_history` then holds
    the earlier turns to the tier's ceiling (:func:`_history_max_tokens`). So the history is capped at
    the smaller of the two, the same minimum the string path takes.

    The structured branch runs the assembler ONCE. It does not call
    :func:`_compose_maf_run_input` first, because that would run the assembler
    and the route's ``_history_loader`` (a database read) a second time.

    *session_turn* (WS-43t2) is the stored session of this run, from
    :func:`_begin_native_session`. A usable one sends the input through
    :func:`_compose_session_run`, which never returns the string: a stored
    session keeps its input messages, and the string carries the memory.

    *agent* is the agent that runs the input. The fit holds back room for its
    instructions and tool schemas (:func:`_agent_prompt_reserve_tokens`).
    """
    if not native or not _native_sessions_enabled():
        return (
            _compose_maf_run_input(agent_name, run_id, event_payload, integrations),
            None,
        )
    history_msgs = event_payload.get("messages") or []
    _loader = event_payload.get("_history_loader")
    current_msg_text = (
        event_payload.get("message") or event_payload.get("user_query") or ""
    )
    if session_turn is not None and getattr(session_turn, "usable", False):
        return _compose_session_run(
            agent_name, run_id, event_payload, integrations, session_turn,
            agent=agent,
        )
    if not (history_msgs or _loader) or not current_msg_text.strip():
        return (
            _compose_maf_run_input(agent_name, run_id, event_payload, integrations),
            None,
        )
    # The fallback string is built first, so it only peeks at the interview
    # memo. The context below is what the model reads, and it records the
    # due line (PZ-32, P1-4). The context is the FIRST step of the try, before
    # any import, so an import that fails still leaves the memo recorded: the
    # model then reads the string, which holds the line (PZ-32 repair, P2-7).
    # Fence: tests/unit/test_profile_pz32.py.
    with _interview_peek():
        message = _build_event_message(agent_name, run_id, event_payload, integrations)
    try:
        context_text = _run_context_text(event_payload, integrations, agent_name).strip()

        from acb_llm import assemble_run_context
        from acb_llm.prompt_cache import CACHE_BREAK
        from agent_framework import Message as _MAFMsg

        from orchestrator._native_run_context import RunContextProvider

        _model = _active_run_model.get() or ""
        # The context block goes in as the system context so the window fit
        # counts it. It then leaves the list and travels by the provider.
        assembled = assemble_run_context(
            system_context=context_text,
            history=history_msgs,
            current_message=current_msg_text,
            model=_model,
            max_output_tokens=_reserved_output_tokens(_model),
            history_loader=_loader if callable(_loader) else None,
            reserve_tokens=_agent_prompt_reserve_tokens(agent),
        )
        fitted_context = ""
        turns = list(assembled)
        if context_text and turns and turns[0].get("role") == "system":
            fitted_context = str(turns.pop(0).get("content") or "")
        turns = _cap_structured_history(turns, _model, has_current=True)
        if not turns:
            return message, None
        maf_messages = [
            _MAFMsg(role=m["role"], contents=[m["content"]]) for m in turns
        ]
        provider = (
            RunContextProvider(f"{CACHE_BREAK}\n{fitted_context}")
            if fitted_context else None
        )
        return maf_messages, provider
    except Exception as exc:
        _log.warning(
            "executor.native_structured_input_failed",
            agent=agent_name,
            run_id=run_id,
            error=str(exc)[:300],
        )
        return message, None


def _compose_session_run(
    agent_name: str,
    run_id: str,
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
    turn: Any,
    *,
    agent: Any = None,
) -> tuple[Any, Any]:
    """The input of a native run that carries a session (WS-43t2, §15.9.4).

    * The session loaded (``hit``): the input is the current user turn only.
      The session holds the turns before it, with their tool calls (dedup).
      The assembler fits only the context block and the current turn, and
      reads no history, so the route's loader does not run.
    * Any other outcome: the text history as WS-43t1 structures it, and the
      current turn, even with no history at all. The fresh session stores
      them, so the next turn can load.

    The context block always travels by the per-run provider, never as a
    message, so no stored session holds it (§15.9.5). On a failure the run
    goes on with the string and NO session: the turn is abandoned, so it is
    neither attached nor saved.
    """
    current = str(
        event_payload.get("message") or event_payload.get("user_query") or ""
    ).strip()
    try:
        from acb_llm import assemble_run_context
        from acb_llm.prompt_cache import CACHE_BREAK
        from agent_framework import Message as _MAFMsg

        from orchestrator._native_run_context import RunContextProvider

        context_text = _run_context_text(event_payload, integrations, agent_name).strip()
        model = _active_run_model.get() or ""
        loader = event_payload.get("_history_loader")
        assembled = assemble_run_context(
            system_context=context_text,
            # A fresh session keeps only the user and assistant turns of the
            # browser history. A `system` or `tool` turn in a request body
            # never goes into a stored session.
            history=[] if turn.loaded else [
                m for m in (event_payload.get("messages") or [])
                if isinstance(m, dict) and m.get("role") in ("user", "assistant")
            ],
            current_message=current,
            model=model,
            max_output_tokens=_reserved_output_tokens(model),
            history_loader=(
                None if turn.loaded or not callable(loader) else loader
            ),
            reserve_tokens=_agent_prompt_reserve_tokens(agent),
        )
        turns = list(assembled)
        fitted_context = ""
        if context_text and turns and turns[0].get("role") == "system":
            fitted_context = str(turns.pop(0).get("content") or "")
        if not turn.loaded:
            turns = _cap_structured_history(turns, model, has_current=True)
        if not current or not turns or turns[-1].get("role") != "user":
            raise ValueError("no current user turn")
        maf_messages = [
            _MAFMsg(role=m["role"], contents=[m["content"]]) for m in turns
        ]
        provider = (
            RunContextProvider(f"{CACHE_BREAK}\n{fitted_context}")
            if fitted_context else None
        )
        return maf_messages, provider
    except Exception as exc:
        _log.warning(
            "executor.native_session_input_failed",
            agent=agent_name, run_id=run_id, error=str(exc)[:300],
        )
        turn.abandon("compose_failed")
        return _build_event_message(agent_name, run_id, event_payload, integrations), None


def _agent_prompt_reserve_tokens(agent: Any) -> int:
    """Tokens that *agent* sends beside the messages: instructions and tools.

    The history fit must leave room for them, or a long chat plus a large
    tool set goes over the window. The estimate is characters / 4, the same
    rate as the /v1 guard uses for tool schemas. It reads a MAF ``Agent``
    (``default_options`` with ``instructions`` and ``tools``) and a Copilot
    SDK agent (``_default_options`` with ``system_message``). An unknown
    shape, or any error, gives 0, which is the old budget.
    Fence: tests/unit/test_context_assembly.py.
    """
    if agent is None:
        return 0
    try:
        texts: list[str] = []
        tools: list[Any] = []
        for attr in ("default_options", "_default_options"):
            opts = getattr(agent, attr, None)
            if not isinstance(opts, dict):
                continue
            if isinstance(opts.get("instructions"), str):
                texts.append(opts["instructions"])
            msg = opts.get("system_message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                texts.append(msg["content"])
            if isinstance(opts.get("tools"), (list, tuple)):
                tools.extend(opts["tools"])
            break
        direct = getattr(agent, "instructions", None)
        if isinstance(direct, str) and direct not in texts:
            texts.append(direct)
        chars = sum(len(t) for t in texts)
        for item in tools:
            spec: Any = item
            to_spec = getattr(item, "to_json_schema_spec", None)
            if callable(to_spec):
                spec = to_spec()
            elif not isinstance(item, dict):
                spec = {
                    "name": getattr(item, "name", "") or getattr(item, "__name__", ""),
                    "description": getattr(item, "description", "")
                    or getattr(item, "__doc__", "") or "",
                }
            chars += len(json.dumps(spec, default=str))
        return chars // 4
    except Exception:
        return 0


def _native_history_cap(model: str, reserve_tokens: int = 0) -> int:
    """The token cap of a native session's history (§15.9.6).

    The smaller of two numbers: the budget of
    ``acb_llm.context.fit_messages_to_context`` for *model*, and the ceiling
    of its tier (:func:`_history_max_tokens`). The same minimum that the string path takes in
    :func:`_history_char_budget`. *reserve_tokens* is room held back for the
    context block and the current turn, when a loaded session is fitted.
    """
    from acb_llm.context import context_window_for

    window = int(context_window_for(model))
    budget = window - _reserved_output_tokens(model) - 512
    if budget < 1024:
        budget = max(1024, window - 1024 - 512)
    return max(1024, min(budget, _history_max_tokens(model)) - max(0, reserve_tokens))


def _native_session_skip(
    agent: Any,
    agent_name: str,
    event_payload: dict[str, Any],
    *,
    run_id: str,
    caller_thread_id: str | None,
    delegated: bool,
    resumed: bool = False,
) -> str | None:
    """Why this native run neither loads nor saves a session, or ``None``.

    §15.9.5: no thread id (the caller named none, so the id is the
    ``<agent>:<run>`` default), a delegated run, and an event with no current
    turn. An agent that brings its own history provider keeps it, and gets
    no second one.

    RESUME-2a: a continuation run (*resumed*) gives ``resume_note``. Its
    input is the server's note, not a member turn, so the session must
    neither load nor save it. RESUME-4a-1: the prologue marks the stored
    session of the key stale first (:func:`_mark_native_session_stale`), so
    the next turn reads the text history that holds the reply. RESUME-4b
    owns the exact path.

    WS-43h: a provider with the store's own source id
    (``native_session_store.HISTORY_SOURCE_ID``) is the store's provider. A
    harness agent must hold one history provider, so app-builder's factory
    gives it that one. It reads and writes the very session state that the
    store loads and saves, so it is no reason to skip, and
    :func:`_agent_for_run` attaches no second one beside it.
    """
    thread = str(caller_thread_id or "").strip()
    if not thread or thread == f"{agent_name}:{run_id}":
        return "no_thread"
    if delegated:
        return "delegated"
    if resumed:
        return "resume_note"
    current = event_payload.get("message") or event_payload.get("user_query") or ""
    if not str(current).strip():
        return "no_current_turn"
    from agent_framework import HistoryProvider

    from orchestrator.native_session_store import HISTORY_SOURCE_ID

    for provider in getattr(agent, "context_providers", None) or []:
        if (
            isinstance(provider, HistoryProvider) and provider.load_messages
            and getattr(provider, "source_id", None) != HISTORY_SOURCE_ID
        ):
            return "agent_history_provider"
    return None


async def _begin_native_session(
    agent: Any,
    agent_name: str,
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
    *,
    run_id: str,
    caller_thread_id: str | None,
    delegated: bool,
    instance: str,
    resumed: bool = False,
) -> Any:
    """Load the stored session of a native run (WS-43t2), or ``None``.

    ``None`` when ``MAF_NATIVE_SESSIONS`` is off, the run is one that §15.9.5
    keeps out, no organization resolves, or the run has no verified member.
    The organization and the member are the RUN BINDING, read here on the
    event loop (:func:`_current_run_org`, :func:`_verified_run_member`), before
    the store's ``run_in_executor`` hop. Neither comes from the payload (R5).
    The load logs one outcome line and never fails the run.
    """
    if not _native_sessions_enabled():
        return None
    reason = _native_session_skip(
        agent, agent_name, event_payload,
        run_id=run_id, caller_thread_id=caller_thread_id, delegated=delegated,
        resumed=resumed,
    )
    org = _current_run_org() if reason is None else None
    if reason is None and not org:
        reason = "no_org"
    actor = _verified_run_member() if reason is None else ""
    if reason is None and not actor:
        reason = "no_member"
    if reason is not None:
        _log.info(
            "native_session.skip", agent=agent_name,
            thread_id=str(caller_thread_id or "")[:40], reason=reason,
        )
        return None
    try:
        from acb_llm import count_message_tokens

        from orchestrator import native_session_store

        model = _active_run_model.get() or ""
        current = str(
            event_payload.get("message") or event_payload.get("user_query") or ""
        )
        # The count only measures the context, so it peeks at the interview
        # memo. The build that the model reads records the due line (PZ-32).
        with _interview_peek():
            context_text = _run_context_text(event_payload, integrations, agent_name)
        reserve = count_message_tokens([
            {"role": "system", "content": context_text},
            {"role": "user", "content": current},
        ], model) + _agent_prompt_reserve_tokens(agent)
        return await native_session_store.begin_turn(
            organization_id=str(org),
            thread_id=str(caller_thread_id),
            agent_name=agent_name,
            instance=instance or "",
            current_message=current,
            browser_history=(
                event_payload.get("messages") if "messages" in event_payload else None
            ),
            token_budget=_native_history_cap(model, reserve),
            actor=actor,
        )
    except Exception as exc:
        _log.warning(
            "native_session.begin_failed", agent=agent_name, error=str(exc)[:200],
        )
        return None


def _verified_run_member() -> str:
    """The VERIFIED member of the run on this frame, lower case, or ``""``.

    It comes from the run binding (``user`` with ``member_verified``), which
    ``run_agent_stream`` binds from the session's member (H-73), never from
    the payload. The store loads a session only for a thread that is this
    member's alone, so a run with no verified member gets none.

    :func:`_bound_run_member` is the one reader of the binding (MCP-C3).
    """
    member, verified = _bound_run_member()
    return member.lower() if verified else ""


def _close_native_session(turn: Any, line: str) -> None:
    """End the session's last answer with the "Not done" *line* (task 3130).

    Each finished run calls it just before :func:`_finish_native_session`,
    so the saved session holds the line, as the stored message does. No
    line, or no usable session, changes nothing. Never raises."""
    if not line or turn is None or not getattr(turn, "usable", False):
        return
    try:
        from orchestrator import native_session_store

        native_session_store.add_closing_line(turn, line)
    except Exception as exc:
        _log.warning("native_session.closing_line_failed", error=str(exc)[:200])


async def _finish_native_session(turn: Any) -> str:
    """Save the session of a native run that finished. Never raises.

    Returns the outcome of ``native_session_store.finish_turn``, ``saved`` for
    a session that the next turn can load."""
    if turn is None or not getattr(turn, "usable", False):
        return "skipped"
    try:
        from orchestrator import native_session_store

        return await native_session_store.finish_turn(
            turn, token_budget=_native_history_cap(_active_run_model.get() or ""),
        )
    except Exception as exc:
        _log.warning("native_session.finish_failed", error=str(exc)[:200])
        return "failed"


async def _answer_cap_end(
    exc: BaseException, steps: _RunSteps, turn: Any = None, updates: Sequence[Any] = (),
) -> list[dict[str, Any]]:
    """The last text of a run that used the credits of one answer, as events
    (RUN-CEIL-1, task 4718). Empty for every other fault.

    The caller sends them just before the ``RUN_ERROR``. So the saved reply
    is never empty, and it says what the run did (``answer_cap.stop_line``).
    First the session of *turn* keeps the tool results in *updates*, so the
    next turn reads them as it does after a finished run. With no session
    saved, the line says so, because a new try starts again. Never raises.
    """
    if classify_run_error(exc) != _ANSWER_CAP:
        return []
    line = _stop_line(steps, kept=True)
    kept = False
    if turn is not None and getattr(turn, "usable", False):
        try:
            from orchestrator import native_session_store

            kept = (native_session_store.keep_stopped_run(turn, updates, line)
                    and await _finish_native_session(turn) == "saved")
        except Exception as keep_exc:
            _log.warning("native_session.keep_stopped_failed",
                         error=type(keep_exc).__name__)
    from acb_skills.ask_tools import closed_card_text_events

    return closed_card_text_events(line if kept else _stop_line(steps, kept=False))


def _native_session_history(turn: Any) -> Any:
    """The history provider a run attaches for its session, or ``None``."""
    if turn is None or not getattr(turn, "usable", False):
        return None
    return turn.history


def _native_session_run_kwargs(turn: Any) -> dict[str, Any]:
    """``{"session": ...}`` for a run that carries a session, else ``{}``.

    An empty dict leaves the ``run`` call exactly as it was before WS-43t2.
    """
    if turn is None or not getattr(turn, "usable", False):
        return {}
    return {"session": turn.session}


async def _end_sandbox_run() -> None:
    """Delete the run-data dir of the run on this frame (WS-43d, §16.3).

    ``sandbox_broker.end_sandbox_run`` reads the run's own artifact context,
    and it never raises. It touches no file when no sandbox ran in this
    process, so a run of any agent with an empty ``MAF_CODING_SCOPE`` pays
    one dict check. Fence: ``tests/unit/test_run_data_hygiene.py`` (WS43-F22).
    """
    try:
        from orchestrator.sandbox_broker import end_sandbox_run
    except ImportError:
        return
    await end_sandbox_run()


def _agent_for_run(agent: Any, provider: Any, history: Any = None) -> Any:
    """The object a native run calls ``run`` on.

    No provider and no history: *agent* itself, unchanged (and the flag-off
    path never imports the provider module). Otherwise a per-run copy that
    carries them, so the shared agent object never holds one run's context
    or session (``orchestrator._native_run_context.agent_for_run``, WS43-F20).

    ⚠️ A run with a ``session`` MUST carry its *history*. With no history
    provider, MAF 1.19 appends an ``InMemoryHistoryProvider`` to the agent it
    runs on, and that agent would be the shared one.
    """
    if provider is None and history is None:
        return agent
    from orchestrator._native_run_context import agent_for_run

    return agent_for_run(agent, provider, history=history)


# ── WS-45 S2: the tier policy of a run (ai_tier_routing.md §4, §5, D90) ─────
#
# `acb_skills.tier_policy` holds the policy. These helpers only glue it to a
# run. With `AI_TIER_ROUTING` unset, `_tier_policy_for_run` returns None at
# once, and no other line of a run changes.


def _is_copilot_built(agent: Any, runtime: str) -> bool:
    """True when *agent* runs on the Copilot SDK: by capability, or by label.

    An agent built with GitHubCopilotAgent but declared runtime "maf" still
    needs BYOK provider routing. The label "github-copilot" forces the path
    even for a genuine MAF agent, which has no ``_default_options``."""
    return runtime == "github-copilot" or (
        hasattr(agent, "_default_options") and agent._default_options is not None
    )


def _tier_policy_covers(agent_name: str) -> bool:
    """True when `AI_TIER_ROUTING` covers *agent_name*. Fails closed."""
    try:
        from acb_skills.tier_policy import tier_routing_on
    except ImportError:
        return False
    return tier_routing_on(agent_name)


def _sub_agent_tier(
    parent: str | None, agent: Any, config: dict[str, Any], agent_md_model: str,
    *, is_copilot: bool,
) -> str | None:
    """The tier of a delegated run: the higher of the parent's tier and the
    sub-agent's own default (owner, 2026-10-22).

    A tier off the ladder (an admin's ``provider/model``) stays as the parent
    chose it. With no parent tier, the sub-agent's own default resolves as
    before (``None``). So a member who chose a lower tier for the parent
    gets the sub-agent's own default for the delegated run. Fence:
    ``tests/unit/test_adaptive_tier.py``.
    """
    from acb_skills.tier_policy import LADDER

    if not (parent or "").strip():
        return parent
    own = _agent_default_tier(agent, config, agent_md_model, is_copilot=is_copilot)
    p = parent.strip()
    if p not in LADDER or own not in LADDER:
        return parent
    return LADDER[max(LADDER.index(p), LADDER.index(own))]


def _agent_default_tier(
    agent: Any, config: dict[str, Any], agent_md_model: str, *, is_copilot: bool,
) -> str:
    """The agent's own default tier (D-AI-4), the Balanced rung of the policy.

    A native agent's default is its build-time client model, so
    `PROJECTS_AGENT_MODEL` and the other agent env vars keep their meaning
    (§8). `copilot_chat_model` does not count for a covered agent. A model
    that is not a gateway id reads as `tier-balanced`.
    """
    from acb_skills.tier_policy import DEFAULT_TIER

    if is_copilot:
        found = agent_md_model or str(config.get("model_tier") or "")
    else:
        found = (
            str(getattr(getattr(agent, "client", None), "model", "") or "")
            or str(config.get("model_tier") or "")
        )
    found = found.strip()
    return found if _is_gateway_model(found) else DEFAULT_TIER


def _agent_tool_names(agent: Any) -> list[str]:
    """The names of the tools *agent* holds, for the turn-kind question."""
    from acb_skills.tool_guard import tool_name

    opts = getattr(agent, "default_options", None)
    tools = (opts.get("tools") if isinstance(opts, dict) else None) or (
        getattr(agent, "_tools", None) or []
    )
    return [n for n in (tool_name(t) for t in tools) if n]


def _emit_to_run(thread_id: str | None) -> Any:
    """A callback that puts one event on the run's own queue, or nowhere."""
    def _emit(event: dict[str, Any]) -> None:
        queue = resolve_run_queue(thread_id)
        if queue is not None:
            queue.put_nowait(event)
    return _emit


def _emit_to_run_or_relay(thread_id: str | None) -> Any:
    """An async callback that puts one event on the run's own queue, and on
    the run's relay stream when the run has no queue (WS-67 OA-7c condition 5).

    A relay-only run lost the event of :func:`_emit_to_run`. The relay line
    has the shape of ``_run_sub_agent_streaming``'s own relay push. A frame
    with neither a queue nor a relay sends the event nowhere, never to
    another run (H-201)."""
    async def _emit(event: dict[str, Any]) -> None:
        queue = resolve_run_queue(thread_id)
        if queue is not None:
            queue.put_nowait(event)
            return
        relay = resolve_relay_thread_id()
        if relay:
            await _push_sse_to_stream(relay, f"data: {json.dumps(event, default=str)}\n\n")
    return _emit


async def _tier_policy_for_run(
    agent_name: str,
    agent: Any,
    *,
    run_id: str,
    thread_id: str | None,
    model: str | None,
    think_mode: str | None,
    event_payload: dict[str, Any],
    config: dict[str, Any],
    agent_md_model: str,
    is_copilot: bool,
    emit: bool = True,
    effort_from_text: bool = False,
    pack_offer: tuple[str, ...] = (),
    wait: _TierWait | None = None,
    delegated: bool = False,
) -> Any:
    """The run's `RunTierPolicy`, or None when the flag does not cover the agent.

    A covered run ignores the client's *model* and logs
    `ai_route.model_ignored` (§8). It asks the turn kind ONCE, here, before
    the first main request (§4.3), and logs `ai_route.turn_kind` with the
    latency, so Q8's cost can be read on a box. No line holds tenant text.

    *emit* False sends no `ai.route` event. The batch path and a sub-agent
    pass it (S4). `resolve_run_queue` reads the PARENT's queue first, so a
    sub-agent's events would join the parent's answer label.

    *effort_from_text* (owner, 2026-10-07): the member chooses no effort in
    the chat. The stream path passes it for the member's own turn, so the
    turn-kind request also asks whether the member's words explicitly ask for
    deep work. A yes raises an `auto` run to `thinking`, never to `max`, and
    logs `ai_route.effort_from_text`. The batch path and a sub-agent leave it
    off: their message is a model's words, and they inherit the parent's
    effort through `think_mode` in the bound context.

    *pack_offer* (WS-67 OA-7f): the packs that the run can still load. They
    ride as items in the same request (`turn_kind`), and the packs that
    System 1 asks for go in `RunTierPolicy.packs`. Empty: the call is the
    one of before.

    *wait* and *delegated* (task 3592). Production saw `source=timeout` at
    3,000 ms in 20 of 31 turns. A parallel start never waits for it, so the
    line logs `waited_ms`. *wait* is the stream run's own clock (`_TierWait`).
    With no *wait*, the caller awaits this call, so the whole call counts.
    Choice B: a *delegated* run can never start again with a late answer. So
    with `AI_TURN_KIND_NOWAIT_ORGS` on for the run's org, it asks no question
    (`turn_kind(ask=False)`, source `nowait`). The cheap sources stay.
    """
    if not _tier_policy_covers(agent_name):
        return None
    from acb_skills import tier_policy

    called = time.monotonic()
    requested = (model or "").strip()
    if requested:
        _log.info(
            "ai_route.model_ignored", agent=agent_name, run_id=run_id,
            model=requested[:80],
        )
    default = _agent_default_tier(
        agent, config, agent_md_model, is_copilot=is_copilot,
    )
    message, context_tokens = _turn_size(event_payload)
    turn = await tier_policy.turn_kind(
        message, _agent_tool_names(agent), think_mode,
        read_effort=effort_from_text,
        # A default the kind cannot move asks no question (`pinned`).
        default=default,
        **({"packs": pack_offer} if pack_offer else {}),
        # Task 3592: a delegated run of a listed org asks none (`nowait`).
        **({"ask": False} if delegated and _turn_kind_nowait() else {}),
    )
    _log.info(
        "ai_route.turn_kind", agent=agent_name, run_id=run_id, kind=turn.kind,
        source=turn.source, latency_ms=turn.latency_ms,
        waited_ms=(wait.ms() if wait is not None
                   else round((time.monotonic() - called) * 1000)),
    )
    # Task 7226: a question for the books of an accounting connector.
    books = _books_turn(agent, event_payload)
    if books:
        _log.info("ai_route.books_turn", agent=agent_name, run_id=run_id, source=books)
    effort = tier_policy.normalise_effort(think_mode)
    if effort_from_text and turn.effort and effort == "auto":
        effort = tier_policy.normalise_effort(turn.effort)
        _log.info(
            "ai_route.effort_from_text", agent=agent_name, run_id=run_id,
            effort=effort, source=turn.effort_source,
        )
    # The size of the turn (owner, 2026-10-22): a long chat or a lot of
    # context starts the turn on the powerful tier. Known before the first
    # request, so the turn keeps one model (`_turn_size`).
    if context_tokens >= tier_policy.CONTEXT_POWERFUL_TOKENS:
        _log.info("ai_route.long_turn", agent=agent_name, run_id=run_id,
                  tokens=context_tokens)
    return tier_policy.RunTierPolicy(
        agent=agent_name,
        run_id=run_id,
        default=default,
        kind=tier_policy.books_kind(turn.kind, books),
        effort=effort,
        emit=None if (is_copilot or not emit) else _emit_to_run(thread_id),
        context_tokens=context_tokens,
        **({"packs": tuple(turn.packs)} if getattr(turn, "packs", ()) else {}),
    )


def _books_turn(agent: Any, event_payload: Any) -> str:
    """How this turn asks for the books of an accounting connector (task 7226,
    ``ai_tier_routing.md`` §4.3b): ``words``, ``follow_up`` or "".

    "" when `AI_ACCOUNTING_TIER_ORGS` does not name the run's org, or when the
    agent holds no Business Central or Tally tool. The org comes from the run
    boundary (R5). ONE copy, for :func:`_tier_policy_for_run` and
    :func:`_provisional_tier_policy`. Never raises.
    """
    try:
        from acb_skills import tier_policy
        from acb_skills.handoff import task_of
        from acb_skills.server_brief import KIND_GUIDES

        from orchestrator._maf_mcp import server_connector_kind

        if not tier_policy.accounting_tier_on(_current_run_org()):
            return ""
        if not any(server_connector_kind(t) in KIND_GUIDES
                   for t in getattr(agent, "mcp_tools", None) or []):
            return ""
        payload = event_payload if isinstance(event_payload, dict) else {}
        message = task_of(str(payload.get("message") or payload.get("user_query") or ""))
        return tier_policy.asks_for_books(message, payload.get("messages") or [])
    except Exception as exc:  # the rule never breaks a turn
        _log.warning("ai_route.books_check_failed", error_type=type(exc).__name__)
        return ""


def _turn_size(event_payload: Any) -> tuple[str, int]:
    """The task of the turn, and the turn's size in tokens (owner, 2026-10-22).

    WS-67: the turn-kind question reads the task only. The head of a
    delegated task (the member's words and the reply rules) would make every
    task look long. The added context is what the BFF and the gateway send
    with the turn: the persona, open documents and memories (review of
    #1219). ONE copy, for :func:`_tier_policy_for_run` and
    :func:`_provisional_tier_policy`.
    """
    from acb_skills import tier_policy
    from acb_skills.handoff import task_of

    if not isinstance(event_payload, dict):
        return task_of(""), 0
    message = task_of(str(
        event_payload.get("message") or event_payload.get("user_query") or ""
    ))
    return message, tier_policy.turn_tokens(
        message, event_payload.get("messages") or [],
        str(event_payload.get("system_context") or "")
        + str(event_payload.get("memory_context") or ""),
    )


# ── Chat speed: the parallel start of the turn kind (ai_tier_routing.md §4.3) ─
#
# Owner approval 2026-10-29, dark behind AI_TURN_KIND_PARALLEL. Only the
# native Tier 1 stream of `run_agent_stream` uses these. The batch path, a
# sub-agent, a delegated run and a Copilot SDK agent await the answer as
# before. Fence: tests/unit/test_turn_kind_parallel.py.

#: The longest a restart waits for its cancelled pull to end. A cancelled
#: request normally ends at once. A slower teardown is logged, never awaited.
_RESTART_TEARDOWN_S = 5.0


def _drop_pull_result(task: asyncio.Future[Any]) -> None:
    """Read the end of a pull that a restart cancelled, so asyncio logs no
    "exception was never retrieved" for it. Its update never reaches a run."""
    if not task.cancelled():
        task.exception()


def _turn_kind_parallel(agent_name: str) -> bool:
    """True when `AI_TURN_KIND_PARALLEL` names *agent_name*. Fails closed."""
    try:
        from acb_skills.tier_policy import turn_kind_parallel_on
    except ImportError:
        return False
    return turn_kind_parallel_on(agent_name)


def _turn_kind_nowait() -> bool:
    """True when `AI_TURN_KIND_NOWAIT_ORGS` names the org of this run (task
    3592). The org comes from the run boundary, never from the payload (R11).
    Fails closed."""
    try:
        from acb_skills.tier_policy import turn_kind_nowait_on
    except ImportError:
        return False
    return turn_kind_nowait_on(_current_run_org())


class _TierWait:
    """When the stream run began to wait for its turn-kind answer (task 3592).

    `_tier_policy_for_run` runs in its own task on the stream path, so it
    cannot see the wait itself. The tier site calls :meth:`start` right
    before it awaits that task. The `ai_route.turn_kind` line then logs
    `waited_ms`: 0 when the run never waited (the parallel start, or an answer
    that came first), else the ms from the start of the wait to the answer.
    """

    __slots__ = ("since",)

    def __init__(self) -> None:
        self.since: float | None = None

    def start(self) -> None:
        if self.since is None:
            self.since = time.monotonic()

    def ms(self) -> int:
        if self.since is None:
            return 0
        return max(0, round((time.monotonic() - self.since) * 1000))


def _provisional_tier_policy(
    agent_name: str,
    agent: Any,
    *,
    run_id: str,
    thread_id: str | None,
    think_mode: str | None,
    event_payload: dict[str, Any],
    config: dict[str, Any],
    agent_md_model: str,
) -> Any:
    """The policy of a parallel start, or None when the flag does not cover
    the agent.

    It is the policy that a ``chat`` answer would give: the agent's default,
    the run's own effort and the turn's size. No question goes out here.
    The question already runs in its own task. The native agent's middleware
    reads this object at each request, and ``RunTierPolicy.settle`` takes the
    answer when it comes.
    """
    if not _tier_policy_covers(agent_name):
        return None
    from acb_skills import tier_policy

    _message, context_tokens = _turn_size(event_payload)
    policy = tier_policy.RunTierPolicy(
        agent=agent_name,
        run_id=run_id,
        default=_agent_default_tier(agent, config, agent_md_model, is_copilot=False),
        # Task 7226: the words are known now, so this start is on the tier of
        # the answer, and the answer does not start the turn again.
        kind=tier_policy.books_kind("chat", _books_turn(agent, event_payload)),
        effort=tier_policy.normalise_effort(think_mode),
        emit=_emit_to_run(thread_id),
        context_tokens=context_tokens,
    )
    policy.open_start()
    return policy


def _parallel_moved(
    policy: Any, answer: asyncio.Future[Any], *, fresh: bool = False,
) -> bool:
    """Settle *policy* with the done task *answer* of the turn-kind question.

    True when the answer moved the turn (``SETTLE_MOVED``), so the turn must
    start again on the new tier. A task that failed or was cancelled gives
    no answer, so the turn keeps the ``chat`` tier, as a timeout does.
    *fresh*: no request of the turn is running (``RunTierPolicy.settle``).
    Never raises.
    """
    from acb_skills.tier_policy import SETTLE_MOVED

    final: Any = None
    if not answer.cancelled():
        failed = answer.exception()
        if failed is None:
            final = answer.result()
        else:
            _log.warning(
                "ai_route.parallel_answer_failed", agent=policy.agent,
                run_id=policy.run_id, error_type=type(failed).__name__,
            )
    try:
        return policy.settle(final, fresh=fresh) == SETTLE_MOVED
    except Exception as exc:  # the answer never breaks a turn
        _log.warning("ai_route.parallel_settle_failed", error_type=type(exc).__name__)
        policy.seal()
        return False


def _apply_parallel_tier(
    agents: list[Any], policy: Any, think_mode: str | None, settings: Any,
    *, agent_name: str,
) -> tuple[str | None, str]:
    """Apply an answer that moved a parallel start, before the run starts again.

    The same steps as the tier site of `run_agent_stream`, for a native
    agent: the effort goes into `think_mode` and the bound context, the tier
    goes on the agent's options, and Thinking sets its reasoning effort.
    Change both places together. `test_turn_kind_parallel.py` compares the
    requests of the two paths. The caller hands the packs to the loader
    (`_apply_turn_pack_items` keeps ONE caller, the stream run). Returns the
    run's `think_mode` and its model.
    """
    from acb_skills.tier_policy import normalise_effort
    from acb_skills.write_artifact import derive_artifact_context

    if policy.effort != normalise_effort(think_mode):
        think_mode = policy.effort
        derive_artifact_context(think_mode=think_mode)
    model, _ = _byok_default_model(policy.run_tier(), settings)
    with contextlib.suppress(Exception):
        _apply_model_for_maf_agent(agents[0], model, settings)
    if think_mode and think_mode != "auto":
        for _ag in agents:
            with contextlib.suppress(Exception):  # never break a run over a hint
                _apply_thinking_mode_for_agent(_ag, think_mode)
    _log.info("executor.maf_model_override", agent=agent_name, model=model)
    return think_mode, model


def _member_turns_for_run(parent: Any, event_payload: dict[str, Any]) -> list[str]:
    """The member's own messages of the chat, for each task that this run
    delegates (WS-67 OA-1). ``acb_skills.handoff.member_turns`` decides.
    *parent* is the run context read BEFORE this run sets its own. With no
    ``acb_skills``, none."""
    try:
        from acb_skills.handoff import member_turns
    except ImportError:
        return []
    return member_turns(parent or {}, event_payload or {})


def _member_words_for_run(parent: Any, event_payload: dict[str, Any]) -> str:
    """The member's own words of a run, for the CRM number check (CRM-Q29).

    ``acb_skills.answer_check.member_words`` decides. *parent* is the run
    context read BEFORE this run sets its own. With no ``acb_skills``, "".
    """
    try:
        from acb_skills.answer_check import member_words
    except ImportError:
        return ""
    return member_words(parent or {}, event_payload or {})


#: The closed set of hold beats. ``answer_check.held`` is the CRM number
#: check's sign of life (CRM-Q29). ``user_tool.held`` is the sign of life of
#: a long ``build_tool`` or ``run_tool`` call (SBX-20a,
#: ``acb_skills.progress_notice.hold_alive``). Fence:
#: ``tests/unit/test_long_tool_liveness.py``.
_HOLD_BEATS: frozenset[str] = frozenset({"answer_check.held", "user_tool.held"})


def _is_hold_beat(event: Any) -> bool:
    """True for a sign of life on the run queue (:data:`_HOLD_BEATS`).

    The CRM number check sends one while it holds an answer (CRM-Q29). A
    long user-tool call sends one each minute (SBX-20a). A beat resets the
    idle watchdog of the native loop, and it is not output, so the loop
    shows nothing for it.
    """
    return (
        isinstance(event, dict)
        and event.get("type") == "CUSTOM"
        and event.get("name") in _HOLD_BEATS
    )


#: The tools that the Tier 2 shim never cuts at ``_TOOL_EXECUTION_TIMEOUT``.
#: Delegation has its own watchdog. The blocking HITL tools park on a Future
#: while the HUMAN answers (their own budget is HITL_IDLE_TIMEOUT_SECONDS,
#: default 3600s). Bounding them by the 5-min per-tool timeout cancelled the
#: wait mid-question, and the question card vanished before the user
#: replied. ``build_tool`` and ``run_tool`` (SBX-20a) have their own
#: deadlines: 600 s for a build step and 900 s for a run step
#: (``agent_sandbox.md`` §5.6). Fence: ``tests/unit/test_long_tool_liveness.py``.
_SHIM_LONG_TOOLS: frozenset[str] = frozenset({
    "call_agent",
    "ask_questions",
    "ask_user",
    "request_confirmation",
    "emit_generative_ui",  # blocks when hitl:true
    "build_tool",
    "run_tool",
})


async def _shim_call(original_fn: Any, tool_name: str, args: Any, kwargs: Any) -> Any:
    """Run one tool call of the Tier 2 shim, with its time bound.

    A sync tool runs inline, because ``wait_for`` cannot stop it. A tool of
    :data:`_SHIM_LONG_TOOLS` runs with no bound of the shim. Every other
    async tool is bound by ``_TOOL_EXECUTION_TIMEOUT``, so a hung tool
    (infinite loop, stuck await, network partition) surfaces as an error
    instead of blocking the whole stream until the HTTP-level abort.
    """
    import inspect

    if not inspect.iscoroutinefunction(original_fn):
        return original_fn(*args, **kwargs)
    if tool_name in _SHIM_LONG_TOOLS:
        return await original_fn(*args, **kwargs)
    return await asyncio.wait_for(
        original_fn(*args, **kwargs), timeout=_TOOL_EXECUTION_TIMEOUT,
    )


def _relayable(event: Any) -> bool:
    """True for a run queue event that a relay sends to the member.

    The Tier 1.5 and Tier 2 relays copy the run queue to the stream. A
    delegated native run puts its hold beat (CRM-Q29) on its parent's queue,
    so each relay drops it here: the beat is no output and no answer. The
    native loop reads it in its own way (``_is_hold_beat``). Fence:
    ``tests/unit/test_crm_answer_check_executor.py``.
    """
    return bool(event) and not _is_hold_beat(event)


def _is_route_event(event: Any) -> bool:
    """True for the `ai.route` custom event. It is a label, not output."""
    from acb_skills.tier_policy import ROUTE_EVENT

    return (
        isinstance(event, dict)
        and event.get("type") == "CUSTOM"
        and event.get("name") == ROUTE_EVENT
    )


def _is_answer_event(event: Any) -> bool:
    """True for an event that alone makes the fold save an answer row (PZ-20b).

    It follows the keep rule of ``gateway.chat_fold.fold_run_events``: text
    that is not blank, reasoning, a tool result, a todo list that is not
    empty, or a CUSTOM event that the fold keeps. A label (``ai.route``), a
    hold beat, a browser action and the profile mark itself are no output.
    A tool start and a text start are no output either, because a fault
    before their result leaves no row. Fence:
    ``tests/unit/test_profile_used_event.py`` folds each kind it accepts.
    """
    if not isinstance(event, dict):
        return False
    kind = event.get("type")
    if kind in ("TEXT_MESSAGE_CONTENT", "REASONING_MESSAGE_CONTENT",
                "THINKING_TEXT_MESSAGE_CONTENT"):
        return bool(str(event.get("delta") or "").strip())
    if kind in ("TOOL_CALL_END", "TOOL_CALL_RESULT"):
        return True
    if kind == "TODO_LIST":
        todos = event.get("todos")
        return isinstance(todos, list) and bool(todos)
    if kind == "CUSTOM":
        from acb_common.assistant_profile import PROFILE_USED_EVENT
        from acb_skills.progress_notice import EVENT as PROGRESS_EVENT
        from acb_skills.progress_notice import QUIET_EVENT

        # HRD-6: the line of a slow tool is live only, and the fold drops it.
        # CS-3a: the phase of the run is no output, and the fold drops it.
        # SBX-21a: the quiet step of a user-tool call is live only too.
        # Task 5843: the step-line label is a label, as `ai.route` is.
        return not (
            _is_route_event(event) or _is_hold_beat(event)
            or event.get("name") in (
                "frontend_tool", PROFILE_USED_EVENT, PROGRESS_EVENT, _run_phase.EVENT,
                QUIET_EVENT, _step_narration.EVENT,
            )
        )
    return False


def _retry_policy(policy: Any) -> Any:
    """*policy*, counted from its first request again, for a retry. Or None."""
    if policy is not None:
        policy.restart()
    return policy


def _with_tier_policy(view: Any, policy: Any) -> Any:
    """*view*, or a per-run copy that carries the tier policy's provider.

    Task 6391 (review P1): the Gemini adapter of :func:`_gemini_view` moves
    AFTER the tier policy, so its middleware runs inside the policy's. The
    policy then sets its turn-wide ``reasoning_effort`` first (thinking off,
    ``AI_REASONING_OFF_AGENTS``), and the adapter keeps it. A view with no
    adapter gets the policy at the end, as before."""
    if policy is None:
        return view
    from acb_skills.gemini_adapter import GeminiAdapterProvider
    from acb_skills.tier_policy import TierPolicyProvider
    from orchestrator._native_run_context import agent_with_providers

    providers = list(getattr(view, "context_providers", None) or [])
    adapters = [p for p in providers if isinstance(p, GeminiAdapterProvider)]
    if not adapters:
        return agent_with_providers(view, [TierPolicyProvider(policy)])
    moved = copy.copy(view)
    moved.context_providers = [
        *(p for p in providers if not isinstance(p, GeminiAdapterProvider)),
        TierPolicyProvider(policy),
        *adapters,
    ]
    return moved


def _cap_structured_history(
    turns: list[dict[str, Any]], model: str, *, has_current: bool,
) -> list[dict[str, Any]]:
    """Hold the earlier turns of a structured run input to the history ceiling.

    ``maf_coding_engine.md`` §15.9.6: the history is capped at the smaller of
    the window budget and the ceiling of the tier
    (:func:`_history_max_tokens`). ``assemble_run_context`` already fitted
    the window, so this applies the other half, as
    :func:`_history_char_budget` does for the string path. An uncapped history
    on a 1M-token window is a cost bug.

    *turns* ends with the current user turn when *has_current*, and that turn
    is never dropped. The oldest earlier turns drop first. One earlier turn
    that alone passes the cap is trimmed, not dropped, so the turn right
    before the current one survives.

    Task 5883: a binary search finds the first turn to keep, so a long thread
    costs a few counts and not one count for each dropped turn. The count of
    a suffix never grows as the suffix gets shorter, so the search keeps
    exactly the turns that the old one-by-one drop kept.
    """
    from acb_llm import compress_message_content, count_message_tokens

    cap = _history_max_tokens(model)
    if has_current and turns:
        history, tail = list(turns[:-1]), [turns[-1]]
    else:
        history, tail = list(turns), []
    if len(history) > 1 and count_message_tokens(history, model) > cap:
        lo, hi = 0, len(history) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if count_message_tokens(history[mid:], model) <= cap:
                hi = mid
            else:
                lo = mid + 1
        history = history[lo:]
    for _ in range(_HISTORY_MAX_MESSAGES + 8):
        if not history:
            break
        tokens = count_message_tokens(history, model)
        if tokens <= cap:
            break
        if len(history) > 1:
            history.pop(0)
            continue
        only = history[0]
        content = str(only.get("content") or "")
        target = max(200, int(len(content) * cap / tokens * 0.9))
        shrunk = compress_message_content(content, target)
        if len(shrunk) >= len(content):
            break  # no progress left to make
        history = [{**only, "content": shrunk}]
    return history + tail


# ── History budgeting for the string-prompt path ──────────────────────────
# Fraction of the model's real context window this path may spend on prior
# turns. The rest is left for the system prompt, tool schemas, the current turn
# and the model's own output.
_HISTORY_WINDOW_FRACTION: float = float(
    os.environ.get("HISTORY_WINDOW_FRACTION", "0.5")
)
# Floor so a tiny/unknown window still carries usable history, and a hard stop
# so a pathological thread can't walk unbounded.
#
# Task 5883: the hard stop is `acb_llm.context.MAX_HISTORY_TURNS` (1000), the
# one turn bound of the chat path. It was 400 here and 50 in the assembler.
# The token budget binds first in any real chat, so a long thread is cut by
# tokens and not by a count.
_HISTORY_MIN_CHARS: int = 8_000
_HISTORY_MAX_MESSAGES: int = _MAX_HISTORY_TURNS

# Absolute ceiling on history, independent of how big the model is.
#
# A pure fraction-of-window budget scales with the MODEL, and the fleet now has
# million-token models — 50% of deepseek-v4-pro's 1M window is 500K tokens of
# prior conversation resent on EVERY turn, billed every time. That is a cost
# bug, not a context win: past ~100K tokens the extra history is nearly all
# stale turns the model doesn't need, and on a frontier-priced model it is the
# difference between cents and dollars per message.
#
# 96K tokens is far more history than any real conversation uses (and still an
# order of magnitude above the flat caps this budgeting replaced), so it binds
# only on the huge-window models where the fraction turns absurd. It does not
# reduce what any current tier gets.
#
# Task 5883 (owner, 2026-12-10: "ensure that we have the full token
# context"): this is now the ceiling of a tier with no ceiling of its own.
# The Claude chains of `tier-balanced`, `tier-powerful` and `tier-code` hold
# a 1,000,000-token window, and each takes 500,000 tokens of history
# (`_HISTORY_MAX_TOKENS_BY_TIER`). `tier-fast` keeps this value on purpose:
# Haiku 5.5 bills each input token at 5x above 100K tokens.
#
# An explicit `HISTORY_MAX_TOKENS` is the one brake of every tier: no tier
# takes more than it (`_history_max_tokens`). Unset, each tier takes its own
# ceiling, and the default here is for a tier with none.
_HISTORY_MAX_TOKENS: int = int(os.environ.get("HISTORY_MAX_TOKENS", "").strip() or "96000")
#: True when the environment sets ``HISTORY_MAX_TOKENS``, so it is the brake.
_HISTORY_MAX_TOKENS_IS_SET: bool = bool(os.environ.get("HISTORY_MAX_TOKENS", "").strip())

#: The history ceiling of each tier, in tokens, when the default must not
#: apply. ``HISTORY_MAX_TOKENS_BY_TIER`` replaces the whole map, as a comma
#: list of ``tier:tokens`` pairs (``tier-balanced:500000,tier-code:400000``).
#: An entry that does not parse is skipped. Unset or empty: the map below.
#: Each other tier, and a concrete model id, keeps ``_HISTORY_MAX_TOKENS``.
_HISTORY_MAX_TOKENS_BY_TIER_DEFAULT: dict[str, int] = {
    "tier-balanced": 500_000,
    "tier-powerful": 500_000,
    "tier-code": 500_000,
}


def _parse_tier_ceilings(raw: str | None) -> dict[str, int]:
    """The ``HISTORY_MAX_TOKENS_BY_TIER`` map, or the default for an empty value."""
    text = (raw or "").strip()
    if not text:
        return dict(_HISTORY_MAX_TOKENS_BY_TIER_DEFAULT)
    out: dict[str, int] = {}
    for part in text.split(","):
        tier, sep, value = part.partition(":")
        tier = tier.strip()
        try:
            tokens = int(value.strip())
        except ValueError:
            tokens = 0
        if not sep or not tier or tokens <= 0:
            _log.warning("executor.history_tier_ceiling_skipped", entry=part.strip()[:60])
            continue
        out[tier] = tokens
    return out


_HISTORY_MAX_TOKENS_BY_TIER: dict[str, int] = _parse_tier_ceilings(
    os.environ.get("HISTORY_MAX_TOKENS_BY_TIER")
)


def _history_max_tokens(model: str) -> int:
    """The history ceiling of *model*, in tokens (task 5883).

    A tier with an entry in ``_HISTORY_MAX_TOKENS_BY_TIER`` takes it. The
    model is mapped by ``acb_llm.routed.router_tier`` first, so ``tier2`` and
    ``tier2-sonnet`` read the ``tier-balanced`` entry. Each other model takes
    ``_HISTORY_MAX_TOKENS``.

    **The brake.** When the environment sets ``HISTORY_MAX_TOKENS``, no tier
    takes more than it: the ceiling is the smaller of the two. Unset, the
    entry of the tier stands. The globals are read at call time. Never raises.
    """
    ceilings = _HISTORY_MAX_TOKENS_BY_TIER
    name = (model or "").strip()
    if ceilings and name:
        try:
            from acb_llm.routed import router_tier

            slug = router_tier(name)
        except Exception:
            slug = name
        tokens = ceilings.get(slug) or ceilings.get(name)
        if tokens:
            return min(int(tokens), _HISTORY_MAX_TOKENS) if _HISTORY_MAX_TOKENS_IS_SET else int(tokens)
    return _HISTORY_MAX_TOKENS


def ring_window(model: str, window: int) -> int:
    """The window that the browser's context ring shows for *model*.

    Task 5883. The browser compacts a chat at 80 percent of the ring, and it
    tells the member. The server drops the oldest history at the history
    ceiling, and it tells nobody. So the ring is never larger than the window
    whose 80 percent is that ceiling: ``min(window, ceil(ceiling / 0.8))``.
    The browser then compacts at or before the point where the server drops.

    *window* is the Router's window. The gateway stamps the answer
    (``routes/settings.py`` and ``routes/agent.py``). The division is integer
    math, so no float rounds it down.
    """
    ceiling = _history_max_tokens(model)
    return min(int(window), -(-ceiling * 5 // 4))


def auto_ring_window() -> int | None:
    """The ring window of a chat that names no tier, or ``None`` (task 5883).

    The picker's "auto" and an agent that the tier policy covers. The window
    is the least one over every tier that the Router reported, because the
    platform picks the tier of the turn. The ceiling is the ceiling of
    ``tier-balanced``, because the server keys the history of such a run on
    the agent's DEFAULT tier (``_active_run_model``), not on the tier of the
    turn. It is never the ceiling of ``tier-fast``: that would put each such
    chat back on a ring of 120,000 tokens. ``None`` with routing off or
    before the Router's first answer.
    """
    from acb_llm.model_limits import router_chat_floor
    from acb_skills.tier_policy import DEFAULT_TIER

    floor = router_chat_floor()
    return ring_window(DEFAULT_TIER, floor) if floor else None

# Room to hold back for the model's own reply when budgeting a prompt.
#
# Tracks v1_compat's _DEFAULT_MAX_OUTPUT_TOKENS deliberately — that route is
# what actually puts max_tokens on the wire, and providers reject a request when
# prompt + max_tokens exceeds the window. The two must agree or we budget a
# prompt the completion can't fit behind, so they read the same env var.
_RESERVED_OUTPUT_TOKENS: int = int(
    os.environ.get("GATEWAY_DEFAULT_MAX_OUTPUT_TOKENS", "32000")
)


def _reserved_output_tokens(model: str) -> int:
    """Tokens to reserve for the completion when fitting a prompt to *model*.

    ``assemble_run_context`` defaulted this to 1024 while the gateway now lets a
    model emit up to 32000 — so a prompt was budgeted to fill the window minus
    1K, the model tried to write 32K into what was left, and the provider
    rejected the request outright. Reserve what the gateway will really send.
    """
    try:
        from acb_llm.model_limits import get_limits
        limits = get_limits(model)
    except Exception:
        return _RESERVED_OUTPUT_TOKENS
    # Only a limit we vouch for may shrink the reservation (same rule as the
    # gateway's clamp): litellm's stale caps would under-reserve.
    if limits.max_output_source in ("curated", "env") and limits.max_output > 0:
        return min(_RESERVED_OUTPUT_TOKENS, limits.max_output)
    return _RESERVED_OUTPUT_TOKENS


def _history_char_budget(model: str) -> int:
    """Chars of prior conversation the string-prompt path may spend, from the
    model's REAL window (tokens → chars at the repo's 4-chars/token heuristic).

    Bounded below by a floor (a tiny window still gets usable history) and above
    by the ceiling of the tier (:func:`_history_max_tokens`). A tier with no
    ceiling of its own takes ``_HISTORY_MAX_TOKENS``, so a 1M-token window on
    a cheap tier does not bill 500K tokens of history per turn just because it
    can.

    Fails open to the floor if the window can't be resolved — never raises.
    """
    try:
        from acb_llm.model_limits import get_limits
        win = int(get_limits(model).context_window)
    except Exception:
        win = 0
    if win <= 0:
        return _HISTORY_MIN_CHARS
    tokens = min(int(win * _HISTORY_WINDOW_FRACTION), _history_max_tokens(model))
    return max(_HISTORY_MIN_CHARS, tokens * 4)


def _render_history_block(
    history: list[dict[str, Any]], current_msg: str, model: str,
) -> str:
    """Render prior turns as text, budgeted to the model's real context window.

    Replaces the old model-BLIND caps (last 16 messages, each clipped to 600
    chars). Those threw away almost everything: ~16x600 chars ~= 2,400 tokens is
    under 2% of a 128k window, and the 600-char slice shredded even the
    immediately-preceding turn — so a user who pasted a document, diff, or error
    log had it cut to 600 chars on the very next message.

    Budget scales with the resolved model's window, so a large-context model
    keeps the whole thread while a small one still degrades safely. Oldest turns
    drop first (mirroring assemble_run_context's whole-turn eviction); a single
    oversized message is trimmed rather than allowed to eat the whole budget.
    """
    from acb_llm.message_hygiene import strip_placeholder_lines

    budget = _history_char_budget(model)
    # Cap any ONE message so a single giant turn can't crowd out all the others.
    per_msg_cap = max(_HISTORY_MIN_CHARS // 2, budget // 4)
    total = len(history)
    picked: list[str] = []
    used = 0

    # Walk newest → oldest so the most relevant turns win the budget; the
    # surviving set is rendered back in chronological order below.
    for idx in range(total - 1, max(-1, total - _HISTORY_MAX_MESSAGES - 1), -1):
        m = history[idx]
        role = m.get("role", "user")
        content = (m.get("content") or "")
        if role == "assistant":
            # A stored turn may hold litellm's placeholder line (task 1787).
            content = strip_placeholder_lines(content)
        content = content.strip()
        if not content:
            continue
        # Skip the current turn if the caller also included it in history.
        if role == "user" and content == current_msg.strip():
            continue
        # Technique #1 (tool-result clearing): older assistant turns don't need
        # their raw tool-call JSON re-read — only their prose conclusions.
        if idx < total - 3 and role == "assistant":
            content = _TOOL_RESULT_RE.sub("", content).strip()
            if not content:
                continue
        if len(content) > per_msg_cap:
            content = content[:per_msg_cap] + "…"
        if used + len(content) > budget:
            break  # budget exhausted — everything older is dropped
        used += len(content)
        picked.append(f"{'User' if role == 'user' else 'Assistant'}: {content}")

    picked.reverse()  # back to chronological order
    return "\n".join(picked)


def _context_preamble_parts(
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
    agent_name: str = "",
) -> list[str]:
    """The per-turn context blocks, in the order the string prompt carries them.

    The run's organisation by name (:func:`_run_org_display_name`), the
    connected and missing integrations, the Knowledge index block of the
    orchestrator (:func:`_knowledge_index_block`, WS-61 KB-4a), then
    ``memory_context``, then ``system_context`` (which carries the persona),
    then the member's name line (:func:`_member_name_line`), the member's
    profile block (:func:`_member_profile_block`, WS-63 PZ-2), the briefing
    of the member's other chats (:func:`_member_briefing_block`, WS-63
    PZ-34), the member's
    number-system line (:func:`run_number_system`), today's date
    (``acb_common.today.today_line``), and last the member's part of the day
    beside a profile block that greets (``part_of_day_line``, PZ-4), then the
    line of the tool packs that left at the start of the turn
    (:func:`_pack_left_block`, task 1747), and last the sent acts of this
    chat (:func:`_sent_acts_block`, task 3594). :func:`_build_event_message`
    puts the history and the current turn after them. The structured path of
    WS-43t1 sends the same blocks through its per-run context provider
    (:func:`_run_context_text`). One builder, so the two paths cannot drift.
    """
    integration_warnings: dict[str, str] = event_payload.get("integration_warnings", {})
    parts: list[str] = []

    # The run's organisation, by name. From the run boundary, never from the
    # payload (R5). The static prompts name no tenant, so this line is where
    # an agent learns whose company it works for.
    org_name = _run_org_display_name()
    if org_name:
        parts.append(f"Organisation: {org_name}.")

    # Integration availability context (mirrors old _build_initial_state system message)
    if integrations:
        parts.append("Connected integrations: " + ", ".join(sorted(integrations.keys())) + ".")
    if integration_warnings:
        missing = ", ".join(sorted(integration_warnings.keys()))
        parts.append(
            f"Missing integrations (not yet configured): {missing}. "
            "If the user task requires one of these, ask them to provide the credential. "
            "When they do, output: <<<SETUP:service_name:ENV_VAR_NAME=value>>>"
        )

    # WS-61 KB-4a (knowledge_base.md §6.5): what the company has written
    # down, for the orchestrator only. Spaces and counts, never page text.
    knowledge_index = _knowledge_index_block(agent_name)
    if knowledge_index:
        parts.append(knowledge_index)

    # §7.1.1 (D99): the member's mailboxes and this chat's email working set,
    # for the orchestrator only, so it names them on every surface. Ids and
    # labels, never mail text. From the caches `_prime_email_context` filled.
    email_ctx = _email_context_block(agent_name)
    if email_ctx:
        parts.append(email_ctx)

    # WS-67 OA-4 (one_assistant_context.md §4): the member's corrections and
    # limits in this chat, for the orchestrator only, beside the working set.
    # From the run binding that `_prime_chat_constraints` set, never from the
    # payload (R5).
    constraints_ctx = _chat_constraints_block(agent_name)
    if constraints_ctx:
        parts.append(constraints_ctx)

    # HRD-11a (chat_failure_modes.md §4.5 E1): the email or the task that this
    # chat read or acted on last, with the rule for "it" and "this", right
    # after the OA-4 block. From the run binding that `_prime_chat_focus` set,
    # never from the payload (R5). Off (CHAT_FOCUS_ORGS), nothing is added.
    focus_ctx = _chat_focus_block(agent_name)
    if focus_ctx:
        parts.append(focus_ctx)

    # MEM-11 (memory_architecture.md §11.2): the guidance blocks of the task
    # in focus, nearest first, as data, right after the focus block. From the
    # run binding that `_prime_chat_guidance` set, never from the payload
    # (R5). Off (CHAT_GUIDANCE_ORGS), nothing is added.
    parts.extend(filter(None, [_chat_guidance_block(agent_name)]))

    # MEM-10 (memory_architecture.md §11.2): the member's own glossary terms
    # of the run's org, as data, right after the guidance block. From the run
    # binding that `_prime_chat_glossary` set, never from the payload (R5).
    # Off (CHAT_GLOSSARY_ORGS), nothing is added.
    parts.extend(filter(None, [_chat_glossary_block(agent_name)]))

    # PZ-57b (personalization.md §20.1 item 3): the topics that the member
    # watches, as data, right after the glossary block. Only the member's own
    # chat, from the run binding that `_prime_chat_concerns` set, never from
    # the payload (R5). Off (ASSISTANT_PROFILE_CONCERNS_ORGS), nothing is added.
    parts.extend(filter(None, [_chat_concern_block(agent_name)]))

    # Memory context (pre-enriched by the route handler from Mem0) —
    # inject as a system-level preamble so Tier 2 agents also benefit.
    memory_ctx = event_payload.get("memory_context") or ""
    if memory_ctx:
        parts.append("## Memory from past conversations\n" + memory_ctx)

    # Caller-supplied system context (persona / app context — e.g. the email
    # app's currently-selected account + open email).  Injected as a preamble so
    # the agent operates with that context without the user having to repeat it.
    system_ctx = event_payload.get("system_context") or ""
    if system_ctx:
        parts.append("## Current context\n" + system_ctx)

    # The member's own name, for an agent that writes mail the member signs
    # (owner report of 2026-10-19). From the run boundary, never the payload.
    # After the current context and before the number-system line, so every
    # block above keeps its place.
    member_line = _member_name_line(agent_name)
    if member_line:
        parts.append(member_line)

    # WS-63 PZ-2 (personalization.md §5.1): the member's own profile, for
    # the orchestrator in a solo run with a verified member, behind
    # ASSISTANT_PROFILE_ENABLED. From the run boundary, never the payload
    # (R5). After the name line, so every block above keeps its place.
    profile_block, profile_zone, profile_greeting = _member_profile_entry(agent_name)
    if profile_block:
        parts.append(profile_block)

    # WS-63 PZ-34 (personalization.md §15.4): the briefing, the newest
    # summaries of the member's other private chats and their due tasks. For
    # the orchestrator in the member's own web chat, behind
    # ASSISTANT_BRIEFING_ORGS. From the run binding that
    # `_prime_member_briefing` set, never the payload (R5). Right after the
    # profile block, so every block above keeps its place and its bytes.
    briefing = _member_briefing_block(agent_name)
    if briefing:
        parts.append(briefing)

    # The member's number system, one line (owner, 2026-10-19): lakh and
    # crore by default. From the run boundary, never from the payload (R5).
    # Last, so the blocks above keep their places. A run with no org (a
    # webhook with no tenant) has no member preference, and gets no line.
    # `whatsapp_assistant_channel.md` §13.10.
    if _current_run_org():
        from acb_common.number_system import prompt_line

        parts.append(prompt_line(run_number_system()))
    # WS-63 PZ-51 (personalization.md §5.3): the one language rule, on every
    # turn of every agent and both channels, beside or without a profile
    # block. Answer in the member's language, save every record in English.
    from acb_common.assistant_profile import LANGUAGE_RULE_LINE

    parts.append(LANGUAGE_RULE_LINE)
    # Task 5843 (projects_ai_chat.md §24.13): the rule of the step lines,
    # right after the language rule. A static line, so the turns of one org
    # keep the same bytes. Only a web chat run of the orchestrator with
    # CHAT_STEP_NARRATION_ORGS on reads it (the run binding, never the
    # payload, R5). Off: nothing is added, so each block keeps its bytes.
    parts.extend(filter(None, [_step_narration_block(agent_name)]))
    # WS-53 §18.16 part 1: today's date, weekday and zone, on both channels.
    # Two runs of 2026-10-19 read a month with no year as two different years
    # because no run knew the date. Last, so each block above keeps its place.
    from acb_common.today import resolve_zone, today_line

    # Task 1649: the line carries the time too, in the member's own zone.
    settings_zone, people_zone = _member_zones()
    member_zone = resolve_zone(settings_zone, people_zone, profile_zone)
    line = today_line(zone=member_zone, with_time=True)
    if line:
        parts.append(line)
    # WS-63 PZ-4 (personalization.md §5.2): the member's part of the day, at
    # the same resolved zone as the "now" line (PZ-39), so a greeting fits the hour. Only beside
    # a profile block whose greeting is not "none". Last, so each block above
    # keeps its place.
    if profile_block and profile_greeting != "none":
        from acb_common.assistant_profile import block_language
        from acb_common.today import part_of_day_line

        parts.append(part_of_day_line(
            member_zone, greet=_greet_due_now(), language=block_language(profile_block)))
        # WS-63 PZ-43 (§16.6): one wish on the member's birthday, festival or
        # work anniversary, in the first reply of that local day.
        celebration = _celebration_line(agent_name, member_zone)
        if celebration:
            parts.append(celebration)
    # Task 1747: the tool packs that left this chat at the start of the turn.
    # The model's history still shows their tools, so the line says that they
    # left, and how to load them again. From the run binding, never from the
    # payload (R5). Last, so each block above keeps its place. An empty line
    # adds nothing.
    parts.extend(filter(None, [_pack_left_block(agent_name)]))
    # WS-STU I10c-1: the skills that a broken connection of the member kept
    # out of this turn. From the run binding, never the payload (R5).
    parts.extend(filter(None, [_skill_reconnect_block(agent_name)]))
    # WS-STU BRAIN-1: the Studio apps that the member can open. From the run
    # binding, never the payload (R5).
    parts.extend(filter(None, [_app_index_block(agent_name)]))
    # Task 3594 (chat_organization.md §16.3): the mails that the member
    # approved and the system sent in this chat, then one rule line. From the
    # run binding that `_prime_sent_acts` set, never the payload (R5). Last,
    # so each block above keeps its place and its bytes.
    parts.extend(filter(None, [_sent_acts_block(agent_name)]))
    # CSY-1: the connected systems of this run, LAST (after the sent-acts block of task 3594): after every stable part,
    # so the cache keeps its prefix. The same attached set gives the same bytes.
    parts.extend(filter(None, [_connected_systems_block()]))
    return parts


_ZONE_CACHE: dict[tuple[str, str], tuple[float, str, str]] = {}


def _member_zones() -> tuple[str, str]:
    """``(user_settings.timezone, people.timezone)`` of the run's verified
    member, or ``("", "")``. Task 1649: the zone of the "now" line.

    From the run boundary, never the payload (R5). One short read, cached for
    a minute per ``(org, member)``. It never raises. The browser stores its own
    zone in ``user_settings.timezone`` (``saveZone.ts``), so that column is
    the browser's zone too."""
    import time

    org, member = _current_run_org(), _verified_run_member()
    if not org or not member:
        return ("", "")
    key = (str(org), member)
    hit = _ZONE_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < 60.0:
        return (hit[1], hit[2])
    settings_zone = people_zone = ""
    try:
        opener = _opener_for_org(str(org))
        if opener is not None:
            from acb_common.assistant_profile import ADDRESS_SQL
            from sqlalchemy import text

            with opener() as session:
                row = session.execute(
                    text("SELECT timezone FROM user_settings "
                         "WHERE organization_id = CAST(:org AS uuid) "
                         "AND lower(user_id) = lower(:m) "
                         "ORDER BY updated_at DESC LIMIT 1"),
                    {"org": str(org), "m": member}).first()
                names = session.execute(
                    text(ADDRESS_SQL), {"org": str(org), "m": member}).first()
            settings_zone = str(row[0] or "") if row else ""
            people_zone = str(names[1] or "") if names else ""
    except Exception:
        return ("", "")
    _ZONE_CACHE[key] = (time.monotonic(), settings_zone, people_zone)
    while len(_ZONE_CACHE) > 4096:
        _ZONE_CACHE.pop(next(iter(_ZONE_CACHE)))
    return (settings_zone, people_zone)


def member_zone() -> str:
    """The zone of the member of this run, for a tool that shows a time
    (TC-3b, ``acb_skills.team_chat_tools``). It is the zone of the "now" line,
    so a day in an answer is the day that the member means. From the run
    boundary (:func:`_member_zones`), never from the payload (R5)."""
    from acb_common.today import resolve_zone

    return resolve_zone(*_member_zones())


def _run_context_text(
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
    agent_name: str = "",
) -> str:
    """The context block of a structured native run (WS-43t1, §15.9.5).

    The same blocks the string prompt leads with, joined the same way. It
    reaches the model through the per-run context provider, never as a
    message, so it never enters a stored session.
    """
    return "\n".join(_context_preamble_parts(event_payload, integrations, agent_name))


def _build_event_message(
    agent_name: str,
    run_id: str,
    event_payload: dict[str, Any],
    integrations: dict[str, Any],
) -> str:
    """Compose a prompt string from an event payload dict.

    Handles both interactive chat events (payload has ``message`` key) and
    webhook events (arbitrary payload keys).

    When ``messages`` is present in the payload (chat history from the frontend),
    it is prepended as conversation context so the agent has full continuity
    regardless of which model/runtime processed previous turns.
    """
    parts: list[str] = _context_preamble_parts(event_payload, integrations, agent_name)

    # Conversation history — prepend prior turns so model switching mid-chat
    # preserves full context even when switching between CLI / BYOK / MAF paths.
    history: list[dict[str, str]] = event_payload.get("messages") or []
    current_msg = event_payload.get("message") or event_payload.get("user_query") or ""
    if history:
        _rendered = _render_history_block(
            history, current_msg, _active_run_model.get() or "",
        )
        if _rendered:
            parts.append("Conversation history:\n" + _rendered)

    # Main user message — prefer explicit "message" or "user_query" keys
    if current_msg:
        parts.append(current_msg)
    else:
        # Webhook / event-driven path: serialise key payload fields as context
        import json
        skip = {"integration_warnings", "messages"}
        keys = [k for k in event_payload if k not in skip]
        if keys:
            parts.append(
                f"Event payload: {json.dumps({k: event_payload[k] for k in keys[:10]}, default=str)}"
            )

    return "\n".join(parts) if parts else f"[Agent run: {agent_name} / {run_id}]"


# ---------------------------------------------------------------------------
# No-text stream-end handling (Copilot Tier 1.5)
# ---------------------------------------------------------------------------

# The fallback message shown when a tool-using run ends without a final
# written answer.
#
# It deliberately does NOT name a cause. The first version asserted "the
# response hit its output length limit", which was a guess dressed as a
# diagnosis: all this code actually knows is that no text arrived. The very
# first time it fired in production the real reason was something else
# entirely (the agent had asked a question and was waiting) — so it told the
# user their answer had been truncated, and to say "continue", when the right
# move was to answer the question. Describe the observation, not a theory.
_NO_TEXT_TRUNCATED_MSG = (
    "I finished the steps above, but didn't get my closing summary written. "
    "The work itself is captured in the steps above. Say “continue” and I'll "
    "pick up where I left off and write the summary."
)


def _copilot_no_text_end(
    *, run_id: str, tool_activity: bool, last_tool: str = "",
) -> tuple[list[dict[str, Any]], bool]:
    """Decide how a Copilot run that produced no assistant text should end.

    A run can finish the stream with ``text_started == False`` for three very
    different reasons, and they must not be conflated:

    * The last tool PARKED the turn awaiting a human (``ask_questions`` /
      ``ask_user`` / ``request_confirmation``).  There is no closing text
      because none is due: the question or confirmation card IS the output,
      and those tools explicitly require the agent to stop and wait.  Finish
      silently — emitting anything here talks over the card and, worse, tells
      the user their answer was cut off when the agent is simply waiting for
      them.  This is the common case in an interactive chat, so it is checked
      FIRST.

    * ``tool_activity`` with a normal last tool — the agent did real work but
      never wrote its closing answer (an output-token truncation mid-turn is
      one cause, not the only one).  The tool cards are already folded and
      persisted, so dead-ending on a hard error would wipe real work from the
      UI.  Return a synthesised closing message and ``finish=True`` so the
      caller falls through to ``RUN_FINISHED`` — the run records as
      ``completed`` and the user can say "continue" to resume.

    * not ``tool_activity`` — the model genuinely returned nothing (content
      filter / provider error).  Return a ``RUN_ERROR`` and ``finish=False``
      so the caller stops.

    Returns ``(events, finish)`` where ``events`` are the pre-terminal AG-UI
    payloads to emit and ``finish`` indicates whether the caller should
    continue to its shared ``RUN_FINISHED`` (True) or hard-stop now (False).
    """
    if tool_activity and _is_hitl_blocking_tool(last_tool):
        # Waiting on the user — nothing to say, and nothing wrong.
        return ([], True)
    if tool_activity:
        fb_id = uuid.uuid4().hex
        return (
            [
                {
                    "type": "TEXT_MESSAGE_START",
                    "messageId": fb_id,
                    "role": "assistant",
                },
                {
                    "type": "TEXT_MESSAGE_CONTENT",
                    "messageId": fb_id,
                    "delta": _NO_TEXT_TRUNCATED_MSG,
                },
                {"type": "TEXT_MESSAGE_END", "messageId": fb_id},
            ],
            True,
        )
    return (
        [
            # `model_refused`: the model answered with nothing, which is a
            # content filter or a provider refusal (owner report 2026-10-08:
            # the code is a word the chat maps to member-facing text).
            run_error_event(
                run_id=run_id, code="model_refused", where="no_output",
                message=(
                    "The agent produced no output.  The underlying model may "
                    "have hit a content filter or a provider error."
                ),
            ),
        ],
        False,
    )


#: How many update shapes the native stream keeps for ``executor.native_no_text``.
_NATIVE_SHAPES_KEPT = 8


def _update_shape(update: Any) -> str:
    """The shape of one native stream update, for a log line (task 5808).

    It names the content types of the update and its finish reason, such as
    ``function_call`` or ``text|stop``. It never holds text, arguments or a
    result. It never raises.
    """
    try:
        kinds = [
            str(getattr(c, "type", None) or type(c).__name__)
            for c in (getattr(update, "contents", None) or [])
        ]
        fin = getattr(update, "finish_reason", None)
        if fin is None:
            fin = getattr(getattr(update, "raw_representation", None), "finish_reason", None)
        shape = ",".join(kinds[:6]) or "none"
        return f"{shape}|{fin}" if fin else shape
    except Exception:  # a log line never costs the turn
        return "?"


def _keep_shape(shapes: list[list[Any]], shape: str) -> None:
    """Add *shape* to *shapes*, the last few shapes of a native stream.

    A run of the same shape counts as one entry, so a long text stream or a
    long argument stream takes one place. The list keeps the newest
    :data:`_NATIVE_SHAPES_KEPT`. It never raises.
    """
    try:
        if shapes and shapes[-1][0] == shape:
            shapes[-1][1] += 1
            return
        shapes.append([shape, 1])
        del shapes[:-_NATIVE_SHAPES_KEPT]
    except Exception:  # a log line never costs the turn
        pass


def _native_no_text_end(
    *, run_id: str, ended_on_text: bool, any_text: bool, tool_calls: int,
    last_tool: str, hitl_pending: bool,
) -> tuple[list[dict[str, Any]], bool]:
    """Decide what a native run that ends with no closing text shows (task 5808).

    Production, 2026-12-09: two native runs of a member did their tool work,
    and the model billed a final answer, but the run held no text. The chat
    saved an empty reply, and the member saw nothing. The Copilot path has a
    closing line for this case (:func:`_copilot_no_text_end`). The native path
    had none.

    Returns ``(events, log)``. *log* is True when the run ended on a tool
    step with no closing text, so the caller logs ``executor.native_no_text``.
    *events* holds the closing line of :func:`_copilot_no_text_end` only when
    the run streamed no text at all. A run that already answered and then
    called a tool keeps its answer, with no second line. A run parked on a
    question card shows nothing more. A run with no tool call is left as it
    is. Never raises.
    """
    try:
        if ended_on_text or tool_calls <= 0:
            return [], False
        if hitl_pending or _is_hitl_blocking_tool(last_tool):
            return [], False
        if any_text:
            return [], True
        events, _finish = _copilot_no_text_end(
            run_id=run_id, tool_activity=True, last_tool=last_tool,
        )
        return events, True
    except Exception:  # a closing line never costs the turn
        return [], False


def _chat_empty_close_on() -> bool:
    """True when the run's bound org takes the closing call (task 6369).

    It asks ``chat_empty_close.chat_empty_close_on``, the one reader of
    ``CHAT_EMPTY_CLOSE_ORGS``. A fault reads as off.
    """
    try:
        from orchestrator.chat_empty_close import chat_empty_close_on

        return chat_empty_close_on()
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Copilot SDK session continuity — store/restore service_session_id so
# MAF's _get_or_create_session can call resume_session() across requests.
# ---------------------------------------------------------------------------

# In-memory store: thread_id → Copilot service_session_id
# Survives browser disconnects within the same gateway process.
_copilot_session_store: dict[str, str] = {}

# Companion store: thread_id → model name used for that session.
# Used to detect model switches mid-thread so a new Copilot SDK
# session can be created with the updated model while injecting
# conversation history from messages[].
_copilot_model_store: dict[str, str] = {}


def _get_stored_session_id(thread_id: str) -> str | None:
    """Return the previously stored Copilot service_session_id for this thread."""
    sid = _copilot_session_store.get(thread_id)
    # Also try Postgres for cross-restart durability
    if not sid:
        try:
            from sqlalchemy import text
            _open = _graph_session_opener(thread_id)
            # flag ON + no resolvable tenant → skip the RLS'd read and fail
            # closed (a fresh session gets created — the safe default). flag OFF
            # → _open is the unbound get_session, byte-identical to before.
            if _open is None:
                return sid
            with _open() as s:
                row = s.execute(
                    text("SELECT service_session_id FROM chat_session WHERE id = :id"),
                    {"id": thread_id},
                ).fetchone()
            if row and row.service_session_id:
                sid = row.service_session_id
                _copilot_session_store[thread_id] = sid
        except Exception:
            pass
    return sid


def _store_session_id(thread_id: str, service_session_id: str) -> None:
    """Persist the Copilot service_session_id for future requests."""
    _copilot_session_store[thread_id] = service_session_id
    # Also persist to Postgres. It UPDATES only (task 6075): the gateway makes
    # the chat row at the run start, so a row that is gone was deleted, and
    # this must not bring it back.
    try:
        from sqlalchemy import text

        # Attribute the row to the ACTING user (the memory ContextVar is set
        # from the request's user_email at run start).  The old hardcoded
        # "system" owner made _thread_owner_ok fail for the real user until
        # the frontend upsert overwrote it — a race where the owner could not
        # cancel their own run (403).
        try:
            from acb_skills.memory_tools import \
                _get_memory_user_id
            _uid = _get_memory_user_id() or "system"
        except Exception:
            _uid = "system"

        # Resolve the session opener HERE, on the EVENT LOOP, BEFORE the
        # run_in_executor hop — _RUN_ORG is a plain dict and must never be read
        # from the worker thread, and a ContextVar would already be gone across
        # the hop (WS-29 slice 3). The chosen opener is closed over by _write.
        _open = _graph_session_opener(thread_id)
        # Fail closed: flag ON + no resolvable tenant → do NOT write with an
        # unbound/empty tenant (it would land RLS-refused or unowned). This is
        # best-effort session bookkeeping, so a logged skip is safe and correct
        # — never crash the run.
        if _open is None:
            _log.warning(
                "executor.session_store_skipped_no_org",
                thread_id=thread_id[:12],
            )
            return

        def _write():
            with _open() as s:
                s.execute(
                    text(
                        "UPDATE chat_session SET "
                        "service_session_id = :sid, "
                        # Claim system-owned rows for the real user, but never
                        # downgrade a real owner back to 'system'.
                        "user_id = CASE WHEN user_id = 'system' "
                        "THEN :uid ELSE user_id END, "
                        "updated_at = now() WHERE id = :id"
                    ),
                    {
                        "id": thread_id,
                        "uid": _uid,
                        "sid": service_session_id,
                    },
                )
                s.commit()
        import asyncio as _aio

        def _log_write_failure(fut) -> None:
            exc = fut.exception()
            if exc is not None:
                _log.warning("executor.session_store_write_failed",
                             thread_id=thread_id[:12], error=str(exc)[:200])
        _fut = _aio.get_running_loop().run_in_executor(None, _write)
        _fut.add_done_callback(_log_write_failure)
    except Exception:
        pass


def _clear_stored_session_id(thread_id: str | None) -> None:
    """Delete the stored Copilot service_session_id for *thread_id*.

    Called when a resume fails (stale session after gateway restart) so
    the next request creates a fresh Copilot SDK session instead of
    retrying a dead service_session_id.
    """
    if not thread_id:
        return
    _copilot_session_store.pop(thread_id, None)
    try:
        from sqlalchemy import text

        # Same before-the-hop tenant capture as _store_session_id (WS-29 slice
        # 3): resolve the opener on the event loop, never read _RUN_ORG from the
        # worker thread. flag OFF → the unbound get_session, byte-identical.
        _open = _graph_session_opener(thread_id)
        # Fail closed: flag ON + no resolvable tenant → skip the NULL-out rather
        # than run it unbound on a FORCE-RLS'd table. Best-effort bookkeeping.
        if _open is None:
            _log.warning(
                "executor.session_clear_skipped_no_org",
                thread_id=thread_id[:12],
            )
            return

        def _write() -> None:
            with _open() as s:
                s.execute(
                    text(
                        "UPDATE chat_session "
                        "SET service_session_id = NULL, updated_at = now() "
                        "WHERE id = :id"
                    ),
                    {"id": thread_id},
                )
                s.commit()

        import asyncio as _aio
        _aio.get_event_loop().run_in_executor(None, _write)
    except Exception:
        pass


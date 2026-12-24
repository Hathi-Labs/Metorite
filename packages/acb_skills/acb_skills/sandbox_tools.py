"""The sandbox tools: ``run_command``, the file tools and skills (WS-43d).

Spec ``project-docs/specs/maf_coding_engine.md`` §7.4 (the tools), §7.5 (host
safety), §7.7 (coverage) and §16.3 (the Projects track, D86).

**Who gets them.** Only a run that the sandbox broker covers. Today that is
projects-assistant, for an organization that ``MAF_CODING_SCOPE`` names as
``projects:<org>``. :func:`attach_for_run` is the one way in: the
projects-assistant factory calls it, and it returns a per-run VIEW of the
agent that carries :class:`ProjectsSandboxProvider`. The agent object itself
never changes (``_native_run_context.agent_with_providers``). With an empty
scope it returns the agent unchanged, so nothing about any run changes.

Two more holders read the scope target of their own. The ``code_task`` session
(WS-43e) takes :func:`code_task_session_parts`. app-builder (WS-43h, §7.8)
takes :func:`app_builder_session_parts` when ``MAF_CODING_SCOPE`` names
``app_builder`` for the run's org. Its store and its ``run_command`` read the
run binding on each call, and its ``run_command`` runs only in an app's own
workspace under the Custom Apps root.

**The boundaries are structural, and no permission mode moves them.**
Production runs ``AGENT_PERMISSION_MODE=audit``, where ``decide()`` logs and
approves everything. So ``decide()`` is called for the audit line only, and
the boundaries are these:

1. The tools exist only when ``covers(agent, org)`` is true for the run's
   own tenant (``executor._current_run_org``, never input, R5). The provider
   checks it again at the start of each turn, so a flip off ends them.
2. A command runs ONLY through ``broker.exec()``, in the container, with no
   network and no key. A broker that refuses or fails is an error, and
   nothing runs on the host (§7.1 rule 14).
3. The file tools refuse ``..``, an absolute path, a hidden root name and a
   link at any depth, through ``acb_skills.safe_open``.
4. The provider adds nothing when the run holds a host shell tool
   (``code_task``, ``run_script``, ``install_dependency``). So a sandbox
   tool never sits beside a host shell (§16.3 condition 3).
5. A covered run does not hold the host floor tools that open the working
   dir with plain path calls and no dir lock (:data:`WITHHELD_HOST_TOOLS`).
   A per-run chat middleware takes them out of each model request, and a
   per-run function middleware refuses a call to one. The file tools do
   their work, with the safe opener and the lock (review P1, fix round 1).
   The host web tools ``web_search`` and ``fetch_page`` are withheld the same
   way (:data:`HOST_NETWORK_TOOLS`). They run on the host with its network,
   so a model that an injection steers could put member data in a URL or a
   query (§16.3, the P3 review). The container has no network, and the run
   holds no web tool. The delegation tools stay: the owner kept them on
   2026-10-03, and an agent that the run calls runs outside the sandbox, with
   its own tools. H-236 binds ``no_egress`` on the covered run itself and on
   each run under it, and the rule fails closed (``acb_skills.egress``). The
   injection seam reuses :data:`HOST_NETWORK_TOOLS` there as a floor. The
   host-tool middleware here and the egress middleware share one pair
   (``acb_skills.tool_guard``).
6. The container sees ``/workspace`` READ-ONLY, except its own output folder
   and its run data. A skill loads, and its script runs, only for the member
   who made it. So no member's code or skill text reaches another member's
   run (review P1, fix round 1). The container sees only its own member's
   skill folders: the broker covers ``agent-data/skills`` and mounts those
   folders on the cover (WS-43v, ``sandbox_broker.projects_mounts``).

**What the provider adds to ONE run**, at the start of each turn:

* ``run_command(command, timeout_s)``, :func:`run_command`.
* MAF's eight file tools over :class:`~acb_skills.tenant_file_store.TenantFileStore`.
* MAF's ``SkillsProvider`` over ``agent-data/skills/`` (blob-store durable),
  with no cache, so a skill written in one turn lists on the next. A skill
  script runs in the sandbox, through its ``/workspace`` path.

``request_network_access`` asks the member for network access on a card
(§7.3, WS-43g2b). With ``sandbox_egress_enabled`` off it answers "network
access is off on this platform". Only the ``code_task`` session holds it, and
the Projects track never attaches it.

Fences: ``tests/unit/test_run_command_tool.py`` (WS43-F6),
``tests/unit/test_projects_sandbox_tools.py`` (WS43-F21) and
``tests/unit/test_run_data_hygiene.py`` (WS43-F22).
"""
from __future__ import annotations

import copy
import functools
import json
import os
import shlex
import time
from pathlib import Path
from typing import Any

from acb_common import get_logger
from acb_common.paging import page_line, paged
from agent_framework import (
    DEFAULT_FILE_ACCESS_INSTRUCTIONS,
    AgentFileStore,
    ContextProvider,
    FileAccessProvider,
    FileSkillsSource,
    SkillsProvider,
    SkillsSource,
    tool,
)

from acb_skills.addendum import render_run_sections
from acb_skills.egress import _register_platform_callable
from acb_skills.tool_guard import RefuseTools, WithholdTools, tool_name
from acb_skills.write_artifact import announce_artifact, artifact_context

_log = get_logger("acb_skills.sandbox_tools")

__all__ = [
    "APP_BUILDER_TARGET",
    "CODE_TASK_SESSION_TOOLS",
    "HOST_NETWORK_TOOLS",
    "PROJECTS_AGENT",
    "WITHHELD_HOST_TOOLS",
    "LockedSkillsSource",
    "ProjectsSandboxProvider",
    "RunAppFileStore",
    "SandboxScriptRunner",
    "app_builder_run_command",
    "app_builder_session_parts",
    "attach_for_run",
    "code_task_run_command",
    "code_task_session_parts",
    "host_tool_guard",
    "request_network_access",
    "run_code_task_command",
    "run_command",
]

PROJECTS_AGENT = "projects-assistant"
SOURCE_ID = "metorite-sandbox"
_DEFAULT_TIMEOUT_SECONDS = 60
#: The host shell tools that a sandboxed run may never hold (§16.3 condition 3).
_HOST_SHELL_TOOLS = frozenset({"code_task", "run_script", "install_dependency"})
#: Scripts of a skill live here, and only here (§7.4).
_SKILLS_REL = "agent-data/skills"
#: The host floor tools that a covered run does not hold (review P1, fix
#: round 1). Each opens the working dir with plain path calls and no dir lock,
#: so it could follow a link that a container made, or race an exec. The file
#: tools do the same work with the safe opener and the lock.
_HOST_FILE_TOOLS = frozenset({
    "write_artifact", "share_artifact", "save_note", "recall_notes",
    "get_errors", "run_diagnostics",
})
#: The host web tools that a covered run does not hold (§16.3, the P3
#: review). The core floor gives them to every agent, and they run on the
#: HOST with its network. Member data sits in ``.run/`` and in the model's
#: context, so a URL or a search query could carry it out of the platform.
HOST_NETWORK_TOOLS = frozenset({"web_search", "fetch_page"})
WITHHELD_HOST_TOOLS = _HOST_FILE_TOOLS | HOST_NETWORK_TOOLS
WITHHELD_ANSWER = (
    "{name} is off in this chat, because its commands run in a sandbox. Use the "
    "file_access_* tools for files: outputs/ is this chat's own output folder, "
    "and a file written there shows as a card."
)
#: The owner kept delegation on 2026-10-03 (§16.3), so this answer claims
#: nothing about the whole platform. It says what is true of this chat: the
#: sandbox has no network and the host web tools are off, and an agent that
#: this chat calls runs outside the sandbox.
NETWORK_WITHHELD_ANSWER = (
    "{name} is off in this chat. The sandbox that runs the commands of this "
    "chat has no network, and the host web tools web_search and fetch_page are "
    "off. An agent that you call with call_agent runs outside the sandbox. "
    "Work with the files of this chat."
)

NETWORK_OFF = "Network access is off on this platform."


def _broker_module() -> Any:
    from orchestrator import sandbox_broker

    return sandbox_broker


def _audit_decision(
    tool_name: str, command: str, arguments: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """``decide()`` with the whole command, for the audit line (§7.4 step 2).

    *arguments* replaces ``{"command": command}`` for a tool with other
    arguments (``request_network_access``, §7.3 step 2).

    It refuses a denylisted command in ``enforce`` mode only. In ``audit``
    mode it approves everything, so no boundary of this module depends on it.
    """
    try:
        from acb_skills.permission_policy import build_tool_call_context, decide

        approved, code, _detail = decide(build_tool_call_context(
            tool_name, arguments if arguments is not None else {"command": command},
        ))
    except Exception:  # a policy bug must not open or brick the tool
        return True, "decide_error"
    mode = os.environ.get("AGENT_PERMISSION_MODE", "enforce").strip().lower()
    enforced = (not approved) and mode == "enforce"
    #: The network tool names each host on the audit line (§7.3 step 2).
    #: ``build_tool_call_context`` maps no field for it, so the line says it.
    extra: dict[str, Any] = {}
    if arguments is not None and "hosts" in arguments:
        extra["hosts"] = list(arguments["hosts"])
    _log.info(
        "permission.decision", mode=mode, tool=tool_name, approved=not enforced,
        would_deny=not approved, reason=code, surface="sandbox_tool", **extra,
    )
    return not enforced, code


def _format(label: str, result: Any, saved: list[str]) -> str:
    if result.exit_code is None:
        head = f"{label} — no exit code"
    elif result.timed_out:
        head = f"{label} — timed out (exit {result.exit_code}) after {result.duration_s:.1f} s"
    else:
        head = f"{label} — exit {result.exit_code} in {result.duration_s:.1f} s"
    parts = [head]
    if result.message:
        parts.append(f"[{result.message}]")
    parts.append(result.output.rstrip() or "(no output)")
    if saved:
        shown = ", ".join(saved[:20]) + (" …" if len(saved) > 20 else "")
        parts.append(f"[{len(saved)} file(s) saved: {shown}]")
    return "\n".join(parts)


#: Task 6028: the next step after a command that the sandbox broke off. Part of
#: it may have run, so the model does not run it again on its own.
_NOT_FINISHED = ("Tell the member that the command did not finish, and to ask again in a few "
                 "minutes.")

#: A refusal comes back each time, so its next step asks for no second try.
_REFUSED = ("Tell the member this in plain words, and answer the parts of the request that "
            "you can.")
#: A second request for network access shows the member the same card again.
_NETWORK_LOST = ("Tell the member that the sandbox could not start. Do not ask for the access "
                 "again on your own, because the member must then approve it again.")


def _start_next(sb: Any, exc: BaseException) -> str:
    """The next step after a sandbox that did not start (task 6028). A refusal
    comes back each time, and any other fault can pass on a second try."""
    if isinstance(exc, sb.SandboxRefused):
        return _REFUSED
    return ("Try it once more. If it fails again, tell the member that the sandbox could not "
            "start, and to ask again in a few minutes.")


async def _run_in_sandbox(command: str, timeout_s: Any, *, tool_name: str, label: str) -> str:
    """Run *command* in the bound run's container, then sweep its outputs.

    The one code path of ``run_command`` and of a skill script. It never runs
    anything on the host.
    """
    ctx = artifact_context()
    if not ctx.get("workspace_root") or not ctx.get("session_id"):
        return f"{tool_name} failed: no run is bound, so nothing ran."
    if not isinstance(command, str) or not command.strip():
        return f"{tool_name} failed: the command is empty."
    try:
        sb = _broker_module()
    except ImportError:
        return f"{tool_name} is unavailable: the sandbox broker is not installed. Nothing ran."
    try:
        binding = sb.read_run_binding()
    except sb.SandboxError as exc:
        return f"{tool_name} refused: {exc} Nothing ran."
    if not sb.covers(binding.agent, binding.org):
        return (
            f"{tool_name} refused: the sandbox does not cover this agent for this "
            "organization. Nothing ran."
        )
    return await _exec_and_sweep(
        sb, binding, command, timeout_s, tool_name=tool_name, label=label, sweep=_sweep,
    )


async def _exec_and_sweep(
    sb: Any, binding: Any, command: str, timeout_s: Any, *,
    tool_name: str, label: str, sweep: Any,
) -> str:
    """``decide()``, one broker exec, then *sweep* under the dir lock.

    The shared half of ``run_command`` (the ``projects`` target) and of the
    ``code_task`` session's ``run_command`` (WS-43e). The caller has read the
    run binding and checked its own cover. Nothing here runs on the host.
    """
    allowed, code = _audit_decision(tool_name, command)
    if not allowed:
        return f"[blocked by permission policy: {code}]"
    try:
        timeout = int(timeout_s)
    except (TypeError, ValueError):
        timeout = _DEFAULT_TIMEOUT_SECONDS
    broker = sb.get_broker()
    started = time.time()
    try:
        handle = await broker.acquire()
    except sb.SandboxError as exc:
        return f"{tool_name} failed: {exc} Nothing ran on the host. {_start_next(sb, exc)}"
    saved: list[str] = []
    result: Any = None
    failure: str | None = None
    try:
        try:
            result = await broker.exec(handle, command, timeout)
        except sb.SandboxError as exc:
            failure = f"{tool_name} failed: {exc} Nothing ran on the host. "
            failure += _REFUSED if isinstance(exc, sb.SandboxRefused) else _NOT_FINISHED
    finally:
        # The sweep runs also when the exec raised, or the run was stopped
        # (WS-43h review round 2): a command may have written before it ended.
        try:
            saved = await _sweep_after(sb, broker, handle, binding, sweep, started)
        finally:
            await broker.release(handle)
    if failure is not None:
        return failure
    return _format(label, result, saved)


#: The longest wait for the dir lock of the sweep after a stopped command.
_SWEEP_LOCK_WAIT_S = 30.0


async def _sweep_after(
    sb: Any, broker: Any, handle: Any, binding: Any, sweep: Any, started: float,
) -> list[str]:
    """*sweep* under the dir lock, after a command, whatever its end.

    ``broker.host_files()`` needs a live container. When it is gone (a failed
    start, a stop), no process of it runs, and the dir lock alone holds off
    every other container on the dir. The wait is bounded, so a stop never
    hangs. Never raises a sandbox error.
    """
    import asyncio

    try:
        async with asyncio.timeout(_SWEEP_LOCK_WAIT_S):
            try:
                async with broker.host_files(handle):
                    return list(await sweep(binding, since=started))
            except sb.SandboxError:
                async with broker.host_dir_of(binding.workspace):
                    return list(await sweep(binding, since=started))
    except (sb.SandboxError, TimeoutError):
        return []


# ── the code_task session (WS-43e, §7.6) ─────────────────────────────────────

#: The scope target of the ``code_task`` session (§7.1, §7.7).
CODE_TASK_TARGET = "code_task"


def _code_task_binding(sb: Any, tool_name: str) -> tuple[Any, str | None]:
    """The bound run, when the ``code_task`` target covers it. Else a refusal.

    The org comes from the run binding, never from input (R5). The scope is
    read on each call, so a flip off ends the session's commands.
    """
    try:
        binding = sb.read_run_binding()
    except sb.SandboxError as exc:
        return None, f"{tool_name} refused: {exc} Nothing ran."
    if binding.target != CODE_TASK_TARGET or not sb.maf_coding_scope_allows(
        CODE_TASK_TARGET, binding.org,
    ):
        return None, (
            f"{tool_name} refused: MAF_CODING_SCOPE does not name code_task for "
            "this organization. Nothing ran."
        )
    return binding, None


async def _sweep_workspace(binding: Any, *, since: float) -> list[str]:
    """Mirror what a ``code_task`` command changed under ``agent-data/`` and ``outputs/``.

    The caller holds the dir lock. The reads use the safe opener. No card is
    shown, as on the Copilot path: the session reports its files in its text.
    """
    from acb_skills.code_tools import sweep_changed_files

    return [rel for rel, _data in await sweep_changed_files(binding.workspace, since=since)]


async def run_code_task_command(
    command: str, timeout_s: Any = _DEFAULT_TIMEOUT_SECONDS, *,
    tool_name: str = "run_command", label: str = "run_command",
) -> str:
    """Run *command* in the container of a ``code_task`` session (WS-43e).

    The one code path of the session's ``run_command`` and of its skill
    scripts. It checks the ``code_task`` target of ``MAF_CODING_SCOPE`` for
    the run's own org, and never ``covers()``, which stays ``False`` for this
    target until WS-43f (§7.7). It never runs anything on the host.
    """
    ctx = artifact_context()
    if not ctx.get("workspace_root") or not ctx.get("session_id"):
        return f"{tool_name} failed: no run is bound, so nothing ran."
    if not isinstance(command, str) or not command.strip():
        return f"{tool_name} failed: the command is empty."
    try:
        sb = _broker_module()
    except ImportError:
        return f"{tool_name} is unavailable: the sandbox broker is not installed. Nothing ran."
    binding, refusal = _code_task_binding(sb, tool_name)
    if refusal is not None:
        return refusal
    return await _exec_and_sweep(
        sb, binding, command, timeout_s, tool_name=tool_name, label=label,
        sweep=_sweep_workspace,
    )


async def code_task_run_command(command: str, timeout_s: int = _DEFAULT_TIMEOUT_SECONDS) -> str:
    """Run a shell command in this session's sandbox and return its output.

    The sandbox is a Linux container with Python 3.12, pandas, numpy,
    matplotlib, openpyxl, python-docx, python-pptx and the other packages of
    the coding image. It has NO network and NO credentials. It sees this
    agent's workspace at ``/workspace``, read-write:

    * ``/workspace/agent-data/`` holds the durable files: ``SCRIPTS.md``,
      ``scripts/`` and ``skills/``.
    * ``/workspace/outputs/`` holds the generated files of a task.
    * ``/workspace/inputs/`` holds the files that a member uploaded.

    Files that a command writes under ``agent-data/`` and ``outputs/`` are
    kept. ``/tmp`` is cleared when the sandbox restarts.

    Args:
        command: The bash command, for example
            ``"python3 /workspace/agent-data/scripts/report.py"``.
        timeout_s: Seconds before the command is killed. The most is 300.

    Returns:
        The exit code, the time, the output (cut to its first and last 6 KB
        when it is long), and the files the command saved.
    """
    return await run_code_task_command(command, timeout_s)


async def _sweep(binding: Any, *, since: float) -> list[str]:
    """Mirror what the command changed in the thread's own output folder.

    The caller holds ``broker.host_files()``. The reads use the safe opener.
    The container sees the rest of ``/workspace`` read-only, and ``.run/``
    lies outside the working dir, so the output folder is the one place a
    command can change. Each file there also shows as an artifact card.
    """
    import asyncio

    from acb_skills.code_tools import _collect_changed
    from acb_skills.tenant_file_store import first_time_shown
    from acb_skills.write_artifact import mirror_to_blob_store

    collected = await asyncio.to_thread(
        _collect_changed, binding.workspace, since, (binding.outputs_rel,),
    )
    saved: list[str] = []
    for rel, data in collected:
        # The mtime slack of the sweep lets a file from just before the
        # command through. Only new content is mirrored and shown.
        if not first_time_shown(binding.workspace, rel, data):
            continue
        try:
            await mirror_to_blob_store(rel, data, actor="agent")
        except Exception:
            continue
        announce_artifact(rel, data)
        saved.append(rel)
    return saved


async def run_command(command: str, timeout_s: int = _DEFAULT_TIMEOUT_SECONDS) -> str:
    """Run a shell command in this chat's sandbox and return its output.

    The sandbox is a Linux container with Python 3.12, pandas, numpy,
    matplotlib, openpyxl, python-docx, python-pptx and the other packages of
    the coding image. It has NO network. It sees this workspace at ``/workspace``:

    * ``/workspace/.run/`` holds the data files of this run. Put member data
      here. It is deleted when the run ends.
    * ``/workspace/outputs/`` is this chat's own output folder. A file a
      command writes here is kept, and shows in the chat as a card.
    * ``/workspace/inputs/`` holds the files that the member attached in
      this chat. It is read-only. The path that the upload message names,
      ``inputs/<thread slug>/x``, reaches the same file.
    * The rest of ``/workspace`` (``agent-data/``) is read-only. Write it with
      the file tools.

    Args:
        command: The bash command, for example
            ``"python3 /workspace/.run/chart.py"``.
        timeout_s: Seconds before the command is killed. The most is 300.

    Returns:
        The exit code, the time, the output (cut to its first and last 6 KB
        when it is long), and the files the command saved.
    """
    # Task 2494: a mid-run steer never joins a tool result. The model reads
    # it as a user turn of its next call (``orchestrator.steer.SteerTurns``).
    return await _run_in_sandbox(
        command, timeout_s, tool_name="run_command", label="run_command",
    )


#: The name of the network tool in each answer and each log line.
_NETWORK_TOOL = "request_network_access"
#: The longest reason that the card shows. The model writes the reason.
_REASON_MAX = 300
#: The limits of the card text in ``request_confirmation``. It cuts a longer
#: field, so the tool refuses a card that would not show each host whole.
_CARD_TITLE_MAX, _CARD_DETAIL_MAX, _CARD_CONTEXT_MAX = 120, 500, 4000
#: The runs with an open network card, by (org, agent, thread). One at a time
#: (review P3-3): a second grant removes the network of the first.
_OPEN_NETWORK_CARDS: set[tuple[str, str, str]] = set()
#: The answer when no member approved (§7.3 step 4).
NETWORK_NOT_APPROVED = (
    "Network access was not approved ({why}). The sandbox has no network. "
    "Do the task without the network, or say what it needs."
)


def _network_card(reason: str, hosts: tuple[str, ...]) -> tuple[str, str, str]:
    """The title, the detail and the context of the network card (§7.3).

    The model writes the reason and the hosts, so each one is fenced with
    ``tool_refusals.data``, and the card passes ``fenced=True``. *hosts* is
    the tuple that ``check_grant_hosts`` gave, and the grant gets the same one.
    """
    from acb_common.tool_refusals import data

    def line(host: str) -> str:
        # A leading dot is an allowlist entry for each name under it.
        if host.startswith("."):
            return f"- {data(host)} and every name under it"
        return f"- {data(host)}"

    title = "Let this coding task reach the network?"
    detail = f"{len(hosts)} host(s). The card lists each one."
    context = (
        f"Reason: {data(reason[:_REASON_MAX])}\n"
        "Hosts:\n" + "\n".join(line(h) for h in hosts) + "\n"
        "The sandbox of this coding task can then reach only these hosts, "
        "through the platform proxy, until the run ends or the grant time ends, "
        "whichever comes first. Nothing else changes."
    )
    return title, detail, context


def _card_fits(title: str, detail: str, context: str) -> bool:
    """True when ``request_confirmation`` shows each field whole (review P2-1)."""
    return (len(title.strip()) <= _CARD_TITLE_MAX and len(detail.strip()) <= _CARD_DETAIL_MAX
            and len(context.strip()) <= _CARD_CONTEXT_MAX)


async def request_network_access(reason: str, hosts: list[str]) -> str:
    """Ask the member for network access for this sandbox, to named hosts.

    A member of the chat must approve it on a card. Ask only when the task
    cannot be done without the network, for example to ``pip install`` a
    package. Name each host exactly, for example ``["pypi.org",
    "files.pythonhosted.org"]``. Only hosts of the platform allowlist can open.

    Args:
        reason: Why the sandbox needs the network. The member reads it.
        hosts: The exact hosts it needs.

    Returns:
        Whether the network is open, and to which hosts.
    """
    # §7.3 steps 1 to 5 (WS-43g2b). Step 1: off is off, and nothing else runs.
    try:
        sb = _broker_module()
    except ImportError:
        return NETWORK_OFF
    from acb_common import get_settings

    settings = get_settings()
    if not sb.egress_enabled(settings):
        return NETWORK_OFF
    # Step 2: the checks before any card. The org and the member come from
    # the run binding, never from input (R5, WS-63 PZ-32).
    ctx = artifact_context()
    if not ctx.get("workspace_root") or not ctx.get("session_id"):
        return f"{_NETWORK_TOOL} refused: no run is bound. The network stays off."
    binding, refusal = _code_task_binding(sb, _NETWORK_TOOL)
    if refusal is not None:
        return refusal
    member = str(ctx.get("member") or "").strip().lower()
    if not member:
        return (
            f"{_NETWORK_TOOL} refused: no member is bound to this run, so no one "
            "can approve. The network stays off."
        )
    try:
        remote = sb.sandbox_backend(settings) == sb.BACKEND_REMOTE
    except sb.SandboxError as exc:
        return f"{_NETWORK_TOOL} refused: {exc} No card was shown. The network stays off."
    if remote:
        # grant_egress refuses there, so no member is asked for nothing (P3-1).
        return (
            f"{_NETWORK_TOOL} refused: the docker-remote sandbox has no network "
            "access yet. No card was shown. The network stays off."
        )
    try:
        names = sb.check_grant_hosts(hosts, settings)
    except sb.SandboxRefused as exc:
        return f"{_NETWORK_TOOL} refused: {exc} No card was shown. The network stays off."
    why = " ".join(str(reason or "").split())
    allowed, code = _audit_decision(
        # `why` is one line of text, not a list of rows (test_read_tool_paging).
        _NETWORK_TOOL, "", {"reason": str(why)[:_REASON_MAX], "hosts": list(names)},
    )
    if not allowed:
        return f"[blocked by permission policy: {code}]"
    # Step 3: the card. A fresh request id: no late approval of an older card
    # opens a grant, and only the member of the run can answer it.
    title, detail, context = _network_card(why, names)
    if not _card_fits(title, detail, context):
        return (
            f"{_NETWORK_TOOL} refused: the card cannot show each host whole. Ask "
            "for fewer hosts. No card was shown. The network stays off."
        )
    run_key = (binding.org, binding.agent, binding.thread)
    if run_key in _OPEN_NETWORK_CARDS:
        return (
            f"{_NETWORK_TOOL} refused: a network card of this run is still open. "
            "Wait for its answer. No card was shown."
        )
    _OPEN_NETWORK_CARDS.add(run_key)
    try:
        return await _ask_and_grant(
            sb, settings, binding, member, why, names, (title, detail, context),
        )
    finally:
        _OPEN_NETWORK_CARDS.discard(run_key)


async def _ask_and_grant(
    sb: Any, settings: Any, binding: Any, member: str, why: str,
    names: tuple[str, ...], card: tuple[str, str, str],
) -> str:
    """§7.3 steps 3 to 5: the card, then the grant of the SAME tuple."""
    import uuid

    from acb_skills.ask_tools import last_card_outcome, request_confirmation

    title, detail, context = card
    approved = await request_confirmation(
        title, detail, context,
        non_interactive_default="deny",
        fenced=True,
        request_id=uuid.uuid4().hex,
        responder=member,
        timeout_s=settings.sandbox_approval_timeout_seconds,
    )
    # Step 4: a decline, a timeout, another member or no channel.
    if approved is not True:
        outcome = last_card_outcome() or "no card"
        _log.info(
            "sandbox_tools.network_not_approved", org=binding.org, agent=binding.agent,
            hosts=list(names), outcome=outcome,
        )
        return NETWORK_NOT_APPROVED.format(why=outcome)
    # Step 5: the grant, on the bound run's own container, with the SAME tuple.
    broker = sb.get_broker()
    try:
        handle = await broker.acquire()
    except sb.SandboxError as exc:
        return f"{_NETWORK_TOOL} failed: {exc} The network stays off. {_NETWORK_LOST}"
    try:
        # `why` is one line of text, not a list of rows (test_read_tool_paging).
        grant = await broker.grant_egress(handle, str(why)[:_REASON_MAX], names)
    except sb.SandboxError as exc:
        return f"{_NETWORK_TOOL} failed: {exc} The network stays off."
    finally:
        await broker.release(handle)
    return (
        "Network access is open to: " + ", ".join(grant.hosts) + ". Each request "
        "goes through the platform proxy. The access ends when this run ends, "
        "or after the grant time, whichever comes first."
    )


# H-236: the sandbox tools are the platform's own, trusted by identity.
_register_platform_callable(run_command)
_register_platform_callable(request_network_access)


# ── skills ───────────────────────────────────────────────────────────────────


class SandboxScriptRunner:
    """Runs a skill script in the sandbox, through its ``/workspace`` path (§7.4).

    It refuses a script outside ``agent-data/skills/`` of the run's working
    dir, and a script of a skill that another member made. A list of
    arguments passes as positional arguments, and a mapping as
    ``--key value`` pairs, each one shell-quoted.
    """

    def __init__(self, workspace: Path, member: str = "", run: Any = None) -> None:
        self._workspace = Path(workspace)
        self._member = str(member or "").strip().lower()
        #: The sandbox runner of the command. The ``projects`` target uses
        #: ``_run_in_sandbox``, and the ``code_task`` session uses
        #: :func:`run_code_task_command` (WS-43e). Both run in the container only.
        self._run = run or _run_in_sandbox

    def _own_skill(self, posix: str) -> bool:
        from acb_skills.agent_paths import SKILL_MINE, skill_owner, skill_top_rel

        top = skill_top_rel(posix)
        return top is not None and bool(self._member) and (
            skill_owner(self._workspace, top, self._member) == SKILL_MINE
        )

    def container_path(self, full_path: str) -> str:
        try:
            rel = Path(full_path).resolve().relative_to(self._workspace.resolve())
        except (OSError, ValueError) as exc:
            raise ValueError("The script is not in this workspace.") from exc
        posix = rel.as_posix()
        if not posix.startswith(_SKILLS_REL + "/"):
            raise ValueError("A skill script must lie under agent-data/skills/.")
        return f"/workspace/{posix}"

    async def __call__(self, skill: Any, script: Any, args: Any = None) -> str:
        del skill
        try:
            path = self.container_path(str(script.full_path))
        except ValueError as exc:
            return f"run_skill_script refused: {exc}"
        if not self._own_skill(path[len("/workspace/"):]):
            return "run_skill_script refused: only the member who made a skill may run it."
        argv: list[str] = []
        if isinstance(args, dict):
            for key, value in args.items():
                argv += [f"--{key}", str(value)]
        elif isinstance(args, (list, tuple)):
            argv = [str(a) for a in args]
        command = " ".join(shlex.quote(p) for p in ["python3", path, *argv])
        return await self._run(
            command, _DEFAULT_TIMEOUT_SECONDS,
            tool_name="run_skill_script", label=f"skill script {script.name}",
        )


# ── the per-run provider ─────────────────────────────────────────────────────


class _BrokerGuard:
    """The broker's lock, dirs and quota, for :class:`TenantFileStore`."""

    def __init__(self, broker: Any, binding: Any) -> None:
        self._broker = broker
        self._binding = binding

    def hold(self) -> Any:
        return self._broker.host_dir()

    async def prepare(self) -> None:
        await self._broker.ensure_thread_dirs(self._binding)

    def writes_refused(self) -> bool:
        return bool(self._broker.writes_refused(self._binding.workspace))


def _tool_names(agent: Any) -> set[str]:
    """Every tool name the agent object holds, in each shape MAF uses."""
    names: set[str] = set()
    pools: list[Any] = []
    options = getattr(agent, "default_options", None)
    if isinstance(options, dict):
        pools.append(options.get("tools") or [])
    for attr in ("tools", "_tools"):
        pools.append(getattr(agent, attr, None) or [])
    for pool in pools:
        if not isinstance(pool, (list, tuple)):
            continue
        for item in pool:
            name = getattr(item, "name", None) or getattr(
                getattr(item, "func", item), "__name__", None,
            )
            if isinstance(name, str):
                names.add(name)
    return names


def _file_instructions() -> str:
    return DEFAULT_FILE_ACCESS_INSTRUCTIONS + (
        "\n- These are the files that `run_command` sees under `/workspace`: "
        "`agent-data/`, `inputs/`, `outputs/` and `.run/`. `outputs/` is this "
        "chat's own output folder. `inputs/` holds the files that the member "
        "attached in this chat. A path that the upload message or a card names, "
        "with the chat's folder name after `inputs/` or `outputs/`, reaches the "
        "same file. `.run/` holds the data files of this run, "
        "and it is deleted when the run ends. A command can write only "
        "`outputs/` and `.run/`."
        "\n- This chat has no web access: `web_search` and `fetch_page` are off."
    )


class LockedSkillsSource(SkillsSource):
    """A skills source that lists ``agent-data/skills/`` under the dir lock.

    A caller-supplied source, so ``SkillsProvider`` caches nothing: the list
    is read on each turn, and a skill written in one turn lists on the next.
    It reads nothing when ``agent-data`` or ``agent-data/skills`` is a link
    (the safe opener). A skill's extra files are not offered as resources:
    the model reads them with the file tools, which use the safe opener and
    the lock. Scripts run in the sandbox (:class:`SandboxScriptRunner`).
    """

    def __init__(self, workspace: Path, guard: Any, member: str = "", run: Any = None) -> None:
        self._workspace = Path(workspace)
        self._guard = guard
        self._member = str(member or "").strip().lower()
        self._inner = FileSkillsSource(
            str(self._workspace / _SKILLS_REL),
            script_runner=SandboxScriptRunner(self._workspace, self._member, run),
            resource_extensions=(),
        )

    def _scan(self, context: Any, upgraded: list[tuple[str, bytes]]) -> list[Any]:
        """MAF's scan and the author filter, in a worker thread.

        ``FileSkillsSource.get_skills`` does its disk work synchronously, so
        it runs here, off the event loop, on a loop of its own. Only the
        skills that this run's member made come back (review P1, fix round 1).
        """
        import asyncio

        from acb_skills import safe_open
        from acb_skills.agent_paths import SKILL_MINE, skill_owner

        try:
            if safe_open.list_dir(self._workspace, _SKILLS_REL) is None:
                return []
        except (safe_open.UnsafePath, OSError):
            return []
        if not self._member:
            return []
        skills = asyncio.run(self._inner.get_skills(context))
        root = (self._workspace / _SKILLS_REL).resolve()
        mine: list[Any] = []
        for skill in skills:
            try:
                top = Path(skill.path).resolve().relative_to(root).parts[0]
            except (AttributeError, IndexError, OSError, ValueError):
                continue
            owner = skill_owner(
                self._workspace, f"{_SKILLS_REL}/{top}", self._member, upgraded=upgraded,
            )
            if owner == SKILL_MINE:
                mine.append(skill)
        return mine

    async def get_skills(self, context: Any) -> list[Any]:
        """This member's skills. A marker from before WS-43v that holds this
        member's address becomes the member id here, on disk and in the blob
        store, so the address does not stay in ``agent-data/``.
        """
        import asyncio

        upgraded: list[tuple[str, bytes]] = []
        async with self._guard.hold():
            skills = await asyncio.to_thread(self._scan, context, upgraded)
        if upgraded:
            from acb_skills.write_artifact import mirror_to_blob_store

            for rel, data in upgraded:
                await mirror_to_blob_store(rel, data, mime_type="text/plain", action="modify")
        return skills


class ProjectsSandboxProvider(ContextProvider):
    """Adds the sandbox tools to ONE run of a covered agent (§16.3).

    Built per run by :func:`attach_for_run`, and read at the start of each
    turn (``before_run``). It reads the run binding then, never input. It adds
    nothing when the run is not covered, when the run holds a host shell
    tool, or when the thread id cannot name a folder.
    """

    def __init__(self, agent_name: str) -> None:
        super().__init__(SOURCE_ID)
        self.agent_name = agent_name

    async def before_run(
        self, *, agent: Any, session: Any, context: Any, state: dict[str, Any],
    ) -> None:
        prepared = _layout(self.agent_name, agent)
        if prepared is None:
            return
        broker, binding = prepared
        await _add_tools(broker, binding, agent, session, context, state)


def _is_host_tool(item: Any) -> bool:
    return _one_tool_name(item) in WITHHELD_HOST_TOOLS


def _host_answer(name: str) -> str:
    answer = NETWORK_WITHHELD_ANSWER if name in HOST_NETWORK_TOOLS else WITHHELD_ANSWER
    return answer.format(name=name)


class WithholdHostTools(WithholdTools):
    """Takes :data:`WITHHELD_HOST_TOOLS` out of each model request of ONE run.

    The one pair of ``acb_skills.tool_guard``, with the host-tool rule.
    """

    def __init__(self) -> None:
        super().__init__(_is_host_tool)


class RefuseHostTools(RefuseTools):
    """Refuses a call to a withheld host tool, in case the model names one."""

    def __init__(self) -> None:
        super().__init__(_is_host_tool, _host_answer)


_one_tool_name = tool_name


# ── Paged reads of the sandbox files (agent reads page, part 2) ─────────────
#
# MAF's ``file_access_read`` and ``file_access_read_lines`` return a whole file
# when no end line is given, and ``file_access_ls`` returns every entry, so one
# call can flood the context. A read now shows one window, and a list one page,
# and each says how to get the rest (``acb_common.paging``). The window holds
# whole lines. A single line longer than the window is cut, and the answer
# says so. Fence: ``tests/unit/test_read_tool_paging.py``.

#: Lines in one window of a file read.
FILE_READ_LINES = 400
#: Characters in one window of a file read. A window ends on a line before it.
FILE_READ_CHARS = 40_000
#: Entries in one page of a directory list.
LS_PAGE = 200

_READ = "file_access_read"
_READ_LINES = "file_access_read_lines"
_LS = "file_access_ls"


def _lines(content: str) -> list[str]:
    """MAF's line rule: split on ``\\n`` only, each line keeps its terminator,
    and a final newline leaves a final empty line."""
    parts = content.split("\n")
    return [p + "\n" for p in parts[:-1]] + [parts[-1]]


def _window(lines: list[str], first: int, last: int) -> int:
    """How many lines from 1-based *first* fit in one window, at most to *last*."""
    count, used = 0, 0
    for line in lines[first - 1:last]:
        if count and (count >= FILE_READ_LINES or used + len(line) > FILE_READ_CHARS):
            break
        count += 1
        used += len(line)
    return max(1, count)


def _long_line(text: str, number: int) -> str:
    """*text*, cut to the window when one line is longer than it."""
    if len(text) <= FILE_READ_CHARS:
        return text
    size = len(text)
    return "\n".join((text[:FILE_READ_CHARS], (
        f"Line {number} holds {size} characters, and this shows the first "
        f"{FILE_READ_CHARS}. Use run_command to read the rest of it.")))


def _is_file_text(result: Any, file_name: str) -> bool:
    """False for MAF's own error and not-found answers."""
    return isinstance(result, str) and not (
        result.startswith("Could not read") or result == f"File '{file_name}' not found.")


def _paged_read(read: Any) -> Any:
    @functools.wraps(read)
    async def file_access_read(file_name: str) -> str:
        content = await read(file_name=file_name)
        if not _is_file_text(content, file_name):
            return content
        lines = _lines(content)
        shown = _window(lines, 1, len(lines))
        if shown >= len(lines):
            return _long_line(content, 1)
        body = "".join(lines[k] for k in range(shown))
        body = _long_line(body, 1) if shown == 1 else body
        line = page_line(len(lines), 0, shown, param="start_line", base=1,
                         noun="lines", tool=_READ_LINES)
        return "\n".join((body.rstrip("\n"), line))

    return file_access_read


def _paged_read_lines(read_lines: Any, read: Any) -> Any:
    @functools.wraps(read_lines)
    async def file_access_read_lines(file_name: str, start_line: int,
                                     end_line: int | None = None) -> str:
        content = await read(file_name=file_name)
        if not _is_file_text(content, file_name) or not isinstance(start_line, int) \
                or start_line < 1:
            return await read_lines(file_name=file_name, start_line=start_line,
                                    end_line=end_line)
        lines = _lines(content)
        last = len(lines) if end_line is None else min(int(end_line), len(lines))
        if start_line > len(lines) or last < start_line:
            # MAF's own answer for a range that does not exist.
            return await read_lines(file_name=file_name, start_line=start_line,
                                    end_line=end_line)
        shown = _window(lines, start_line, last)
        result = await read_lines(file_name=file_name, start_line=start_line,
                                  end_line=start_line + shown - 1)
        result = _long_line(result, start_line) if shown == 1 else result
        if start_line + shown - 1 >= last:
            return result
        line = page_line(len(lines), start_line - 1, shown, param="start_line",
                         base=1, noun="lines")
        return "\n".join((result.rstrip("\n"), line))

    return file_access_read_lines


def _paged_ls(ls_tool: Any) -> Any:
    """``file_access_ls`` with an ``offset``, as a new tool of the same name."""
    from pydantic import BaseModel, Field

    ls = ls_tool.func

    class _ListPage(BaseModel):
        directory: str | None = Field(
            default=None,
            description="Relative directory to list; omit or pass empty to list the root.")
        glob_pattern: str | None = Field(
            default=None,
            description='Optional glob (e.g. "*.md") matched against entry names.')
        offset: int = Field(default=0, description="Where the page starts. 0 is the first.")

    async def file_access_ls(directory: str | None = None, glob_pattern: str | None = None,
                             offset: int = 0) -> Any:
        listed = await ls(directory=directory, glob_pattern=glob_pattern)
        if not isinstance(listed, list):
            return listed
        page = paged(listed, offset, LS_PAGE, default=LS_PAGE, maximum=LS_PAGE,
                     noun="entries")
        if not page.line:
            return page.items
        return "\n".join((json.dumps(page.items), page.line))

    return tool(
        name=_LS,
        description=f"{ls_tool.description} {LS_PAGE} entries a page: offset reads the next.",
        schema=_ListPage,
        approval_mode=getattr(ls_tool, "approval_mode", None) or "never_require",
    )(file_access_ls)


def page_file_tools(tools: list[Any]) -> list[Any]:
    """MAF's file tools with a window on each read and a page on each list.

    Every other tool comes back unchanged. The read tools keep their name,
    their description and their schema. The list tool gains ``offset``.
    """
    by_name = {_one_tool_name(t): t for t in tools}
    read = getattr(by_name.get(_READ), "func", None)
    out: list[Any] = []
    for item in tools:
        name = _one_tool_name(item)
        func = getattr(item, "func", None)
        if name == _READ and callable(func):
            clone = copy.copy(item)
            clone.func = _paged_read(func)
            out.append(clone)
        elif name == _READ_LINES and callable(func) and callable(read):
            clone = copy.copy(item)
            clone.func = _paged_read_lines(func, read)
            out.append(clone)
        elif name == _LS and callable(func):
            out.append(_paged_ls(item))
        else:
            out.append(item)
    return out


def _layout(agent_name: str, agent: Any) -> tuple[Any, Any] | None:
    try:
        sb = _broker_module()
    except ImportError:
        return None
    try:
        binding = sb.read_run_binding()
    except sb.SandboxError as exc:
        _log.info("sandbox_tools.not_bound", agent=agent_name, reason=str(exc)[:200])
        return None
    if binding.agent != agent_name or not sb.covers(agent_name, binding.org):
        return None
    held = _tool_names(agent) & _HOST_SHELL_TOOLS
    if held:
        _log.warning(
            "sandbox_tools.host_shell_present", agent=agent_name, tools=sorted(held),
        )
        return None
    try:
        binding.thread_slug  # noqa: B018 — raises on an id that names no folder
    except ValueError:
        _log.info("sandbox_tools.thread_id_refused", agent=agent_name)
        return None
    return sb.get_broker(), binding


async def _add_tools(
    broker: Any, binding: Any, agent: Any, session: Any, context: Any, state: dict[str, Any],
) -> None:
    from acb_skills.tenant_file_store import TenantFileStore

    member = str(artifact_context().get("member") or "")
    guard = _BrokerGuard(broker, binding)
    store = TenantFileStore(
        workspace=binding.workspace, outputs_rel=binding.outputs_rel,
        run_data=binding.run_data, guard=guard, member=member,
        inputs_rel=binding.inputs_rel, instance=binding.instance,
    )
    files = FileAccessProvider(
        store,
        source_id=f"{SOURCE_ID}-files",
        instructions=_file_instructions(),
        # A chat member is present, but the store is the boundary: it reaches
        # only this run's own files, and refuses links and escapes.
        disable_readonly_tool_approval=True,
        disable_write_tool_approval=True,
    )
    before = len(context.tools)
    await files.before_run(agent=agent, session=session, context=context, state=state)
    skills = SkillsProvider(
        LockedSkillsSource(binding.workspace, guard, member),
        source_id=f"{SOURCE_ID}-skills",
        disable_load_skill_approval=True,
        disable_read_skill_resource_approval=True,
        disable_run_skill_script_approval=True,
    )
    await skills.before_run(agent=agent, session=session, context=context, state=state)
    # Agent reads page, part 2: a window on each file read, a page on each list.
    context.tools[before:] = page_file_tools(context.tools[before:])
    # H-236: the provider tools ARE the platform's, so record each one by
    # identity under its tool name. Task 2494: no tool result carries a steer,
    # so these tools need no steer wrap. The model reads a steer as a user turn.
    for added in context.tools[before:]:
        _register_platform_callable(getattr(added, "func", None), _one_tool_name(added))
    context.extend_tools(SOURCE_ID, [tool(run_command, approval_mode="never_require")])
    context.extend_middleware(SOURCE_ID, [WithholdHostTools(), RefuseHostTools()])
    # WS-43u (§16.3): the rules for code, keyed on `run_command`. They come
    # from the tools that this turn now holds, so a run without the tool never
    # reads them.
    rules = render_run_sections(_one_tool_name(t) for t in context.tools)
    if rules:
        context.extend_instructions(SOURCE_ID, rules)


def attach_for_run(agent: Any, agent_name: str) -> Any:
    """The object a factory hands to this run: *agent*, or a view with the tools.

    *agent* itself, unchanged, unless the broker covers *agent_name* for the
    run's own tenant. Then a per-run view (``agent_with_providers``) that
    carries :class:`ProjectsSandboxProvider`. The agent object is never
    changed, so a concurrent run of another organization can never see the
    tools (§16.3).
    """
    try:
        sb = _broker_module()
        from orchestrator.executor import _current_run_org
    except ImportError:
        return agent
    try:
        org = _current_run_org()
        covered = bool(org) and sb.covers(agent_name, str(org))
    except Exception as exc:
        _log.warning("sandbox_tools.cover_check_failed", agent=agent_name, error=str(exc)[:200])
        return agent
    if not covered:
        return agent
    from orchestrator._native_run_context import agent_with_providers

    _log.info("sandbox_tools.attached", agent=agent_name)
    return agent_with_providers(agent, [ProjectsSandboxProvider(agent_name)])


# ── the code_task session's parts (WS-43e, §7.4, §7.6) ───────────────────────


class _WorkspaceGuard:
    """The broker's dir lock and quota, for the ``code_task`` session's store.

    ``hold()`` is the broker's ``host_dir()``, which reads the run binding
    itself (R5) and takes the SAME lock as every container on the dir. The
    flat map needs no thread folder, so ``prepare()`` makes nothing.
    """

    def __init__(self, broker: Any, workspace: Path) -> None:
        self._broker = broker
        self._workspace = Path(workspace)

    def hold(self) -> Any:
        return self._broker.host_dir()

    async def prepare(self) -> None:
        return None

    def writes_refused(self) -> bool:
        return bool(self._broker.writes_refused(self._workspace))


#: The tools that a ``code_task`` session may hold, and no other (WS-43e).
#: ``run_command`` and ``request_network_access``, MAF's eight file tools and
#: the three skill tools. A session that holds any other tool, such as a web
#: search that an ``agent-framework-core`` upgrade adds, has it withheld from
#: each request and refused on a call (``code_session.SessionToolPin``).
CODE_TASK_FILE_TOOLS = frozenset({
    "file_access_read", "file_access_read_lines", "file_access_write",
    "file_access_replace", "file_access_replace_lines", "file_access_ls",
    "file_access_grep", "file_access_delete",
})
CODE_TASK_SKILL_TOOLS = frozenset({"load_skill", "read_skill_resource", "run_skill_script"})
CODE_TASK_SESSION_TOOLS = frozenset(
    {"run_command", "request_network_access"} | CODE_TASK_FILE_TOOLS | CODE_TASK_SKILL_TOOLS,
)


def code_task_session_parts(binding: Any) -> tuple[Any, Any, list[Any]]:
    """``(file store, skills provider, tools)`` of one ``code_task`` session.

    *binding* is the run binding that the broker read (R5). The store is
    :class:`~acb_skills.tenant_file_store.WorkspaceFileStore` over the same
    dir that the container mounts. The skills live under
    ``agent-data/skills/``, list with no cache, and run their scripts in the
    container (:func:`run_code_task_command`). The tools are the session's
    ``run_command`` and ``request_network_access``. Neither takes MAF's own
    approval prompt. ``request_network_access`` asks the member of the chat
    on its own card (§7.3), because ``code_task`` runs inside the tool call
    of the chat turn. With no chat, the card fails closed.
    """
    from acb_skills.tenant_file_store import WorkspaceFileStore

    sb = _broker_module()
    broker = sb.get_broker()
    member = str(artifact_context().get("member") or "")
    guard = _WorkspaceGuard(broker, binding.workspace)
    store = WorkspaceFileStore(
        workspace=binding.workspace, guard=guard, member=member, instance=binding.instance,
    )
    skills = SkillsProvider(
        LockedSkillsSource(binding.workspace, guard, member, run=run_code_task_command),
        source_id=f"{SOURCE_ID}-code-task-skills",
        disable_load_skill_approval=True,
        disable_read_skill_resource_approval=True,
        disable_run_skill_script_approval=True,
    )
    tools = [
        tool(code_task_run_command, name="run_command", approval_mode="never_require"),
        tool(request_network_access, approval_mode="never_require"),
    ]
    return store, skills, tools


# ── app-builder on the MAF harness (WS-43h, §7.8) ────────────────────────────
#
# The app-builder factory builds its harness agent BEFORE the executor binds
# the run, so these parts hold no binding. Each call reads the run binding
# itself (R5): the org, the agent, the thread and the dir. A call refuses
# when the run is not app-builder, or when ``MAF_CODING_SCOPE`` does not name
# ``app_builder`` for the run's own org. Nothing here runs on the host.

#: The scope target of app-builder (§7.1, §7.8).
APP_BUILDER_TARGET = "app_builder"

#: The answer when a tool would work in a dir that is not an app's own.
APP_ONLY_ANSWER = (
    "{tool} refused: the App Workshop builder works only in an app's own "
    "workspace. Open the app in the App Workshop, then ask again. Nothing ran."
)


def _app_builder_binding(sb: Any, tool_name: str) -> tuple[Any, str | None]:
    """The bound run, when the ``app_builder`` target covers it. Else a refusal.

    The org comes from the run binding, never from input (R5). The scope is
    read on each call, so a flip off ends the agent's tools at once.
    """
    try:
        binding = sb.read_run_binding()
    except sb.SandboxError as exc:
        return None, f"{tool_name} refused: {exc} Nothing ran."
    if binding.target != APP_BUILDER_TARGET or not sb.maf_coding_scope_allows(
        APP_BUILDER_TARGET, binding.org,
    ):
        return None, (
            f"{tool_name} refused: MAF_CODING_SCOPE does not name app_builder for "
            "this organization. Nothing ran."
        )
    return binding, None


async def _sweep_app_links(binding: Any, *, since: float) -> list[str]:
    """Remove each link, and each nested ``.git``, that a command made (WS-43h).

    The caller holds the dir lock, so no process of the container runs. A
    host reader that follows links (the host T2 build) then never meets one
    (review P0). A nested repo has its own config, and host git would run
    inside it (review round 2, P0). The top ``.git`` has a read-only cover.
    The app's files stay on disk only, as the Copilot CLI left them, so
    nothing is mirrored and no card is shown.
    """
    import asyncio

    from acb_skills import safe_open

    del since

    def _remove_both(workspace: Any) -> tuple[list[str], list[str]]:
        # ONE thread call for both removals (task 2465). A thread cannot be
        # cancelled. When the 30 s timeout of `_sweep_after` cancels the await,
        # this function still ends, so a nested `.git` is never left behind
        # because the link sweep was slow. Two `to_thread` calls would let the
        # cancel land between them, and the second would never start.
        return (
            safe_open.remove_links(workspace),
            safe_open.remove_nested_git(workspace),
        )

    links, repos = await asyncio.to_thread(_remove_both, binding.workspace)
    if links or repos:
        _log.warning(
            "sandbox_tools.app_dir_swept", links=len(links), nested_git=len(repos),
            first=(links or repos)[0],
        )
    return []


async def app_builder_run_command(
    command: str, timeout_s: int = _DEFAULT_TIMEOUT_SECONDS,
) -> str:
    """Run a shell command in this app's sandbox and return its output.

    The sandbox is a Linux container with Node.js 22, Python 3.12 and bash.
    It has NO network and NO credentials. It sees the app's workspace at
    ``/workspace``, read-write, and the command starts there. The build
    scripts are at ``/opt/app-builder/build/``, and the T2 vendor cache is at
    ``/opt/t2-vendor``.

    Args:
        command: The bash command, for example
            ``"node /opt/app-builder/build/build_t2.mjs ."``.
        timeout_s: Seconds before the command is killed. The most is 300.

    Returns:
        The exit code, the time, and the output (cut to its first and last
        6 KB when it is long).
    """
    tool_name = "run_command"
    ctx = artifact_context()
    if not ctx.get("workspace_root") or not ctx.get("session_id"):
        return f"{tool_name} failed: no run is bound, so nothing ran."
    if not isinstance(command, str) or not command.strip():
        return f"{tool_name} failed: the command is empty."
    try:
        sb = _broker_module()
    except ImportError:
        return f"{tool_name} is unavailable: the sandbox broker is not installed. Nothing ran."
    binding, refusal = _app_builder_binding(sb, tool_name)
    if refusal is not None:
        return refusal
    if binding.instance:
        # A store key means the tenant dir ``o:<org>``, not an app's own dir.
        # It holds the files of every thread and member, and the container
        # mounts its dir whole and read-write (the rule of WS-43e for code_task).
        return APP_ONLY_ANSWER.format(tool=tool_name)
    return await _exec_and_sweep(
        sb, binding, command, timeout_s, tool_name=tool_name, label=tool_name,
        sweep=_sweep_app_links,
    )


# H-236: the platform's own tool, trusted by identity. It has no network.
_register_platform_callable(app_builder_run_command, "run_command")


class RunAppFileStore(AgentFileStore):
    """The file store of app-builder's harness agent (WS-43h, §7.8).

    MAF's ``FileAccessProvider`` holds ONE store for the life of the agent,
    and the factory builds the agent before the run is bound. So this store
    holds no dir. Each call reads the run binding (R5) and works on an
    :class:`~acb_skills.tenant_file_store.AppWorkspaceFileStore` over the
    run's own dir, under the broker's dir lock. A call outside an
    ``app_builder`` run raises ``ValueError``, which the file tool shows to
    the model as its answer.

    A run with a store key works in the tenant dir ``o:<org>``, which holds
    the uploads of every thread and member (H-227). The flat map of an app
    dir would read them all, so the file tools refuse there, as
    ``run_command`` does (WS-43h review P2).
    """

    def _inner(self) -> Any:
        from acb_skills.tenant_file_store import AppWorkspaceFileStore

        sb = _broker_module()
        binding, refusal = _app_builder_binding(sb, "file_access")
        if refusal is not None:
            raise ValueError(refusal)
        if binding.instance:
            raise ValueError(APP_ONLY_ANSWER.format(tool="file_access"))
        member = str(artifact_context().get("member") or "")
        guard = _WorkspaceGuard(sb.get_broker(), binding.workspace)
        return AppWorkspaceFileStore(workspace=binding.workspace, guard=guard, member=member)

    async def write(self, path: str, content: str, *, overwrite: bool = True) -> None:
        await self._inner().write(path, content, overwrite=overwrite)

    async def read(self, path: str) -> str | None:
        return await self._inner().read(path)

    async def delete(self, path: str) -> bool:
        return await self._inner().delete(path)

    async def list_children(self, directory: str = "") -> list[Any]:
        return await self._inner().list_children(directory)

    async def file_exists(self, path: str) -> bool:
        return await self._inner().file_exists(path)

    async def create_directory(self, path: str) -> None:
        await self._inner().create_directory(path)

    async def search(
        self,
        directory: str,
        regex_pattern: str,
        glob_pattern: str | None = None,
        *,
        recursive: bool = False,
    ) -> list[Any]:
        return await self._inner().search(
            directory, regex_pattern, glob_pattern, recursive=recursive,
        )


def host_tool_guard() -> list[Any]:
    """The pair that takes :data:`WITHHELD_HOST_TOOLS` out of a sandboxed run.

    The same pair as a covered ``projects`` run (§16.3): the host floor tools
    that open the working dir with plain path calls, and the host web tools.
    A container writes app-builder's dir, so a link there could steer a host
    file call (§7.5 rule B).
    """
    return [WithholdHostTools(), RefuseHostTools()]


def app_builder_session_parts() -> tuple[Any, list[Any]]:
    """``(file store, tools)`` of app-builder's harness agent (WS-43h, §7.8).

    The store is :class:`RunAppFileStore`. The one tool is ``run_command``
    (:func:`app_builder_run_command`), with no approval prompt: the store and
    the broker are the boundary, and the container has no network.
    """
    return RunAppFileStore(), [
        tool(app_builder_run_command, name="run_command", approval_mode="never_require"),
    ]

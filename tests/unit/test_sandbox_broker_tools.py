"""SBX-4a and SBX-4b1 — the ``tools`` target of the broker.

``agent_sandbox.md`` §6.2, §0c item 4 and §12.4 decisions 1, 2 and 4.

- :meth:`SandboxBroker.acquire` refuses the ``tools`` target, even with
  ``tools:*`` in ``MAF_CODING_SCOPE``, and calls no ``docker``. The one way
  in is :meth:`SandboxBroker.acquire_tool` (SBX-4b1).
- The ``docker-remote`` backend runs it since SBX-15b1 (``REMOTE_TARGETS``
  holds ``tools``), still through ``acquire_tool`` only.
- Only the broker's own ``user-tool`` name maps to ``tools``.
- A ``tools`` agent is never "covered", so the D85 seam never gives it the
  host shell back.

The parser half is SBX-F24, ``test_sandbox_scope_all_orgs.py``.

SBX-15b2 adds done-when 15 of §12.10: a tool build, its smoke test and the
one-org lock on a second daemon, through the remote proxy with no mount.

SBX-4b1 adds done-when 20 (the token reaches the command by an env file
only) and 23 (the two mounts of ``<tool-data>``, no overlap with
``projects_mounts``, and ``end_run`` removes ``<tool-data>``). It also holds
the scope check, the two caps and the lock of (org, thread) of
``acquire_tool`` (decision 1).
"""
from __future__ import annotations

import json
import stat
import uuid
from pathlib import Path
from typing import Any

import pytest
from orchestrator import sandbox_broker as sb

from tests.unit._sandbox_broker_fakes import (
    FakeDocker,
    bound_run,
    configure_env,
    flag_values,
    mounts_of,
)
from tests.unit.test_coding_sandbox_image import coding_sandbox_image  # noqa: F401

ORG = "aaaaaaaa-0000-0000-0000-00000000004b"


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    values = configure_env(monkeypatch, tmp_path)
    monkeypatch.setattr(values["settings"], "maf_coding_scope", "code_task:*,tools:*")
    return values


@pytest.fixture
def docker() -> FakeDocker:
    return FakeDocker()


@pytest.fixture
def broker(docker: FakeDocker, env: dict[str, Any]) -> sb.SandboxBroker:
    return sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]


async def test_acquire_refuses_the_tools_target(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    with bound_run(ORG, agent=sb.USER_TOOL_AGENT), pytest.raises(
        sb.SandboxRefused, match="only through build_tool",
    ):
        await broker.acquire()
    assert docker.calls == [], "a refused tools start calls no docker"


async def test_a_code_task_still_starts_with_tools_in_the_scope(
    broker: sb.SandboxBroker, docker: FakeDocker,
) -> None:
    with bound_run(ORG, agent="agent-x"):
        handle = await broker.acquire()
    assert handle.binding.target == "code_task"
    assert len(docker.runs()) == 1
    await broker.stop()


async def test_docker_remote_admits_the_tools_target_through_acquire_tool_only(
    broker: sb.SandboxBroker, docker: FakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SBX-15b1 (§12.10 D1): ``REMOTE_TARGETS`` holds ``tools`` now, so
    ``_check_target`` admits it on the remote backend. ``acquire`` still
    refuses it, because ``acquire_tool`` is the one way in."""
    assert sb.TOOLS_TARGET in sb.REMOTE_TARGETS
    s = env["settings"]
    monkeypatch.setattr(s, "sandbox_backend", "docker-remote")
    monkeypatch.setattr(s, "sandbox_docker_host", "ssh://sandbox@10.20.30.40:2222")
    with bound_run(ORG, agent=sb.USER_TOOL_AGENT):
        binding = sb.read_run_binding()
        with pytest.raises(sb.SandboxRefused, match="only through build_tool"):
            await broker.acquire()
    sb.SandboxBroker._check_target(binding, sb.BACKEND_REMOTE)
    assert docker.calls == []


def test_target_for_agent_maps_only_user_tool() -> None:
    assert sb.target_for_agent(sb.USER_TOOL_AGENT) == sb.TOOLS_TARGET
    for agent in ("tools", "user_tool", "user-tools", "agent-x", ""):
        assert sb.target_for_agent(agent) != sb.TOOLS_TARGET, agent


def test_a_tools_agent_is_never_covered(
    broker: sb.SandboxBroker, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The D85 seam gives the host shell back only on a cover. ``tools`` has
    none, so the shell stays withheld whatever the scope holds."""
    monkeypatch.setattr(broker, "healthy", lambda: True)
    assert broker.covers(sb.USER_TOOL_AGENT, ORG) is False
    monkeypatch.setattr(sb, "_BROKER", broker)
    assert sb.lifts_shell_block(sb.USER_TOOL_AGENT, ORG) is False


# ── SBX-4b1: acquire_tool, the mounts and the env file ──────────────────────

ORG_B = "bbbbbbbb-0000-0000-0000-00000000004b"
TOKEN = "msbx_" + "T" * 43


def _thread() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def tools_on(env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The settings that a build needs: the scope, egress and a door upstream."""
    s = env["settings"]
    monkeypatch.setattr(s, "maf_coding_scope", "code_task:*,projects:*,tools:*")
    monkeypatch.setattr(s, "sandbox_egress_enabled", True)
    monkeypatch.setattr(s, "sandbox_egress_door_upstream", "10.0.0.5:8080")
    monkeypatch.setattr(s, "sandbox_max_per_org", 4)
    monkeypatch.setattr(s, "sandbox_max_total", 8)
    # SBX-15b1 (§12.10 D6): a local tools start runs in dev only.
    monkeypatch.setattr(s, "acb_env", "dev")
    return env


async def test_acquire_tool_refuses_without_the_tools_scope(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision 1: the scope check. Mutation: drop the scope check -> red."""
    monkeypatch.setattr(tools_on["settings"], "maf_coding_scope", "code_task:*")
    with bound_run(ORG, thread=_thread()), pytest.raises(sb.SandboxRefused, match="tools"):
        await broker.acquire_tool()
    monkeypatch.setattr(tools_on["settings"], "maf_coding_scope", f"tools:{ORG_B}")
    with bound_run(ORG, thread=_thread()), pytest.raises(sb.SandboxRefused, match="tools"):
        await broker.acquire_tool()
    assert docker.calls == []


async def test_acquire_tool_keys_the_container_on_user_tool(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
) -> None:
    thread = _thread()
    with bound_run(ORG, thread=thread):
        handle = await broker.acquire_tool()
        assert handle.binding == sb.read_tool_binding()
    assert handle.agent == sb.USER_TOOL_AGENT and handle.binding.target == sb.TOOLS_TARGET
    run = docker.runs()[0]
    labels = flag_values(run, "--label")
    assert f"{sb.LABEL_AGENT}={sb.USER_TOOL_AGENT}" in labels
    env = dict(v.split("=", 1) for v in flag_values(run, "--env"))
    assert "PIP_USER" not in env, "pip --target refuses PIP_USER"
    assert env["PYTHONNOUSERSITE"] == "1" and env["PYTHONSAFEPATH"] == "1"
    await broker.release_tool(handle)
    await broker.stop()


def _probes(docker: FakeDocker) -> list[list[str]]:
    return [c for c in docker.calls if c[0] == "exec" and sb.PID_PROBE in c]


@pytest.mark.parametrize("first", [
    sb.DockerResult(0, "", ""),            # the keep-alive is not there yet
    sb.DockerResult(0, "7\n9\n", ""),      # a second process, still in its start
    sb.DockerResult(1, "", "container is not running"),
])
async def test_t6028_a_container_that_did_not_settle_gets_one_more_probe(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch, first: sb.DockerResult,
) -> None:
    """Task 6028 item 3. The first settle probe fails, the broker waits
    ``SETTLE_RETRY_S`` and probes the SAME container once more. It settles,
    so the start succeeds with one ``docker run`` and no removal. The pause
    of ``SETTLE_RETRY_S`` comes before the second probe (round 3).
    Mutations: set ``SETTLE_TRIES`` to 1, or drop the pause -> red."""
    assert sb.SETTLE_RETRY_S > 0, "the retry waits for the container"
    order: list[str] = []
    real_sleep = sb.asyncio.sleep

    async def pause(delay: float, *a: Any, **kw: Any) -> Any:
        if delay == sb.SETTLE_RETRY_S:
            order.append("pause")
            return None
        return await real_sleep(delay, *a, **kw)

    real_run = docker.run

    async def run(args: Any, *, timeout: float) -> Any:
        if sb.PID_PROBE in list(args):
            order.append("probe")
        return await real_run(args, timeout=timeout)

    monkeypatch.setattr(sb, "SETTLE_RETRY_S", 0.125)
    monkeypatch.setattr(sb.asyncio, "sleep", pause)
    monkeypatch.setattr(docker, "run", run)
    docker.probe_results = [first]
    with bound_run(ORG, thread=_thread()):
        handle = await broker.acquire_tool()
    assert handle.keepalive_pid == 7
    assert order == ["probe", "pause", "probe"], order
    assert len(_probes(docker)) == 2 and len(docker.runs()) == 1
    assert docker.removals() == []
    await broker.release_tool(handle)
    await broker.stop()


async def test_t6028_a_second_failed_probe_refuses_as_before(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 6028 item 3: one retry only. Two failed probes give the same
    refusal as before, and the broker removes the container of that start.
    No third probe runs. Mutation: raise ``SETTLE_TRIES`` -> red."""
    monkeypatch.setattr(sb, "SETTLE_RETRY_S", 0.0)
    assert sb.SETTLE_TRIES == 2
    docker.probe_results = [sb.DockerResult(0, "", "")] * 3
    with bound_run(ORG, thread=_thread()), pytest.raises(
        sb.SandboxUnavailable, match="did not settle after start",
    ):
        await broker.acquire_tool()
    assert len(_probes(docker)) == 2 and len(docker.runs()) == 1
    assert docker.removals() == ["cid-1"], "the container of the start is removed"
    assert len(docker.probe_results) == 1
    await broker.stop()


async def test_t6028_a_probe_that_timed_out_gets_no_second_probe(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 6028 item 3, review P3. A probe that timed out held the start
    gate for its whole timeout, so the broker refuses at once with no second
    probe and no pause. Mutation: drop the ``timed_out`` check -> red."""
    pauses: list[float] = []
    real_sleep = sb.asyncio.sleep

    async def pause(delay: float, *a: Any, **kw: Any) -> Any:
        if delay == sb.SETTLE_RETRY_S:
            pauses.append(delay)
            return None
        return await real_sleep(delay, *a, **kw)

    monkeypatch.setattr(sb, "SETTLE_RETRY_S", 0.125)
    monkeypatch.setattr(sb.asyncio, "sleep", pause)
    docker.probe_results = [sb.DockerResult(124, "", "", timed_out=True),
                            sb.DockerResult(0, "7\n", "")]
    with bound_run(ORG, thread=_thread()), pytest.raises(
        sb.SandboxUnavailable, match="did not settle after start",
    ):
        await broker.acquire_tool()
    assert len(_probes(docker)) == 1 and pauses == []
    assert docker.removals() == ["cid-1"]
    await broker.stop()


async def test_one_build_at_a_time_in_a_thread(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
) -> None:
    """Decision 1: the lock of (org, thread). Mutation: drop it -> red."""
    thread = _thread()
    with bound_run(ORG, thread=thread):
        first = await broker.acquire_tool()
        with pytest.raises(sb.SandboxBusy, match="already runs"):
            await broker.acquire_tool()
        await broker.release_tool(first)
        again = await broker.acquire_tool()
    assert again is first, "a free thread reuses its idle container"
    assert len(docker.runs()) == 1
    await broker.release_tool(again)
    await broker.stop()


async def test_the_two_tool_caps_hold(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision 1: ``user_tool_max_per_org`` and ``user_tool_max_total``, each
    1. A held build is never stopped. An idle one is. Mutation: drop either
    cap -> red."""
    s = tools_on["settings"]
    assert s.user_tool_max_per_org == 1 and s.user_tool_max_total == 1
    with bound_run(ORG, thread=_thread()):
        a = await broker.acquire_tool()
    with bound_run(ORG, thread=_thread()), pytest.raises(sb.SandboxBusy, match="share"):
        await broker.acquire_tool()
    monkeypatch.setattr(s, "user_tool_max_per_org", 2)
    with bound_run(ORG_B, thread=_thread()), pytest.raises(sb.SandboxBusy, match="maximum"):
        await broker.acquire_tool()
    await broker.release_tool(a)
    with bound_run(ORG_B, thread=_thread()):
        b = await broker.acquire_tool()
    assert a.removed and not b.removed, "the idle tools container of org A made room"
    await broker.release_tool(b)
    await broker.stop()


async def test_the_tools_mounts_do_not_overlap_projects(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
) -> None:
    """Done-when 23 (decision 2). The ``tools`` container mounts the two dirs
    of ``<tool-data>`` and nothing else. No source of it lies inside a source
    of ``projects_mounts`` of the same thread, nor the other way. ``end_run``
    removes ``<tool-data>`` and the run-data dir: the map holds a set of rels
    for one key. Mutation: mount the working dir, or keep one rel -> red."""
    thread = _thread()
    with bound_run(ORG, agent=sb.PROJECTS_AGENT, thread=thread):
        await broker.acquire()
        projects = sb.read_run_binding()
        handle = await broker.acquire_tool()
        tools = sb.read_tool_binding()
        await broker.release_tool(handle)
        p_run, t_run = docker.runs()
        t_mounts = mounts_of(t_run)
        assert t_mounts == [
            f"type=bind,source={tools.tool_data},target={sb.RUN_DATA_TARGET}",
            f"type=bind,source={tools.tool_data / 'outputs'},target={sb.OUTPUTS_TARGET}",
        ]
        t_sources = [tools.tool_data, tools.tool_data / "outputs"]
        p_sources = [
            sb.Path(m.split("source=", 1)[1].split(",", 1)[0]) for m in mounts_of(p_run)
        ]
        assert projects.run_data in p_sources
        for t in t_sources:
            for p in p_sources:
                assert not t.is_relative_to(p), (t, p)
                assert not p.is_relative_to(t), (p, t)
        assert broker._run_data[(projects.workspace, thread)] == {
            projects.run_data_rel, tools.tool_data_rel,
        }
        assert tools.tool_data.is_dir() and projects.run_data.is_dir()
        assert await sb.SandboxBroker.end_run(broker) is True
        await broker.settle()
    assert not tools.tool_data.exists(), "end_run left <tool-data>"
    assert not projects.run_data.exists()
    assert handle.stale
    await broker.stop()


async def test_the_quota_bounds_the_tool_data(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision 6 (audit): ``measure_workspace`` measures ``<tool-data>`` for a
    ``tools`` handle. Mutation: drop the tools branch -> red."""
    monkeypatch.setattr(tools_on["settings"], "sandbox_workspace_quota_mb", 1)
    with bound_run(ORG, thread=_thread()):
        handle = await broker.acquire_tool()
    (handle.binding.tool_data / "outputs" / "big.bin").write_bytes(b"x" * (2 * 1024 * 1024))
    await broker.measure_workspace(handle)
    assert broker.quota_exceeded(handle)
    assert not broker.writes_refused(handle.workspace), (
        "a full <tool-data> must not refuse the writes of the agent's own dir"
    )
    await broker.release_tool(handle)
    await broker.stop()


async def test_the_smoke_token_reaches_the_command_by_env_file_only(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
) -> None:
    """Done-when 20 (decision 4). The token never shows in the ``docker exec``
    argv. The env file is mode 0600 in a 0700 folder, holds the one line, and
    is gone after the command. Mutation: put the token in the argv, or keep
    the file -> red."""
    seen: dict[str, Any] = {}

    async def look(argv: list[str]) -> None:
        if sb.EXEC_WRAPPER in argv:
            path = sb.Path(flag_values(argv, "--env-file")[0])
            seen["path"] = path
            seen["mode"] = stat.S_IMODE(path.stat().st_mode)
            seen["dir_mode"] = stat.S_IMODE(path.parent.stat().st_mode)
            seen["text"] = path.read_text(encoding="utf-8")

    docker.on_stream = look
    with bound_run(ORG, thread=_thread()):
        handle = await broker.acquire_tool()
        await broker.exec(handle, "python3 main.py", 30,
                          env_file={"METORITE_API_TOKEN": TOKEN})
    (call,) = docker.command_execs()
    assert all(TOKEN not in part for part in call), "the token is in the argv"
    assert call.index("--env-file") < call.index(handle.name)
    assert seen["mode"] == 0o600 and seen["dir_mode"] == 0o700
    assert seen["text"] == f"METORITE_API_TOKEN={TOKEN}\n"
    assert not seen["path"].exists(), "the env file outlived the command"
    for bad in ({"PATH": "/x"}, {"METORITE_API_TOKEN": "a\nB=c"}, {}):
        with pytest.raises(sb.SandboxRefused):
            await broker.exec(handle, "true", 5, env_file=bad)
    await broker.release_tool(handle)
    await broker.stop()


async def test_a_refused_claim_leaves_no_orphan_container(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review P3-3. ``_make_tool_room`` stops the idle ``tools`` container of
    the org, and ``_make_room`` then refuses. The stopped container is still
    removed, so no container is left with no handle. Mutation: drop the
    removal on the refusal path -> red."""
    s = tools_on["settings"]
    monkeypatch.setattr(s, "sandbox_max_per_org", 1)
    monkeypatch.setattr(s, "sandbox_max_total", 1)
    with bound_run(ORG, thread=_thread()):
        idle = await broker.acquire_tool()
    await broker.release_tool(idle)
    monkeypatch.setattr(s, "sandbox_max_per_org", 2)
    monkeypatch.setattr(s, "sandbox_max_total", 2)
    with bound_run(ORG, agent="agent-x", thread=_thread()):
        busy = await broker.acquire()  # leased, so never a victim
    monkeypatch.setattr(s, "sandbox_max_per_org", 1)
    monkeypatch.setattr(s, "sandbox_max_total", 1)
    with bound_run(ORG, thread=_thread()), pytest.raises(sb.SandboxBusy):
        await broker.acquire_tool()
    await broker.settle()
    assert idle.removed
    assert idle.container_id in docker.removals(), "the dropped victim kept its container"
    assert not busy.removed
    await broker.stop()


async def test_a_failed_start_frees_the_thread(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
) -> None:
    """Decision 1: a failed start of ``acquire_tool`` frees the lock of (org,
    thread), so the next build of the thread starts. Mutation: keep the key
    on a failure -> red ("already runs")."""
    thread = _thread()
    docker.fail_run = True
    with bound_run(ORG, thread=thread), pytest.raises(sb.SandboxUnavailable):
        await broker.acquire_tool()
    docker.fail_run = False
    with bound_run(ORG, thread=thread):
        handle = await broker.acquire_tool()
    assert not handle.failed
    await broker.release_tool(handle)
    await broker.stop()


# ── SBX-6a: the off switch of an org (§12.7 decisions 1 and 4) ─────────────


async def test_acquire_tool_refuses_a_disabled_org(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Done-when 3. ``acquire_tool`` asks ``tools_enabled``, so an org in
    ``user_tool_disabled_orgs`` gets no container, and no docker call runs.
    Another org still builds. Mutation: ask the scope alone -> red."""
    s = tools_on["settings"]
    monkeypatch.setattr(s, "self_serve_signup_enabled", "")
    monkeypatch.setattr(s, "user_tool_disabled_orgs", ORG.upper())
    with bound_run(ORG, thread=_thread()), pytest.raises(sb.SandboxRefused, match="off"):
        await broker.acquire_tool()
    monkeypatch.setattr(s, "user_tool_disabled_orgs", "*")
    with bound_run(ORG_B, thread=_thread()), pytest.raises(sb.SandboxRefused, match="off"):
        await broker.acquire_tool()
    assert docker.calls == [], "a refused build calls no docker"
    monkeypatch.setattr(s, "user_tool_disabled_orgs", ORG)
    with bound_run(ORG_B, thread=_thread()):
        handle = await broker.acquire_tool()
    await broker.release_tool(handle)
    await broker.stop()


async def test_reap_drops_an_idle_tool_of_a_disabled_org(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Done-when 6. The reaper stops an idle ``tools`` container of a
    disabled org before its TTL. It keeps one with a lease and one whose lock
    is held, so a running step finishes. A ``code_task`` container of the
    same org stays. Mutation: drop the tools clause of ``reap_once`` -> red."""
    s = tools_on["settings"]
    monkeypatch.setattr(s, "self_serve_signup_enabled", "")
    monkeypatch.setattr(s, "user_tool_disabled_orgs", "")
    monkeypatch.setattr(s, "user_tool_max_per_org", 4)
    monkeypatch.setattr(s, "user_tool_max_total", 4)
    with bound_run(ORG, thread=_thread()):
        idle = await broker.acquire_tool()
    with bound_run(ORG, thread=_thread()):
        locked = await broker.acquire_tool()
    with bound_run(ORG, thread=_thread()):
        leased = await broker.acquire_tool()
    with bound_run(ORG, agent="agent-x", thread=_thread()):
        code = await broker.acquire()
    await broker.release_tool(idle)
    await broker.release_tool(locked)
    await broker.release(code)
    assert await broker.reap_once() == 0, "an enabled org keeps its idle containers"
    monkeypatch.setattr(s, "user_tool_disabled_orgs", ORG)
    async with locked.lock:
        assert await broker.reap_once() == 1
    await broker.settle()
    assert idle.removed and idle.container_id in docker.removals()
    assert not locked.removed, "a held lock keeps the container"
    assert not leased.removed, "a lease keeps the container"
    assert not code.removed, "the switch stops only the tools target"
    await broker.release_tool(leased)
    assert await broker.reap_once() == 2
    await broker.settle()
    assert locked.removed and leased.removed and not code.removed
    await broker.stop()


# ── SBX-15b1: the production guard of tools (§12.10 D6, F8) ────────────────


async def test_tools_production_guard(
    broker: sb.SandboxBroker, docker: FakeDocker, tools_on: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Done-when 5. Outside dev ``acquire_tool`` refuses the local backend and
    a remote ``runc`` backend, and admits a remote ``runsc`` backend. ``_start``
    checks the tools argv again. Dev keeps the local backend. Mutation: drop
    ``_tools_production_guard`` from ``acquire_tool`` -> red (the local start
    runs). Drop ``_check_tools_argv`` from ``_start`` -> red (the late check)."""
    s = tools_on["settings"]
    for acb_env in ("prod", "staging"):
        monkeypatch.setattr(s, "acb_env", acb_env)
        monkeypatch.setattr(s, "sandbox_backend", "docker")
        with bound_run(ORG, thread=_thread()):
            local = sb.read_tool_binding()
            with pytest.raises(sb.SandboxRefused, match="only on the remote sandbox box"):
                await broker.acquire_tool()
        assert not local.tool_data.exists(), "the early guard refuses before the preflight"
        monkeypatch.setattr(s, "sandbox_backend", "docker-remote")
        monkeypatch.setattr(s, "sandbox_docker_host", "ssh://sandbox@10.20.30.40:2222")
        monkeypatch.setattr(s, "sandbox_runtime", "runc")
        with bound_run(ORG, thread=_thread()), pytest.raises(
            sb.SandboxRefused, match="only on the remote sandbox box",
        ):
            await broker.acquire_tool()
    assert docker.calls == [], "a refused tools start calls no docker"
    # The early guard admits remote runsc. The guard reads only the settings.
    monkeypatch.setattr(s, "sandbox_runtime", "runsc")
    sb._tools_production_guard(s)
    # The late check refuses an argv that is local, runc or mounted.
    sb._check_tools_argv(s, ["run", "--runtime=runsc", "img"], remote=True)
    # A command argument that only looks like a flag is not a mount.
    sb._check_tools_argv(s, ["run", "--runtime=runsc", "img", "python", "-vv"], remote=True)
    for argv, remote in (
        (["run", "--runtime=runsc", "img"], False),
        (["run", "img"], True),
        (["run", "--runtime=runsc", "--mount", "type=bind,source=/x,target=/y"], True),
        (["run", "--runtime=runsc", "--mount=type=bind,source=/x,target=/y"], True),
        (["run", "--runtime=runsc", "-v", "/x:/y"], True),
        (["run", "--runtime=runsc", "--volume=/x:/y"], True),
    ):
        with pytest.raises(sb.SandboxRefused, match="only on the remote sandbox box"):
            sb._check_tools_argv(s, argv, remote=remote)
    # `_start` runs the late check: a local tools handle in production refuses
    # there even when the early guard was passed by.
    monkeypatch.setattr(s, "acb_env", "dev")
    monkeypatch.setattr(s, "sandbox_backend", "docker")
    monkeypatch.setattr(s, "sandbox_runtime", "runc")
    with bound_run(ORG, thread=_thread()):
        handle = await broker.acquire_tool()
    await broker.release_tool(handle)
    monkeypatch.setattr(s, "acb_env", "prod")
    with pytest.raises(sb.SandboxRefused, match="only on the remote sandbox box"):
        await broker._start(handle)
    assert len(docker.runs()) == 1, "the late check refused before docker run"
    monkeypatch.setattr(s, "acb_env", "dev")
    await broker.stop()


# ── SBX-15b2: the build on a second daemon (§12.10 done-when 15) ────────────


@pytest.fixture
def remote_build(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, coding_sandbox_image: str,  # noqa: F811
) -> Any:
    """The world of ``real_build`` on ``docker-remote``, at the daemon of
    ``SANDBOX_REMOTE_TEST_DOCKER_HOST`` (the default daemon by its explicit
    address when unset). The stub index and the proxy image are there too."""
    from tests.unit.test_sandbox_remote_backend import _test_host
    from tests.unit.test_user_tool_build import build_world

    with build_world(monkeypatch, tmp_path, coding_sandbox_image, host=_test_host()) as world:
        yield world


@pytest.mark.sandbox_docker
async def test_remote_tools_build_smoke_run_on_second_daemon(remote_build: Any) -> None:
    """Done-when 15 (§12.10 D3, D4). A tool build goes to the remote daemon
    through the step engine. pip installs through the remote proxy, which has
    no bind mount, from a stub index. The smoke test reaches a stub door and
    writes ``result.json``. While org A holds the box, org B gets
    ``SandboxBusy``. After A's run ends, the proxy stays up, and the admit
    lets org B start: it ignores the proxy. The runtime comes from
    ``SANDBOX_REMOTE_TEST_RUNTIME``."""
    from acb_skills.write_artifact import derive_artifact_context

    from tests.unit.test_user_tool_build import (
        _READ_TWO_PAGES,
        WHEEL_NAME,
        WHEEL_VERSION,
        _docker,
        _fixture_package,
        _proxy_lines,
        _stop,
        write_package,
    )

    real = remote_build
    kit = real.kit
    lock = f"{WHEEL_NAME}=={WHEEL_VERSION} --hash=sha256:{real.sha}\n"
    files = _fixture_package(_READ_TWO_PAGES, reads=["crm:read", "projects:read"], lock=lock)
    try:
        with bound_run(kit.ORG_A, member=kit.MEMBER, thread=str(uuid.uuid4())):
            derive_artifact_context(run_id=f"run-{uuid.uuid4().hex[:8]}")
            try:
                async with real.ute.start_build({"crm:read", "projects:read"}) as build:
                    write_package(build.tool_data / "pkg", files)
                    result = await build.run_smoke()
                    handle = build.handle
                    with bound_run(kit.ORG_B, member=kit.MEMBER, thread=str(uuid.uuid4())), \
                            pytest.raises(sb.SandboxBusy):
                        await real.broker.acquire_tool()
            finally:
                await real.broker.end_run()
        await real.broker.settle()
        gone = _docker("ps", "-aq", "--filter", f"label={sb.LABEL_START}={handle.start_id}",
                       host=real.host)
        proxy = _docker(
            "inspect", "--format", "{{json .Mounts}}|{{json .HostConfig.Tmpfs}}", real.proxy,
            host=real.host,
        )
        lines = _proxy_lines(real.proxy, real.host)
        with bound_run(kit.ORG_B, member=kit.MEMBER, thread=str(uuid.uuid4())):
            other = await real.broker.acquire_tool()
            await real.broker.release_tool(other)
            await real.broker.end_run()
        await real.broker.settle()
    finally:
        await _stop(real.broker, real.host)
    assert handle.remote
    assert proxy.returncode == 0, proxy.stderr
    mounts, tmpfs = proxy.stdout.strip().split("|", 1)
    assert json.loads(mounts) in ([], None), f"the remote proxy mounts nothing: {mounts}"
    assert sb.EGRESS_GRANTS_TARGET in json.loads(tmpfs)
    allowed = {(x["host"], x["decision"]) for x in lines}
    assert ("pypi-stub.test", "allow") in allowed, "pip did not reach the index through the proxy"
    assert other.org == kit.ORG_B and other.remote
    assert gone.returncode == 0 and gone.stdout.strip() == "", (
        "the remote tools container outlived its run"
    )
    # Last: the door half needs a route from the bridge of the daemon to the
    # door kit on this host. A host firewall that drops it fails only here.
    assert (sb.DOOR_HOST, "allow") in allowed
    assert result.passed, (result.outcome, result.error_class, result.output[-1500:])
    assert result.api_reads == 2 and result.refusals == 0

"""SBX-F21 — the runtime (SBX-8) and the ``docker-remote`` backend (SBX-15).

Spec ``project-docs/specs/agent_sandbox.md`` §4.3, §4.6, §11 (SBX-F21), §13,
and D227 gap B. The broker stays the one seam that runs ``docker``
(``maf_coding_engine.md`` §7.1, WS43-F1).

What breaks this fence:

- ``sandbox_runtime`` takes a value that is not ``runc`` or ``runsc``, or
  ``runsc`` does not reach ``docker run`` as ``--runtime=runsc``;
- the ``docker-remote`` backend binds a mount of this box, runs ``runc``
  outside dev, runs a target that needs a mount (``projects``,
  ``app_builder``), or falls back to the local daemon on a bad address;
- ``DOCKER_HOST`` of the remote daemon reaches a child that is not the
  broker's ``docker``, or a log line or an error holds more of the address
  than its scheme and host;
- the copy in sends a ``.git`` or a link. The copy out writes a link, a name
  with ``..`` or a ``.git``, writes past its caps, writes anything from an
  archive that did not end clean, deletes a host file that the copy in did
  not send, or runs after an aborted command;
- the sweep, the health probe and the end of a run do not reach the remote
  daemon, or a remote container outlives its run;
- (SBX-15b1, §12.10 D1, D2, D5, D6, D7) a remote ``tools`` copy carries the
  member's working dir, a name outside the fixed layout comes back, a log
  line of the copy holds a file name, the preflight measures the working dir
  in place of ``<tool-data>``, the tmpfs cannot hold a full ``site/`` or is
  not below ``sandbox_memory``, the tool caps disagree, an idle remote
  ``tools`` container is not reused, or the run token reaches an argv;
- (SBX-15b2, §12.10 D3, D4, fence SBX-F33) the admit skips a container that
  is not the one proxy, a remote ``code_task`` gets a grant, a grant opens
  when its push to the remote proxy fails, a revoke whose push fails leaves
  the proxy up, the remote proxy takes a bind mount, or a remote egress
  network that leaked is never removed.

The fair share of D227 is pinned in ``test_sandbox_broker_tenant.py`` and the
runtime flag in ``test_sandbox_broker_argv.py``. The Docker half at the end
runs the remote code path against a real daemon, through an explicit
``DOCKER_HOST``, and ``sandbox-docker.yml`` fails on its skip.
"""
from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import os
import subprocess
import sys
import tarfile
import uuid
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

import pytest
from orchestrator import sandbox_broker as sb

from tests.unit._sandbox_broker_fakes import (
    FakeDocker,
    bound_run,
    configure_env,
    flag_values,
    mounts_of,
    until,
)
from tests.unit.test_coding_sandbox_image import coding_sandbox_image  # noqa: F401

ORG = "11111111-2222-3333-4444-555555555555"
HOST = "ssh://sandbox@10.20.30.40:2222"
SHOWN = "ssh://10.20.30.40"
_REAL_PROCESS_IDS = sb._process_ids


# ── a fake daemon that holds the /workspace of each container ───────────────


def _tar(entries: Sequence[tuple[str, str, bytes | str]]) -> bytes:
    """A tar of ``(kind, name, data)``: kind is file, dir, symlink, hardlink or fifo."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for kind, name, data in entries:
            info = tarfile.TarInfo(name)
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif kind == "symlink":
                info.type, info.linkname = tarfile.SYMTYPE, str(data)
                tar.addfile(info)
            elif kind == "hardlink":
                info.type, info.linkname = tarfile.LNKTYPE, str(data)
                tar.addfile(info)
            elif kind == "fifo":
                info.type = tarfile.FIFOTYPE
                tar.addfile(info)
            else:
                raw = data if isinstance(data, bytes) else data.encode()
                info.size = len(raw)
                tar.addfile(info, io.BytesIO(raw))
    return buf.getvalue()


class RemoteFakeDocker(FakeDocker):
    """``FakeDocker`` with ``transfer``: it keeps each container's files."""

    def __init__(self) -> None:
        super().__init__()
        self.fs: dict[str, dict[str, bytes]] = {}
        self.pushed_names: list[list[str]] = []
        self.push_rc = 0
        self.pull_rc = 0
        self.pull_override: bytes | None = None
        #: container id -> its org label, as the daemon holds them.
        self.box: dict[str, str] = {}
        #: container id -> its start label.
        self.starts: dict[str, str] = {}
        #: org labels of containers that the broker's registry does not know.
        self.unknown_orgs: list[str] = []
        #: The next this-many ``rm -f`` calls fail, as a dropped ssh link does.
        self.fail_rm = 0

    async def run(self, args: Sequence[str], *, timeout: float) -> sb.DockerResult:
        argv = list(args)
        if argv[:1] == ["ps"] and "--format" in argv:
            self.calls.append(argv)
            if sb.LABEL_START in argv[-1]:
                lines = [f"{cid[:12]}|{self.starts.get(cid, '')}" for cid in self.box]
                return sb.DockerResult(0, "".join(f"{line}\n" for line in lines), "")
            orgs = [*self.box.values(), *self.unknown_orgs]
            return sb.DockerResult(0, "".join(f"{org}\n" for org in orgs), "")
        if argv[:2] == ["rm", "-f"] and self.fail_rm:
            self.calls.append(argv)
            self.fail_rm -= 1
            return sb.DockerResult(1, "", "error during connect: ssh: connection reset")
        result = await super().run(args, timeout=timeout)
        if argv[0] == "run" and result.rc == 0:
            labels = dict(v.split("=", 1) for v in flag_values(argv, "--label"))
            cid = result.stdout.strip()
            self.box[cid] = labels["metorite.org"]
            self.starts[cid] = labels["metorite.start"]
        if argv[:2] == ["rm", "-f"]:
            for cid in argv[2:]:
                for full in [c for c in self.box if c.startswith(cid)]:
                    self.box.pop(full, None)
                    self.starts.pop(full, None)
        return result

    async def transfer(
        self, args: Sequence[str], *, timeout: float,
        source: bytes | BinaryIO | None = None, sink: BinaryIO | None = None,
        limit: int = 0,
    ) -> sb.DockerResult:
        argv = list(args)
        self.calls.append(argv)
        name = argv[2] if argv[:2] == ["exec", "-i"] else argv[1]
        if sb.PUSH_SCRIPT in argv:
            raw = source if isinstance(source, bytes) else source.read()  # type: ignore[union-attr]
            files: dict[str, bytes] = {}
            names: list[str] = []
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
                for member in tar:
                    names.append(member.name)
                    if member.isreg():
                        files[member.name] = tar.extractfile(member).read()  # type: ignore[union-attr]
            self.pushed_names.append(names)
            if self.push_rc:
                return sb.DockerResult(self.push_rc, "", "tar: boom")
            self.fs[name] = files
            return sb.DockerResult(0, "", "")
        if sb.PULL_SCRIPT in argv:
            data = self.pull_override
            if data is None:
                data = _tar(
                    [("dir", ".", b"")]
                    + [("file", f"./{rel}", body) for rel, body in sorted(self.fs[name].items())]
                )
            if limit and len(data) > limit:
                return sb.DockerResult(-1, "", "over its limit")
            assert sink is not None
            sink.write(data)
            return sb.DockerResult(self.pull_rc, "", "")
        raise AssertionError(f"an unknown transfer: {argv}")

    def transfers(self) -> list[str]:
        out = []
        for call in self.calls:
            if sb.PUSH_SCRIPT in call:
                out.append("push")
            elif sb.PULL_SCRIPT in call:
                out.append("pull")
        return out


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    values = configure_env(monkeypatch, tmp_path)
    s = values["settings"]
    monkeypatch.setattr(s, "acb_env", "prod")
    monkeypatch.setattr(s, "sandbox_backend", "docker-remote")
    monkeypatch.setattr(s, "sandbox_docker_host", HOST)
    monkeypatch.setattr(s, "sandbox_runtime", "runsc")
    return values


@pytest.fixture
def docker() -> RemoteFakeDocker:
    return RemoteFakeDocker()


@pytest.fixture
def broker(docker: RemoteFakeDocker, env: dict[str, Any]) -> sb.SandboxBroker:
    return sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]


# ── the settings ────────────────────────────────────────────────────────────


def test_the_new_settings_default_to_the_behaviour_of_before() -> None:
    from acb_common.settings import Settings

    f = Settings.model_fields
    assert f["sandbox_runtime"].default == "runc"
    assert f["sandbox_backend"].default == "docker"
    assert f["sandbox_docker_host"].default == ""
    assert f["sandbox_remote_workspace_mb"].default == 512
    for name in ("sandbox_runtime", "sandbox_backend", "sandbox_docker_host"):
        assert f[name].annotation is str, f"{name} must be a plain str, so a bad value never stops the boot"


# ── SBX-8: the runtime ──────────────────────────────────────────────────────


@pytest.mark.parametrize("value", ["kata", "runc --privileged", "RUNSC;x", "io.containerd.runc.v2"])
async def test_an_unknown_runtime_refuses_before_any_docker_call(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch, value: str,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_runtime", value)
    with bound_run(ORG), pytest.raises(sb.SandboxRefused, match="runtime"):
        await broker.acquire()
    assert docker.calls == []


def test_build_run_argv_refuses_an_unknown_runtime(tmp_path: Path) -> None:
    binding = sb.RunBinding(org=ORG, agent="a", thread="t", instance="o:x", workspace=tmp_path)
    with pytest.raises(sb.SandboxRefused):
        sb.build_run_argv(
            binding=binding, mounts=[], uid=1000, gid=1000, image="sha256:" + "1" * 64,
            limits=sb.Limits("1", "1g", 256, 256), start_id="a" * 32, runtime="kata",
        )


# ── SBX-15: the remote start ────────────────────────────────────────────────


async def test_a_remote_start_mounts_nothing_and_runs_runsc(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    with bound_run(ORG) as ws:
        (ws / ".git").mkdir()  # the local backend would cover it with a bind mount
        handle = await broker.acquire()
    argv = docker.runs()[-1]
    assert mounts_of(argv) == [], "a remote daemon cannot see a path of this box"
    assert "--mount" not in argv and "-v" not in argv and "--volume" not in argv
    assert argv.count("--runtime=runsc") == 1
    tmpfs = flag_values(argv, "--tmpfs")
    assert tmpfs[0] == "/tmp:rw,nosuid,nodev,size=256m"
    assert tmpfs[1] == "/workspace:rw,nosuid,nodev,exec,size=512m,uid=1000,gid=1000,mode=0700"
    assert str(ws.resolve()) not in " ".join(argv)
    assert handle.remote
    for pair in (("--network", "none"), ("--cap-drop", "ALL"), ("--user", "1000:1000")):
        assert argv[argv.index(pair[0]) + 1] == pair[1]


async def test_production_refuses_runc_on_the_remote_backend(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_runtime", "runc")
    for acb_env in ("prod", "staging", ""):
        monkeypatch.setattr(env["settings"], "acb_env", acb_env)
        with bound_run(ORG), pytest.raises(sb.SandboxRefused, match="runsc"):
            await broker.acquire()
    assert docker.calls == []
    monkeypatch.setattr(env["settings"], "acb_env", "dev")
    with bound_run(ORG):
        await broker.acquire()
    assert "--runtime=runsc" not in docker.runs()[-1], "dev may test the backend under runc"


@pytest.mark.parametrize("agent,scope", [
    ("projects-assistant", "projects:*"),
    ("app-builder", "app_builder:*"),
])
async def test_a_target_that_needs_a_mount_refuses_on_the_remote_backend(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch, agent: str, scope: str,
) -> None:
    monkeypatch.setattr(env["settings"], "maf_coding_scope", f"code_task:*,{scope}")
    if agent == "app-builder":
        app = env["apps"] / "my-app"
        app.mkdir()
        ctx = bound_run(ORG, agent=agent, workspace=str(app), instance="")
    else:
        ctx = bound_run(ORG, agent=agent)
    with ctx, pytest.raises(sb.SandboxRefused, match="code_task"):
        await broker.acquire()
    assert docker.calls == []


def test_covers_is_false_for_projects_on_the_remote_backend(
    broker: sb.SandboxBroker, env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Else projects-assistant would lose its host tools for a run_command
    that always refuses."""
    monkeypatch.setattr(env["settings"], "maf_coding_scope", "projects:*")
    monkeypatch.setattr(broker, "healthy", lambda: True)
    assert broker.covers("projects-assistant", ORG) is False
    monkeypatch.setattr(env["settings"], "sandbox_backend", "docker")
    assert broker.covers("projects-assistant", ORG) is True


# ── SBX-15: the daemon address ──────────────────────────────────────────────


@pytest.mark.parametrize("value", [
    "",
    "unix:///var/run/docker.sock",
    "npipe:////./pipe/docker_engine",
    "ssh://",
    "http://10.0.0.1",
    "ssh://a b@10.0.0.1",
    "10.0.0.1",
])
async def test_a_bad_address_never_falls_back_to_the_local_daemon(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch, value: str,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_docker_host", value)
    with pytest.raises(sb.SandboxUnavailable):
        sb._daemon_names()
    with bound_run(ORG), pytest.raises(sb.SandboxUnavailable):
        await broker.acquire()
    assert docker.calls == []
    assert broker.healthy() is False


def test_a_local_socket_is_for_dev_only(env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_docker_host", "unix:///var/run/docker.sock")
    monkeypatch.setattr(env["settings"], "acb_env", "dev")
    assert sb._daemon_names() == {
        "DOCKER_HOST": "unix:///var/run/docker.sock", "DOCKER_CONTEXT": None,
        "DOCKER_TLS_VERIFY": None, "DOCKER_CERT_PATH": None,
    }


async def test_an_unknown_backend_fails_closed(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``e2b`` is SBX-10 and not built. A typo never reaches the local daemon."""
    for value in ("e2b", "docker remote", "remote"):
        monkeypatch.setattr(env["settings"], "sandbox_backend", value)
        with bound_run(ORG), pytest.raises(sb.SandboxUnavailable, match="backend"):
            await broker.acquire()
        assert broker.healthy() is False
    assert docker.calls == []


class _Proc:
    def __init__(self, stderr: bytes = b"") -> None:
        self.returncode = 0
        self._stderr = stderr
        self.stdin = None
        self.stdout = None
        self.stderr = None

    async def communicate(self, stdin: bytes | None = None) -> tuple[bytes, bytes]:
        return b"", self._stderr

    async def wait(self) -> int:
        return 0


def _record_spawns(monkeypatch: pytest.MonkeyPatch, stderr: bytes = b"") -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []

    async def fake_exec(*args: Any, **kw: Any) -> _Proc:
        seen.append({"argv": list(args), "env": kw.get("env")})
        return _Proc(stderr)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    return seen


async def test_only_the_docker_child_gets_the_remote_host(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from acb_common.child_env import child_env, copilot_env, docker_env

    monkeypatch.setenv("DOCKER_CONTEXT", "desktop-linux")
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    seen = _record_spawns(monkeypatch)
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    await cli.run(["ps"], timeout=5)
    child = seen[0]["env"]
    assert child["DOCKER_HOST"] == HOST
    assert "DOCKER_CONTEXT" not in child, "a context of this box must not win"
    for other in (child_env(), copilot_env(), docker_env()):
        assert HOST not in other.values()
        assert other.get("DOCKER_HOST") != HOST
    monkeypatch.setattr(env["settings"], "sandbox_backend", "docker")
    await cli.run(["ps"], timeout=5)
    assert "DOCKER_HOST" not in seen[1]["env"], "the local backend keeps the env of before"


def test_docker_env_takes_only_the_daemon_names() -> None:
    from acb_common.child_env import docker_env

    with pytest.raises(TypeError):
        docker_env(extra={"GH_TOKEN": "x"})
    with pytest.raises(TypeError):
        docker_env(extra=os.environ)  # type: ignore[arg-type]
    assert docker_env(extra={"DOCKER_HOST": "ssh://h"})["DOCKER_HOST"] == "ssh://h"


async def test_the_sweep_and_the_probe_reach_the_remote_daemon(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _record_spawns(monkeypatch)
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    broker = sb.SandboxBroker(docker=cli)
    await broker.sweep()
    await broker.probe_docker()
    assert seen[0]["argv"][1:] == ["ps", "-aq", "--filter", "label=metorite.sandbox=1"]
    # SBX-15b2 (§12.10 D4): the remote sweep reads the egress networks too.
    assert seen[1]["argv"][1:] == ["network", "ls", "-q", "--filter", "label=metorite.egress=1"]
    assert seen[2]["argv"][1:3] == ["version", "--format"]
    assert all(call["env"]["DOCKER_HOST"] == HOST for call in seen)


async def test_a_bad_address_never_breaks_the_startup_sweep(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _record_spawns(monkeypatch)
    monkeypatch.setattr(env["settings"], "sandbox_docker_host", "")
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    broker = sb.SandboxBroker(docker=cli)
    await broker.startup()
    assert seen == [], "no docker process may start with no remote address"


# ── SBX-15: the address never leaves in full ────────────────────────────────


def test_the_address_shows_its_scheme_and_host_only() -> None:
    assert sb.redact_docker_host(HOST) == SHOWN
    assert sb.redact_docker_host("tcp://[fd00::5]:2376") == "tcp://fd00::5"
    assert sb.redact_docker_host("unix:///var/run/docker.sock") == "unix://local"


async def test_docker_stderr_loses_the_user_of_the_address(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    _record_spawns(monkeypatch, stderr=f"error during connect: {HOST}: sandbox@10.20.30.40: "
                   "Permission denied (publickey).".encode())
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    result = await cli.run(["ps"], timeout=5)
    assert "sandbox@" not in result.stderr
    assert HOST not in result.stderr and ":2222" not in result.stderr
    assert SHOWN in result.stderr


def test_the_startup_line_names_the_backend_and_the_short_address(
    broker: sb.SandboxBroker,
) -> None:
    assert broker._backend_fields() == {"backend": "docker-remote", "docker_host": SHOWN}


# ── SBX-15: the copy in and the copy out ────────────────────────────────────


async def test_a_command_sees_the_files_and_its_changes_come_back(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    with bound_run(ORG) as ws:
        (ws / "agent-data" / "scripts").mkdir(parents=True)
        (ws / "agent-data" / "scripts" / "r.py").write_bytes(b"print(1)\n")
        (ws / "agent-data" / "old.txt").write_bytes(b"old\n")
        (ws / "inputs").mkdir()
        (ws / "inputs" / "data.csv").write_bytes(b"a,b\n")
        (ws / ".git").mkdir()
        (ws / ".git" / "config").write_bytes(b"url = https://x-token:secret@h\n")
        handle = await broker.acquire()

        async def command(argv: list[str]) -> None:
            files = docker.fs[handle.name]
            assert files["agent-data/scripts/r.py"] == b"print(1)\n"
            files["agent-data/scripts/r.py"] = b"print(2)\n"
            files["outputs/chart.txt"] = b"chart\n"
            del files["agent-data/old.txt"]

        docker.on_stream = command
        result = await broker.exec(handle, "python3 agent-data/scripts/r.py", 10)
        assert result.message == ""
        assert docker.transfers() == ["push", "pull"]
        assert not any(".git" in n for n in docker.pushed_names[-1]), "the root .git has no cover here"
        assert (ws / "agent-data" / "scripts" / "r.py").read_bytes() == b"print(2)\n"
        assert (ws / "outputs" / "chart.txt").read_bytes() == b"chart\n"
        assert not (ws / "agent-data" / "old.txt").exists()
        assert (ws / "inputs" / "data.csv").read_bytes() == b"a,b\n"
        assert b"secret" in (ws / ".git" / "config").read_bytes(), "the copy out never touches .git"


async def test_the_copy_in_comes_before_the_command_and_the_copy_out_after(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    with bound_run(ORG):
        handle = await broker.acquire()
        await broker.exec(handle, "true", 5)
    order = [
        "push" if sb.PUSH_SCRIPT in c else "pull" if sb.PULL_SCRIPT in c
        else "command" if sb.EXEC_WRAPPER in c else "sweep" if sb.KILL_SWEEP in c else c[0]
        for c in docker.calls
    ]
    assert order[-4:] == ["push", "command", "sweep", "pull"]


async def test_an_unchanged_file_keeps_its_mtime(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """``sweep_changed_files`` reads mtimes, so a copy out rewrites only a change."""
    with bound_run(ORG) as ws:
        (ws / "outputs").mkdir()
        keep = ws / "outputs" / "keep.txt"
        keep.write_bytes(b"same\n")
        os.utime(keep, (1_000_000, 1_000_000))
        handle = await broker.acquire()
        await broker.exec(handle, "true", 5)
    assert keep.stat().st_mtime == 1_000_000


async def test_the_copy_out_takes_regular_files_with_clean_names_only(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
) -> None:
    with bound_run(ORG) as ws:
        handle = await broker.acquire()
        docker.pull_override = _tar([
            ("dir", ".", b""),
            ("file", "./outputs/good.txt", "good"),
            ("symlink", "./outputs/link", "/etc/passwd"),
            ("hardlink", "./outputs/hard", "./outputs/good.txt"),
            ("fifo", "./outputs/pipe", b""),
            ("file", "../escape.txt", "x"),
            ("file", "./a/../../escape2.txt", "x"),
            ("file", "/abs.txt", "x"),
            ("file", "./.git/config", "planted"),
            ("file", "./sub/.git/hooks/pre-commit", "planted"),
            ("file", "./back\\slash.txt", "x"),
        ])
        result = await broker.exec(handle, "true", 5)
    assert result.message == ""
    assert (ws / "outputs" / "good.txt").read_bytes() == b"good"
    for name in ("link", "hard", "pipe"):
        assert not (ws / "outputs" / name).exists(), name
    assert not (ws.parent / "escape.txt").exists()
    assert not (ws.parent / "escape2.txt").exists()
    assert not (ws / "abs.txt").exists()
    assert not (ws / ".git").exists() and not (ws / "sub").exists()
    assert not (ws / "back\\slash.txt").exists()


@pytest.mark.parametrize("fault", ["rc", "short", "over"])
async def test_a_copy_out_that_did_not_end_clean_writes_and_deletes_nothing(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    with bound_run(ORG) as ws:
        (ws / "agent-data").mkdir()
        (ws / "agent-data" / "keep.txt").write_bytes(b"keep\n")
        handle = await broker.acquire()
        whole = _tar([("file", "./outputs/new.txt", "new")])
        if fault == "rc":
            docker.pull_rc = 2
            docker.pull_override = whole
        elif fault == "short":
            docker.pull_override = whole[:700]
        else:
            monkeypatch.setattr(env["settings"], "sandbox_remote_workspace_mb", 1)
            docker.pull_override = _tar([("file", "./outputs/big.bin", b"x" * (2 * 1024 * 1024))])
        result = await broker.exec(handle, "true", 5)
    assert result.message == sb.REMOTE_COPY_FAILED
    assert (ws / "agent-data" / "keep.txt").read_bytes() == b"keep\n", "a pushed file stayed"
    assert not (ws / "outputs").exists()


async def test_the_copy_out_deletes_only_what_the_copy_in_sent(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "a").mkdir(parents=True)
    for name in ("sent.txt", "kept.txt", "new-on-host.txt"):
        (ws / "a" / name).write_bytes(name.encode())
    archive = io.BytesIO(_tar([("file", "./a/kept.txt", "kept.txt")]))
    done = sb.apply_pull_archive(
        ws, archive, pushed=frozenset({"a/sent.txt", "a/kept.txt"}),
        max_bytes=1 << 20, max_entries=100,
    )
    assert done.deleted == 1
    assert not (ws / "a" / "sent.txt").exists()
    assert (ws / "a" / "new-on-host.txt").exists(), "a file the copy in never sent stays"


def test_a_type_swap_never_deletes_what_the_copy_in_did_not_send(tmp_path: Path) -> None:
    """The container turns a file into a dir, or a dir into a file. The host
    gives up only an entry that the copy in sent."""
    ws = tmp_path / "ws"
    (ws / "dir-on-host").mkdir(parents=True)
    (ws / "dir-on-host" / "kept.txt").write_bytes(b"kept")
    (ws / "file-on-host").write_bytes(b"not sent")
    (ws / "sent-file").write_bytes(b"sent")
    archive = io.BytesIO(_tar([
        ("file", "./dir-on-host", "now a file"),
        ("dir", "./file-on-host", b""),
        ("file", "./file-on-host/x", "x"),
        ("dir", "./sent-file", b""),
        ("file", "./sent-file/y", "y"),
    ]))
    done = sb.apply_pull_archive(
        ws, archive, pushed=frozenset({"sent-file"}), max_bytes=1 << 20, max_entries=100,
    )
    assert (ws / "dir-on-host" / "kept.txt").read_bytes() == b"kept"
    assert (ws / "file-on-host").read_bytes() == b"not sent"
    assert (ws / "sent-file" / "y").read_bytes() == b"y", "a sent file may become a dir"
    assert done.skipped >= 3


async def test_two_acquires_at_once_on_one_remote_thread_share_one_start(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """The handle is remote from its claim, so a second acquire joins it."""
    gate = asyncio.Event()
    docker.block_run = gate
    with bound_run(ORG, thread="t-twice"):
        first = asyncio.create_task(broker.acquire())
        await until(lambda: docker.runs(), "docker run must be in flight")
        second = asyncio.create_task(broker.acquire())
        await asyncio.sleep(0.05)
        gate.set()
        a, b = await asyncio.gather(first, second)
    assert a is b
    assert len(docker.runs()) == 1


async def test_an_aborted_command_keeps_no_change_of_the_container(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """A Stop cuts the command short. The copy out does not run, so a
    half-written output never lands on the host. The next command copies
    the host dir in again."""
    gate = asyncio.Event()

    async def hang(argv: list[str]) -> None:
        await gate.wait()

    with bound_run(ORG) as ws:
        handle = await broker.acquire()
        docker.on_stream = hang
        task = asyncio.create_task(broker.exec(handle, "sleep 100", 60))
        await until(lambda: docker.command_execs(), "the command must be in flight")
        docker.fs[handle.name]["outputs/half.txt"] = b"half"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await broker.settle()
    assert docker.transfers() == ["push"]
    assert not (ws / "outputs" / "half.txt").exists()


async def test_a_working_dir_over_the_remote_size_refuses_before_a_start(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_remote_workspace_mb", 1)
    with bound_run(ORG) as ws:
        (ws / "big.bin").write_bytes(b"x" * (1024 * 1024 + 1))
        with pytest.raises(sb.SandboxRefused, match="MB"):
            await broker.acquire()
    assert docker.runs() == []


async def test_a_failed_copy_in_runs_no_command(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    with bound_run(ORG):
        handle = await broker.acquire()
        docker.push_rc = 2
        with pytest.raises(sb.SandboxUnavailable, match="copied into"):
            await broker.exec(handle, "true", 5)
    assert docker.command_execs() == []


# ── review P1: a name that cannot come back is never sent and never deleted ─


def test_a_name_that_cannot_come_back_is_not_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A name with a byte that is not UTF-8 (a surrogate in Python) is not
    sent, and the model hears which names stayed behind. Any OS."""
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "ok.txt").write_bytes(b"ok")
    bad = "lat\udce9.txt"

    def walk(top: Any, followlinks: bool = False) -> Any:
        yield str(ws), [], ["ok.txt", bad]

    monkeypatch.setattr(sb.os, "walk", walk)
    tree = sb._host_tree(ws, max_entries=100)
    assert tree.files == ["ok.txt"]
    assert tree.unsent == [bad]
    note = sb.unsent_note(tree.unsent)
    assert "lat\\xe9.txt" in note and note.startswith("1 name(s)")


def test_the_copy_out_never_deletes_a_name_it_cannot_read_back(tmp_path: Path) -> None:
    """The second guard. ``a\\b`` reads as ``a/b`` through the safe opener,
    so a delete of ``a\\b`` would remove the real ``a/b``."""
    ws = tmp_path / "ws"
    (ws / "a").mkdir(parents=True)
    (ws / "a" / "b").write_bytes(b"real")
    archive = io.BytesIO(_tar([("dir", ".", b"")]))
    done = sb.apply_pull_archive(
        ws, archive, pushed=frozenset({"a\\b", "lat\udce9.txt"}),
        max_bytes=1 << 20, max_entries=100,
    )
    assert (ws / "a" / "b").read_bytes() == b"real"
    assert done.deleted == 0 and done.skipped == 2


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot name a file with a backslash or a non-UTF-8 byte")
async def test_a_round_trip_keeps_each_file_that_the_container_never_touched(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """The reviewer's case on a real file system: ``lat\\xe9.txt``, and
    ``a\\b`` beside a real ``a/b``. Nothing of them is sent or deleted."""
    with bound_run(ORG, thread="t-names") as ws:
        (ws / "a").mkdir()
        (ws / "a" / "b").write_bytes(b"real")
        (ws / "a\\b").write_bytes(b"backslash")
        latin = ws / os.fsdecode(b"lat\xe9.txt")
        latin.write_bytes(b"latin")
        handle = await broker.acquire()
        result = await broker.exec(handle, "true", 5)
    assert (ws / "a" / "b").read_bytes() == b"real"
    assert (ws / "a\\b").read_bytes() == b"backslash"
    assert latin.read_bytes() == b"latin"
    assert not any("\\" in n or "lat" in n for n in docker.pushed_names[-1])
    assert "2 name(s)" in result.message and "a\\b" in result.message


# ── review P2: the copy out streams each file ───────────────────────────────


async def test_the_copy_out_streams_each_file_and_never_holds_it_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file larger than one chunk comes back whole, through
    ``replace_stream``, and never through the in-memory ``replace_bytes``."""
    from acb_skills import safe_open

    def whole(*_a: Any, **_k: Any) -> None:
        raise AssertionError("the copy out held a file in memory whole")

    monkeypatch.setattr(safe_open, "replace_bytes", whole)
    reads: list[int] = []
    original = tarfile.ExFileObject.read

    def counted(self: Any, size: int = -1) -> bytes:
        reads.append(size)
        return original(self, size)

    monkeypatch.setattr(tarfile.ExFileObject, "read", counted)
    ws = tmp_path / "ws"
    ws.mkdir()
    body = os.urandom(3 * sb._READ_CHUNK + 17)
    archive = io.BytesIO(_tar([("file", "./outputs/big.bin", body)]))
    done = sb.apply_pull_archive(
        ws, archive, pushed=frozenset(), max_bytes=1 << 22, max_entries=10,
    )
    assert (ws / "outputs" / "big.bin").read_bytes() == body
    assert done.written == 1
    assert reads and all(0 < size <= sb._READ_CHUNK for size in reads), reads


# ── review P2: an address outside dev ───────────────────────────────────────


@pytest.mark.parametrize("value", [
    "ssh://sandbox@127.0.0.1",
    "ssh://sandbox@localhost",
    "ssh://sandbox@[::1]",
    "ssh://sandbox@0.0.0.0",
    "ssh://sandbox@[::ffff:127.0.0.1]",
    "tcp://127.9.9.9:2376",
])
def test_a_loopback_daemon_refuses_outside_dev(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_docker_cert_path", str(tmp_path))
    monkeypatch.setattr(env["settings"], "sandbox_docker_host", value)
    with pytest.raises(sb.SandboxUnavailable, match="this box"):
        sb._daemon_names()
    monkeypatch.setattr(env["settings"], "acb_env", "dev")
    assert sb._daemon_names()["DOCKER_HOST"] == value, "dev may test against itself"


def test_tcp_outside_dev_needs_tls_with_a_client_certificate(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    s = env["settings"]
    monkeypatch.setattr(s, "sandbox_docker_host", "tcp://10.20.30.40:2376")
    for missing in ("", str(tmp_path / "no-such-dir")):
        monkeypatch.setattr(s, "sandbox_docker_cert_path", missing)
        with pytest.raises(sb.SandboxUnavailable, match="certificate"):
            sb._daemon_names()
    monkeypatch.setattr(s, "sandbox_docker_cert_path", str(tmp_path))
    names = sb._daemon_names()
    assert names["DOCKER_TLS_VERIFY"] == "1"
    assert names["DOCKER_CERT_PATH"] == str(tmp_path)
    monkeypatch.setattr(s, "sandbox_docker_host", HOST)
    names = sb._daemon_names()
    assert names["DOCKER_TLS_VERIFY"] is None and names["DOCKER_CERT_PATH"] is None


async def test_the_docker_child_of_a_tcp_daemon_gets_the_tls_names(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    s = env["settings"]
    monkeypatch.setattr(s, "sandbox_docker_host", "tcp://10.20.30.40:2376")
    monkeypatch.setattr(s, "sandbox_docker_cert_path", str(tmp_path))
    monkeypatch.setenv("DOCKER_TLS_VERIFY", "")
    seen = _record_spawns(monkeypatch)
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    await cli.run(["ps"], timeout=5)
    child = seen[0]["env"]
    assert child["DOCKER_TLS_VERIFY"] == "1" and child["DOCKER_CERT_PATH"] == str(tmp_path)
    monkeypatch.setattr(s, "sandbox_docker_host", HOST)
    monkeypatch.setenv("DOCKER_TLS_VERIFY", "1")
    monkeypatch.setenv("DOCKER_CERT_PATH", "/etc/docker/certs")
    await cli.run(["ps"], timeout=5)
    child = seen[1]["env"]
    assert "DOCKER_TLS_VERIFY" not in child and "DOCKER_CERT_PATH" not in child


async def test_the_ssh_command_line_loses_its_user_and_port(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real shape of a docker CLI ssh error (review P3)."""
    _record_spawns(monkeypatch, stderr=(
        b"error during connect: Get \"http://docker.example.com/v1.47/containers/json\": "
        b"command [ssh -o ConnectTimeout=30 -T -l sandbox -p 2222 -- 10.20.30.40 docker "
        b"system dial-stdio] has exited with exit status 255"
    ))
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    result = await cli.run(["ps"], timeout=5)
    assert "sandbox" not in result.stderr
    assert "2222" not in result.stderr
    assert "-l (user)" in result.stderr and "-p (port)" in result.stderr


def test_a_bare_port_number_elsewhere_stays(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review round 2, P3: with port 22, a time such as 12:22:01 keeps its
    digits. Only the port of the host token and of ``-p`` goes."""
    monkeypatch.setattr(env["settings"], "sandbox_docker_host", "ssh://sandbox@10.20.30.40:22")
    text = "12:22:01 ssh -l sandbox -p 22 -- 10.20.30.40:22 failed at line 7:22"
    out = sb._scrub(text)
    assert out == "12:22:01 ssh -l (user) -p (port) -- 10.20.30.40 failed at line 7:22"


# ── review P2: a failed remote removal never locks the box ──────────────────


async def test_a_failed_removal_is_reaped_and_frees_the_box(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """The ssh link drops during the ``rm -f`` of org A's container. The
    reaper removes the orphan, and org B then starts."""
    org_b = "22222222-0000-0000-0000-000000000002"
    with bound_run(ORG, thread="t-orphan"):
        handle = await broker.acquire()
        await broker.release(handle)
        docker.fail_rm = 1
        assert await broker.end_run() is True
        await broker.settle()
    assert set(docker.box.values()) == {ORG}, "the failed removal left the container"
    assert broker._remote_orphans
    with bound_run(org_b, thread="t-b"), pytest.raises(sb.SandboxBusy):
        await broker.acquire()
    await broker.reap_once()
    assert docker.box == {} and not broker._remote_orphans
    with bound_run(org_b, thread="t-b"):
        b = await broker.acquire()
    assert b.org == org_b
    await broker.stop()


async def test_a_reaper_tick_removes_only_the_recorded_orphans(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """Review round 2, P2. A daemon that another deployment shares holds a
    labelled container that no registry here knows. A tick never removes it:
    only the ids that a failed removal recorded go. The startup sweep stays
    the one full scan."""
    with bound_run(ORG, thread="t-live"):
        handle = await broker.acquire()
    docker.box["cid-other-deployment"] = ORG
    docker.starts["cid-other-deployment"] = "f" * 32
    calls = len(docker.calls)
    await broker.reap_once()
    assert "cid-other-deployment" in docker.box
    assert handle.container_id in docker.box
    assert docker.calls[calls:] == [], "a tick with no orphan sends no docker call"
    broker._remote_orphans.add("cid-gone")
    await broker.reap_once()
    assert ["rm", "-f", "cid-gone"] in docker.calls[calls:]
    assert "cid-other-deployment" in docker.box and not broker._remote_orphans
    await broker.stop()


# ── SBX-15: one org per remote box ──────────────────────────────────────────


async def test_the_admit_reads_the_daemon_labels(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_remote_org_admit`` is the one check that every start path calls."""
    await broker._remote_org_admit(ORG)
    docker.unknown_orgs = [ORG]
    await broker._remote_org_admit(ORG)
    docker.unknown_orgs = ["22222222-0000-0000-0000-000000000002"]
    with pytest.raises(sb.SandboxBusy, match="one organization") as caught:
        await broker._remote_org_admit(ORG)
    assert "22222222" not in str(caught.value), "the answer names no other org"
    docker.unknown_orgs = [""]  # a sandbox container with no org label
    with pytest.raises(sb.SandboxBusy):
        await broker._remote_org_admit(ORG)
    calls = len(docker.calls)
    monkeypatch.setattr(env["settings"], "sandbox_backend", "docker")
    await broker._remote_org_admit(ORG)
    assert len(docker.calls) == calls, "the local backend reads nothing"


async def test_a_failed_read_of_the_box_refuses_the_start(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken(args: Sequence[str], *, timeout: float) -> sb.DockerResult:
        docker.calls.append(list(args))
        if args[0] == "ps" and "--format" in args:
            return sb.DockerResult(1, "", "Cannot connect to the Docker daemon")
        return await RemoteFakeDocker.run(docker, args, timeout=timeout)

    monkeypatch.setattr(docker, "run", broken)
    with bound_run(ORG), pytest.raises(sb.SandboxUnavailable, match="could not read"):
        await broker.acquire()
    assert docker.runs() == []


def _call_name(func: Any) -> str:
    import ast

    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _is_run(call: Any) -> bool:
    """A call that runs a container: ``_run_container``, or a docker call
    whose argv is ``["run", ...]`` or ``build_run_argv(...)``."""
    import ast

    name = _call_name(call.func)
    if name == "_run_container":
        return True
    if name in {"run", "stream", "transfer", "collect"} and call.args:
        first = call.args[0]
        if isinstance(first, ast.List | ast.Tuple) and first.elts:
            head = first.elts[0]
            return isinstance(head, ast.Constant) and head.value == "run"
        if isinstance(first, ast.Call):
            return _call_name(first.func) == "build_run_argv"
    return False


def starts_without_admit(source: str) -> tuple[list[str], list[str]]:
    """``(starters, offenders)`` of *source*.

    A starter is a function that runs a container or builds its argv. It is
    an offender unless EACH of its runs lies in the body of one
    ``async with self._start_gate(...)`` whose same body awaits
    ``_remote_org_admit`` (review round 2, P3). SBX-15c: that await is a
    statement of its own in the gate body, and the run lies in a LATER
    statement of the same body. An admit after the run, or an admit inside an
    ``if``, does not count. A starter that builds an argv and runs nothing is
    an offender too.
    """
    import ast

    starters: list[str] = []
    offenders: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef):
            continue
        calls = [c for c in ast.walk(node) if isinstance(c, ast.Call)]
        runs = [c for c in calls if _is_run(c)]
        builds = [c for c in calls if _call_name(c.func) == "build_run_argv"]
        if not runs and not builds:
            continue
        starters.append(node.name)
        gated: set[int] = set()
        for item in ast.walk(node):
            if not isinstance(item, ast.AsyncWith) or not any(
                isinstance(w.context_expr, ast.Call)
                and _call_name(w.context_expr.func) == "_start_gate"
                for w in item.items
            ):
                continue
            first_admit = next(
                (
                    i for i, stmt in enumerate(item.body)
                    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Await)
                    and isinstance(stmt.value.value, ast.Call)
                    and _call_name(stmt.value.value.func) == "_remote_org_admit"
                ),
                None,
            )
            if first_admit is None:
                continue
            after = [
                c for b in item.body[first_admit + 1:] for c in ast.walk(b)
                if isinstance(c, ast.Call)
            ]
            gated |= {id(c) for c in after if _is_run(c)}
        if not runs or any(id(r) not in gated for r in runs):
            offenders.append(node.name)
    return starters, offenders


def test_every_start_in_the_broker_passes_the_admit_under_the_gate() -> None:
    """Each start path awaits ``_remote_org_admit`` and runs the container
    in the body of ONE start gate, ``_start`` and SBX-18's ``_compute_start``
    too.

    The gate holds the admit and ``docker run`` together (review P2), so two
    starts of two orgs never both pass the admit.
    """
    import inspect

    starters, offenders = starts_without_admit(inspect.getsource(sb))
    assert {"_start", "_compute_start"} <= set(starters), (
        f"the detector cannot see the start paths it guards: {starters}"
    )
    assert offenders == [], f"these start a container with no gated admit: {offenders}"


def test_the_admit_detector_sees_each_shape_of_a_start() -> None:
    bad = [
        "async def a(self):\n    await self._docker.run(build_run_argv(binding=b))\n",
        "async def b(self):\n    await self._docker.run(['run', '-d', 'img'], timeout=1)\n",
        "async def c(self, h, argv):\n    await self._remote_org_admit(h.org)\n"
        "    await self._run_container(h, argv)\n",
        "async def d(self, h, argv):\n    async with self._start_gate(True):\n"
        "        pass\n    await self._remote_org_admit(h.org)\n"
        "    await self._run_container(h, argv)\n",
        # The admit under the gate, the run after it.
        "async def g(self, h, argv):\n    async with self._start_gate(True):\n"
        "        await self._remote_org_admit(h.org)\n"
        "    await self._run_container(h, argv)\n",
        # The admit and the run in two different gates.
        "async def h(self, h, argv):\n    async with self._start_gate(True):\n"
        "        await self._remote_org_admit(h.org)\n"
        "    async with self._start_gate(True):\n"
        "        await self._run_container(h, argv)\n",
        # The getattr form of SBX-18 before the merge: no call name to match.
        "async def i(self, h, argv):\n    async with self._start_gate(True):\n"
        "        await getattr(self, '_remote_org_admit')(h.org)\n"
        "        await self._run_container(h, argv)\n",
        # An argv that is built and never run under a gate.
        "def j(b):\n    return build_run_argv(binding=b)\n",
        # SBX-15c: the run before the admit, in one gate.
        "async def k(self, h, argv):\n    async with self._start_gate(True):\n"
        "        await self._run_container(h, argv)\n"
        "        await self._remote_org_admit(h.org)\n",
        # SBX-15c: the admit and the run in one statement.
        "async def m(self, h, argv):\n    async with self._start_gate(True):\n"
        "        await asyncio.gather(self._remote_org_admit(h.org), self._run_container(h, argv))\n",
        # SBX-15c: an admit that only an `if` runs.
        "async def n(self, h, argv, x):\n    async with self._start_gate(True):\n"
        "        if x:\n            await self._remote_org_admit(h.org)\n"
        "        await self._run_container(h, argv)\n",
        # SBX-15c: an admit that is not awaited.
        "async def p(self, h, argv):\n    async with self._start_gate(True):\n"
        "        self._remote_org_admit(h.org)\n"
        "        await self._run_container(h, argv)\n",
    ]
    for source in bad:
        assert starts_without_admit(source)[1], source
    good = (
        "async def e(self, h, argv):\n    async with self._start_gate(True):\n"
        "        await self._remote_org_admit(h.org)\n"
        "        await self._run_container(h, argv)\n"
    )
    assert starts_without_admit(good) == (["e"], [])
    ps_only = "async def f(self):\n    await self._docker.run(['ps'])\n"
    assert starts_without_admit(ps_only) == ([], [])


async def test_two_starts_of_two_orgs_never_both_pass_the_admit(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """Review P2. Two start paths that no registry joins (as a second target
    would be) still meet the gate: the second admit reads the daemon after
    the first ``docker run`` returned, and is busy."""
    org_b = "22222222-0000-0000-0000-000000000002"
    with bound_run(ORG, thread="t-a"):
        binding_a = sb.read_run_binding()
    with bound_run(org_b, thread="t-b"):
        binding_b = sb.read_run_binding()
    handle_a = sb.SandboxHandle(binding=binding_a, lock=asyncio.Lock())
    handle_b = sb.SandboxHandle(binding=binding_b, lock=asyncio.Lock())
    gate = asyncio.Event()
    docker.block_run = gate
    first = asyncio.create_task(broker._start(handle_a))
    await until(lambda: docker.runs(), "the first docker run must be in flight")
    second = asyncio.create_task(broker._start(handle_b))
    await asyncio.sleep(0.05)
    assert len(docker.runs()) == 1, "the second start must wait on the gate"
    gate.set()
    await first
    with pytest.raises(sb.SandboxBusy, match="one organization"):
        await second
    assert len(docker.runs()) == 1
    assert set(docker.box.values()) == {ORG}


async def test_the_admit_reads_the_compute_registry(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """SBX-18 keeps its own registry. The admit reads it, and a remote
    compute handle of another org holds the box."""
    from types import SimpleNamespace

    other = "22222222-0000-0000-0000-000000000002"
    broker._compute_live = {"c1": SimpleNamespace(org=other, remote=True)}  # type: ignore[assignment]
    with pytest.raises(sb.SandboxBusy):
        await broker._remote_org_admit(ORG)
    broker._compute_live = {"c1": SimpleNamespace(org=ORG, remote=True)}  # type: ignore[assignment]
    await broker._remote_org_admit(ORG)


# ── the merge with SBX-18: the org lock binds the compute target too ────────

ORG_B = "22222222-0000-0000-0000-000000000002"


@pytest.fixture
def compute_on(env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    s = env["settings"]
    monkeypatch.setattr(s, "maf_coding_scope", "code_task:*,compute:*")
    monkeypatch.setattr(s, "compute_run_orgs", f"{ORG},{ORG_B}")
    monkeypatch.setattr(s, "self_serve_signup_enabled", "")


async def _compute_started(broker: sb.SandboxBroker, org: str, thread: str) -> sb.SandboxHandle:
    with bound_run(org, thread=thread):
        handle = await broker._compute_claim(sb.read_compute_binding())
        await broker._compute_start(handle)
    return handle


async def test_a_compute_start_is_busy_while_a_code_task_of_another_org_lives(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, compute_on: None,
) -> None:
    with bound_run(ORG, thread="t-code"):
        await broker.acquire()
    with bound_run(ORG_B, thread="t-compute"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await broker._compute_claim(sb.read_compute_binding())
    assert len(docker.runs()) == 1


async def test_a_code_task_start_is_busy_while_a_compute_of_another_org_lives(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, compute_on: None,
) -> None:
    handle = await _compute_started(broker, ORG, "t-compute")
    assert handle.remote, "a compute handle on docker-remote is remote"
    assert "--runtime=runsc" in docker.runs()[-1]
    with bound_run(ORG_B, thread="t-code"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await broker.acquire()
    assert len(docker.runs()) == 1


async def test_a_compute_start_reads_the_daemon_under_the_gate(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, compute_on: None,
) -> None:
    """A container that no registry knows still holds the box for compute."""
    docker.unknown_orgs = [ORG]
    with bound_run(ORG_B, thread="t-compute"):
        handle = await broker._compute_claim(sb.read_compute_binding())
        with pytest.raises(sb.SandboxBusy, match="one organization"):
            await broker._compute_start(handle)
    assert docker.runs() == []


async def test_two_starts_at_once_of_compute_and_code_task_give_one_run(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, compute_on: None,
) -> None:
    gate = asyncio.Event()
    docker.block_run = gate

    async def code_task() -> Any:
        with bound_run(ORG, thread="t-code"):
            return await broker.acquire()

    async def compute() -> Any:
        return await _compute_started(broker, ORG_B, "t-compute")

    tasks = [asyncio.create_task(code_task()), asyncio.create_task(compute())]
    await asyncio.sleep(0.1)
    gate.set()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    busy = [r for r in results if isinstance(r, sb.SandboxBusy)]
    assert len(busy) == 1, results
    assert len(docker.runs()) == 1
    assert len(set(docker.box.values())) == 1


# ── SBX-15: no tenant data outlives its run on the box ──────────────────────


async def test_the_end_of_a_run_removes_its_remote_container(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    with bound_run(ORG, thread="t-end"):
        handle = await broker.acquire()
        await broker.exec(handle, "true", 5)
        await broker.release(handle)
        assert await broker.end_run() is True
        await broker.settle()
    assert docker.removals() == [handle.container_id]
    assert handle.removed


async def test_the_local_backend_keeps_end_run_a_no_op(
    docker: RemoteFakeDocker, env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_backend", "docker")
    broker = sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]
    with bound_run(ORG, thread="t-local"):
        handle = await broker.acquire()
        await broker.exec(handle, "true", 5)
        await broker.release(handle)
        assert await broker.end_run() is False
    assert docker.removals() == []
    assert docker.transfers() == [], "the local backend copies nothing"
    assert mounts_of(docker.runs()[-1]), "the local backend still binds the working dir"


# ── SBX-15b1: the tools target on the remote backend (§12.10) ───────────────

TOOL_TOKEN = "msbx_" + "R" * 43


@pytest.fixture
def remote_tools(env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The remote env of a tool build: the scope, egress and a door upstream."""
    s = env["settings"]
    monkeypatch.setattr(s, "maf_coding_scope", "code_task:*,tools:*")
    monkeypatch.setattr(s, "sandbox_egress_enabled", True)
    monkeypatch.setattr(s, "sandbox_egress_door_upstream", "10.0.0.5:8080")
    monkeypatch.setattr(s, "sandbox_max_per_org", 4)
    monkeypatch.setattr(s, "sandbox_max_total", 8)
    return env


def _tool_thread() -> str:
    return str(uuid.uuid4())


def _seed_tool_data(binding: sb.RunBinding) -> Path:
    """A ``<tool-data>`` as a build leaves it before its smoke test."""
    data = binding.tool_data
    (data / "pkg").mkdir(parents=True, exist_ok=True)
    (data / "outputs").mkdir(exist_ok=True)
    (data / "pkg" / "main.py").write_bytes(b"print('tool')\n")
    (data / "input.json").write_bytes(b"{}\n")
    (data / "outputs" / "old.json").write_bytes(b"[1]\n")
    return data


async def test_remote_tools_push_sends_tool_data_never_workspace(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
) -> None:
    """Done-when 1 (§12.10 D1, F1). A remote ``tools`` exec copies
    ``<tool-data>`` to ``/workspace/.run`` and its ``outputs/`` to
    ``/workspace/outputs``. No name and no byte of the member's working dir
    goes in. Mutation: push ``handle.workspace`` in ``_push``, or drop the
    layout -> red."""
    with bound_run(ORG, thread=_tool_thread()) as ws:
        (ws / "member-secret.txt").write_bytes(b"MEMBER-ONLY\n")
        (ws / "outputs").mkdir(exist_ok=True)
        (ws / "outputs" / "member.csv").write_bytes(b"MEMBER-ONLY\n")
        _seed_tool_data(sb.read_tool_binding())
        handle = await broker.acquire_tool()
        await broker.exec(handle, "python3 /workspace/.run/pkg/main.py", 10)
    assert handle.remote
    assert mounts_of(docker.runs()[-1]) == [], "a remote tools start binds no host path"
    names = [n.removeprefix("./") for n in docker.pushed_names[-1]]
    assert set(names) == {
        ".run", "outputs", ".run/pkg", ".run/pkg/main.py", ".run/input.json",
        "outputs/old.json",
    }, names
    files = docker.fs[handle.name]
    assert all(b"MEMBER-ONLY" not in body for body in files.values())
    assert not any("member" in n for n in names)
    assert handle.pushed == frozenset({"pkg/main.py", "input.json", "outputs/old.json"}), (
        "the push keeps host names, so the pull deletes in host names"
    )
    await broker.release_tool(handle)


async def test_remote_tools_pull_maps_layout_and_names_strays(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Done-when 2 (§12.10 D1). The pull maps ``.run/`` back to
    ``<tool-data>`` and ``outputs/`` to ``<tool-data>/outputs``. It drops each
    name outside the layout and names it in the note, and a ``.run/outputs``
    name never writes the host ``outputs``. A file that the box removed goes
    on the host. The working dir stays as it was. The log holds bytes and ms,
    and no file name (SBX-F15). Mutation: map a stray to the host root, drop
    the round-trip check of ``to_host``, or log the names -> red."""
    lines: list[tuple[str, dict[str, Any]]] = []

    class _Log:
        def info(self, event: str, **kw: Any) -> None:
            lines.append((event, kw))

        def warning(self, event: str, **kw: Any) -> None:
            lines.append((event, kw))

    monkeypatch.setattr(sb, "_log", _Log())
    with bound_run(ORG, thread=_tool_thread()) as ws:
        (ws / "keep.txt").write_bytes(b"member\n")
        before = sorted(p.relative_to(ws).as_posix() for p in ws.rglob("*"))
        data = _seed_tool_data(sb.read_tool_binding())
        handle = await broker.acquire_tool()

        async def command(argv: list[str]) -> None:
            files = docker.fs[handle.name]
            files[".run/site/lib/__init__.py"] = b"x = 1\n"
            files["outputs/result.json"] = b'{"ok": true}\n'
            del files[".run/input.json"]
            files[".local/bin/evil"] = b"#!/bin/sh\n"
            files["planted.py"] = b"import os\n"
            files[".run/outputs/dup.json"] = b"DUP\n"

        docker.on_stream = command
        result = await broker.exec(handle, "python3 /workspace/.run/pkg/main.py", 10)
        assert (data / "site" / "lib" / "__init__.py").read_bytes() == b"x = 1\n"
        assert (data / "outputs" / "result.json").read_bytes() == b'{"ok": true}\n'
        assert (data / "outputs" / "old.json").read_bytes() == b"[1]\n"
        assert not (data / "input.json").exists(), "a file the box removed goes on the host"
        assert not (data / "outputs" / "dup.json").exists()
        assert not (data / ".local").exists() and not (data / "planted.py").exists()
        assert not (data / "outputs" / "outputs").exists()
        after = sorted(p.relative_to(ws).as_posix() for p in ws.rglob("*"))
        assert after == before, "the working dir changed"
    for stray in (".local/bin/evil", "planted.py", ".run/outputs/dup.json"):
        assert stray in result.message, result.message
    assert "3 name(s)" in result.message
    pulled = [kw for event, kw in lines if event == "sandbox_broker.pulled"]
    pushed = [kw for event, kw in lines if event == "sandbox_broker.pushed"]
    assert pulled and pushed
    assert pulled[-1]["strays"] == 3 and pulled[-1]["bytes"] > 0 and "ms" in pulled[-1]
    assert pushed[-1]["bytes"] == len(b"print('tool')\n{}\n[1]\n") and "ms" in pushed[-1]
    logged = repr([kw for _event, kw in lines])
    for name in ("evil", "planted", "dup.json", "main.py", "result.json"):
        assert name not in logged, f"a log line holds the name {name}"
    await broker.release_tool(handle)


def test_the_tools_layout_maps_each_name_one_way() -> None:
    """D1, the table itself. Each host name has one box name, and each box
    name has one host name or none."""
    layout = sb.copy_layout(sb.TOOLS_TARGET)
    assert layout.to_box("pkg/main.py") == ".run/pkg/main.py"
    assert layout.to_box("outputs/r.json") == "outputs/r.json"
    assert layout.to_box("outputs") == "outputs"
    assert layout.to_host(".run/pkg/main.py") == "pkg/main.py"
    assert layout.to_host("outputs/r.json") == "outputs/r.json"
    assert layout.to_host(".run") == "" and layout.to_host("outputs") == "outputs"
    for stray in (".run/outputs", ".run/outputs/x", ".local/x", "x", ".runx/y", "outputsx"):
        assert layout.to_host(stray) is None, stray
    ident = sb.copy_layout("code_task")
    assert ident.to_box("a/b") == "a/b" and ident.to_host("a/b") == "a/b"
    with pytest.raises(sb.SandboxRefused):
        sb.copy_layout(sb.PROJECTS_TARGET)


async def test_remote_tools_preflight_measures_tool_data(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Done-when 3 (§12.10 D5, F7). For ``tools`` the remote preflight
    measures ``<tool-data>``, not the working dir. A big working dir admits,
    and a big ``<tool-data>`` refuses before any docker call. Mutation:
    measure ``binding.workspace`` in ``_preflight`` -> red."""
    monkeypatch.setattr(remote_tools["settings"], "sandbox_remote_workspace_mb", 400)
    with bound_run(ORG, thread=_tool_thread()) as ws:
        with open(ws / "big-member-file.bin", "wb") as fh:
            fh.truncate(600 * 1024 * 1024)  # sparse: the size counts, not the blocks
        handle = await broker.acquire_tool()
    await broker.release_tool(handle)
    await broker.stop()
    docker.calls.clear()
    with bound_run(ORG, thread=_tool_thread()):
        data = _seed_tool_data(sb.read_tool_binding())
        with open(data / "pkg" / "huge.bin", "wb") as fh:
            fh.truncate(401 * 1024 * 1024)
        with pytest.raises(sb.SandboxRefused, match="more than 400 MB"):
            await broker.acquire_tool()
    assert docker.runs() == []


async def test_acquire_tool_remote_reuses_held_container(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
) -> None:
    """Done-when 4 (§12.10 D7, F6). A second build in the thread reuses the
    idle remote container. Mutation: drop ``remote=`` from ``_reusable`` or
    from ``_claim`` in ``acquire_tool`` -> red (a second ``docker run``)."""
    preflights: list[str] = []
    real_preflight = broker._preflight

    async def counted(binding: sb.RunBinding) -> None:
        preflights.append(binding.name)
        await real_preflight(binding)

    broker._preflight = counted  # type: ignore[method-assign]
    thread = _tool_thread()
    with bound_run(ORG, thread=thread):
        first = await broker.acquire_tool()
        await broker.release_tool(first)
        again = await broker.acquire_tool()
    assert again is first and again.remote and not again.removed
    assert len(docker.runs()) == 1
    assert len(preflights) == 1, "a reused remote container needs no second preflight"
    assert docker.removals() == []
    await broker.release_tool(again)


async def test_tool_caps_settings_agree(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Done-when 6 (§12.10 D5). The defaults of the two tool caps stay 1. A
    remote ``tools`` start refuses before any docker call when
    ``user_tool_max_per_org`` is above ``user_tool_max_total``. Mutation:
    drop ``_check_tools_remote_caps`` -> red."""
    from acb_common.settings import Settings

    fields = Settings.model_fields
    assert fields["user_tool_max_per_org"].default == 1
    assert fields["user_tool_max_total"].default == 1
    s = remote_tools["settings"]
    monkeypatch.setattr(s, "user_tool_max_per_org", 3)
    monkeypatch.setattr(s, "user_tool_max_total", 2)
    with bound_run(ORG, thread=_tool_thread()), pytest.raises(
        sb.SandboxRefused, match="user_tool_max_per_org is above user_tool_max_total",
    ):
        await broker.acquire_tool()
    assert docker.calls == []
    monkeypatch.setattr(s, "user_tool_max_total", 3)
    with bound_run(ORG, thread=_tool_thread()):
        handle = await broker.acquire_tool()
    await broker.release_tool(handle)


async def test_remote_tools_workspace_fits_site(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Done-when 7 (§12.10 D5). A remote ``tools`` start refuses unless the
    tmpfs holds ``SITE_MAX_BYTES`` plus 64 MB, and is below
    ``sandbox_memory``. The broker's copy of ``SITE_MAX_BYTES`` agrees with
    the engine's. A ``code_task`` start keeps its rules. Mutation: drop
    either check of ``_check_tools_remote_size`` -> red."""
    from acb_skills import user_tool_build as ute

    assert sb.TOOLS_SITE_MAX_BYTES == ute.SITE_MAX_BYTES
    s = remote_tools["settings"]
    assert s.sandbox_remote_workspace_mb * 1024 * 1024 >= ute.SITE_MAX_BYTES + 64 * 1024 * 1024, (
        "the default tmpfs must hold a full site/"
    )
    monkeypatch.setattr(s, "sandbox_remote_workspace_mb", 363)
    with bound_run(ORG, thread=_tool_thread()), pytest.raises(sb.SandboxRefused, match="below 364 MB"):
        await broker.acquire_tool()
    for memory in ("1g", "1024m"):
        monkeypatch.setattr(s, "sandbox_memory", memory)
        monkeypatch.setattr(s, "sandbox_remote_workspace_mb", 1024)
        with bound_run(ORG, thread=_tool_thread()), pytest.raises(
            sb.SandboxRefused, match="not below sandbox_memory",
        ):
            await broker.acquire_tool()
    assert docker.runs() == []
    with bound_run(ORG, agent="agent-x", thread="t-code"):
        code = await broker.acquire()  # the tools rule binds tools only
    await broker.release(code)
    await broker.stop()
    monkeypatch.setattr(s, "sandbox_memory", "1g")
    monkeypatch.setattr(s, "sandbox_remote_workspace_mb", 364)
    with bound_run(ORG, thread=_tool_thread()):
        handle = await broker.acquire_tool()
    assert "size=364m" in " ".join(flag_values(docker.runs()[-1], "--tmpfs"))
    await broker.release_tool(handle)


async def test_end_run_removes_remote_tools_container(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
) -> None:
    """Done-when 8 (§12.10 D4 path, as for ``code_task``). The end of the run
    removes the idle remote ``tools`` container, so its tmpfs copy of
    ``<tool-data>`` does not outlive the run, and ``<tool-data>`` goes on the
    host. Mutation: keep remote tools handles out of ``end_run`` -> red."""
    with bound_run(ORG, thread=_tool_thread()):
        data = _seed_tool_data(sb.read_tool_binding())
        handle = await broker.acquire_tool()
        await broker.exec(handle, "true", 5)
        await broker.release_tool(handle)
        assert await broker.end_run() is True
        await broker.settle()
    assert docker.removals() == [handle.container_id]
    assert handle.removed and docker.box == {}
    assert not data.exists()


async def test_remote_run_token_never_in_argv(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, remote_tools: dict[str, Any],
) -> None:
    """Done-when 9 (§12.10 D2). On the remote backend the run token reaches
    the box only through ``docker exec --env-file``, which the CLI reads on
    the gateway. No argv of any docker call holds it, and the copy in does
    not carry it. The file is gone after the command. Mutation: pass the
    token with ``--env`` or in the command -> red."""
    seen: dict[str, Path] = {}

    async def look(argv: list[str]) -> None:
        if sb.EXEC_WRAPPER in argv:
            seen["path"] = Path(flag_values(argv, "--env-file")[0])
            assert seen["path"].read_text(encoding="utf-8") == f"METORITE_API_TOKEN={TOOL_TOKEN}\n"

    docker.on_stream = look
    with bound_run(ORG, thread=_tool_thread()):
        data = _seed_tool_data(sb.read_tool_binding())
        handle = await broker.acquire_tool()
        await broker.exec(handle, "python3 /workspace/.run/pkg/main.py", 10,
                          env_file={"METORITE_API_TOKEN": TOOL_TOKEN})
    assert all(TOOL_TOKEN not in part for call in docker.calls for part in call)
    (call,) = docker.command_execs()
    assert call.index("--env-file") < call.index(handle.name)
    assert not seen["path"].exists(), "the env file outlived the command"
    assert not seen["path"].is_relative_to(data), "the env file is never in <tool-data>"
    assert all(TOOL_TOKEN.encode() not in body for body in docker.fs[handle.name].values())
    await broker.release_tool(handle)


# ── SBX-15b2: egress for the tools target on the remote backend (§12.10) ────


class RemoteEgressDocker(RemoteFakeDocker):
    """``RemoteFakeDocker`` with the egress path of a remote daemon.

    It keeps the networks, the one proxy and the grants file in the tmpfs of
    that proxy. ``push_results`` gives the exit code of each grants push in
    order, and 0 when it is empty. ``proxy_rm_fail`` and ``net_rm_fail``
    fail that many removals, as a dropped ssh link does. ``extra_lines``
    are more lines of the admit read.
    """

    def __init__(self) -> None:
        super().__init__()
        self.networks: dict[str, dict[str, str]] = {}
        self.proxy_argv: list[str] | None = None
        self.proxy_file: bytes | None = None
        self.push_results: list[int] = []
        self.proxy_rm_fail = 0
        self.net_rm_fail = 0
        self.extra_lines: list[str] = []

    async def run(
        self, args: Sequence[str], *, timeout: float, stdin: bytes | None = None,
    ) -> sb.DockerResult:
        argv = list(args)
        if argv[0] == "network":
            self.calls.append(argv)
            return self._network(argv)
        if argv[:2] == ["container", "inspect"]:
            self.calls.append(argv)
            if self.proxy_argv is None:
                return sb.DockerResult(1, "", "Error: No such container: mtr-egress-proxy")
            cmd = self.proxy_argv[self.proxy_argv.index("python3"):]
            return sb.DockerResult(0, f"true|proxy|{json.dumps(cmd)}\n", "")
        if argv[0] == "run" and sb.EGRESS_PROXY_NAME in argv:
            self.calls.append(argv)
            self.proxy_argv, self.proxy_file = argv, None
            return sb.DockerResult(0, "proxy-id\n", "")
        if argv[:2] == ["exec", "-i"] and sb.EGRESS_GRANTS_PUSH in argv:
            self.calls.append(argv)
            rc = self.push_results.pop(0) if self.push_results else 0
            if self.proxy_argv is None:
                return sb.DockerResult(1, "", "Error: No such container: mtr-egress-proxy")
            if rc:
                return sb.DockerResult(rc, "", "error during connect: ssh: connection reset")
            self.proxy_file = stdin
            return sb.DockerResult(0, "", "")
        if argv[:2] == ["rm", "-f"] and sb.EGRESS_PROXY_NAME in argv:
            self.calls.append(argv)
            if self.proxy_rm_fail:
                self.proxy_rm_fail -= 1
                return sb.DockerResult(1, "", "error during connect: ssh: connection reset")
            self.proxy_argv = self.proxy_file = None
            return sb.DockerResult(0, "", "")
        if argv[:1] == ["ps"] and "--format" in argv and sb.LABEL_START not in argv[-1]:
            self.calls.append(argv)
            lines = [f"{org}|c|" for org in self.box.values()] + list(self.unknown_orgs)
            if self.proxy_argv is not None:
                lines.append(f"|{sb.EGRESS_PROXY_NAME}|proxy")
            lines += self.extra_lines
            return sb.DockerResult(0, "".join(f"{line}\n" for line in lines), "")
        return await super().run(args, timeout=timeout)

    def _network(self, argv: list[str]) -> sb.DockerResult:
        sub = argv[1]
        if sub == "inspect":
            net = self.networks.get(argv[-1])
            if net is None:
                return sb.DockerResult(1, "", f"Error: network {argv[-1]} not found")
            return sb.DockerResult(0, f"true|{net['org']}|{net['run']}\n", "")
        if sub == "create":
            labels = dict(v.split("=", 1) for v in flag_values(argv, "--label"))
            self.networks[argv[-1]] = {
                "org": labels.get(sb.LABEL_ORG, ""), "run": labels.get(sb.LABEL_EGRESS_RUN, ""),
            }
        elif sub == "rm":
            if self.net_rm_fail:
                self.net_rm_fail -= 1
                return sb.DockerResult(1, "", "error during connect: ssh: connection reset")
            for name in argv[2:]:
                self.networks.pop(name, None)
        elif sub == "ls":
            return sb.DockerResult(0, "".join(f"{n}\n" for n in self.networks), "")
        return sb.DockerResult(0, "", "")

    def grants_in_proxy(self) -> dict[str, Any]:
        """The grants of the file that the proxy holds now."""
        assert self.proxy_file is not None, "the proxy holds no grants file"
        return dict(json.loads(self.proxy_file.decode("utf-8"))["grants"])

    def sandbox_runs(self) -> list[list[str]]:
        return [c for c in self.runs() if sb.EGRESS_PROXY_NAME not in c]


@pytest.fixture
def egress_docker() -> RemoteEgressDocker:
    return RemoteEgressDocker()


@pytest.fixture
def egress_broker(egress_docker: RemoteEgressDocker, remote_tools: dict[str, Any]) -> sb.SandboxBroker:
    return sb.SandboxBroker(docker=egress_docker)  # type: ignore[arg-type]


async def _granted_tool(broker: sb.SandboxBroker) -> tuple[sb.SandboxHandle, sb.EgressGrant]:
    """A remote ``tools`` handle of the bound run, with a door grant."""
    handle = await broker.acquire_tool()
    grant = await broker.grant_egress(handle, "user_tool_smoke", (sb.DOOR_HOST,))
    return handle, grant


async def test_remote_tools_grant_puts_the_container_on_its_own_network(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker,
) -> None:
    """§12.10 D3, F3. A grant on a remote ``tools`` handle opens: the
    container starts again on the network of its own grant, with no mount,
    and the token reaches it only through ``--env-file``. The remote proxy
    holds the key of the grant and never the token. Mutation: keep the
    refusal of ``grant_egress`` or of ``_start`` for the remote backend ->
    red."""
    with bound_run(ORG, thread=_tool_thread()):
        handle, grant = await _granted_tool(egress_broker)
    last = egress_docker.sandbox_runs()[-1]
    assert flag_values(last, "--network") == [grant.network]
    assert mounts_of(last) == [] and "--runtime=runsc" in last
    assert len(flag_values(last, "--env-file")) == 1
    assert all(grant.token not in part for call in egress_docker.calls for part in call)
    held = egress_docker.grants_in_proxy()
    assert list(held) == [grant.key] and held[grant.key]["hosts"] == [sb.DOOR_HOST]
    assert grant.token.encode() not in (egress_docker.proxy_file or b"")
    assert egress_docker.networks[grant.network]["org"] == ORG
    await egress_broker.release_tool(handle)


async def test_remote_admit_ignores_only_the_proxy(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker,
) -> None:
    """Done-when 10 (§12.10 D3, F5). The admit skips ONE container: the name
    ``mtr-egress-proxy``, the label ``metorite.egress=proxy`` and no org
    label. Each other container with no org label still blocks. After org
    A's run ends, its proxy stays up and org B starts. Mutation: drop the
    skip, or match on the name alone or on the label alone -> red."""
    org_b = "22222222-0000-0000-0000-000000000002"
    with bound_run(ORG, thread=_tool_thread()):
        handle, _grant = await _granted_tool(egress_broker)
        await egress_broker.release_tool(handle)
        assert await egress_broker.end_run() is True
        await egress_broker.settle()
    assert egress_docker.box == {} and egress_docker.proxy_argv is not None
    await egress_broker._remote_org_admit(org_b)
    with bound_run(org_b, thread=_tool_thread()):
        other = await egress_broker.acquire_tool()
    assert other.org == org_b
    await egress_broker.release_tool(other)
    for line in (
        f"|{sb.EGRESS_PROXY_NAME}|",  # the name with no proxy label
        "|mtr-sbx-1234|proxy",  # the label on another name
        f"{ORG}|{sb.EGRESS_PROXY_NAME}|proxy",  # an org label on the proxy name
        f"|{sb.EGRESS_PROXY_NAME}x|proxy",
        "",  # a container with no label at all
    ):
        egress_docker.extra_lines = [line]
        with pytest.raises(sb.SandboxBusy):
            await egress_broker._remote_org_admit(org_b)


@pytest.mark.parametrize("revoke_push", ["ok", "fails"])
async def test_remote_grant_push_fails_closed(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker, revoke_push: str,
) -> None:
    """Done-when 11 (§12.10 D3), the grant half. The push of the fresh proxy
    passes and the push of the grant fails. The grant raises, no grant opens,
    the container stays on ``--network none`` and the network goes. The
    next push ends the grant in the proxy. When that push fails too, the
    proxy goes. Mutation: skip the push in ``grant_egress``, or swallow its
    failure -> red."""
    egress_docker.push_results = [0, 1, 0 if revoke_push == "ok" else 1]
    with bound_run(ORG, thread=_tool_thread()):
        handle = await egress_broker.acquire_tool()
        with pytest.raises(sb.SandboxUnavailable, match="did not reach the egress proxy"):
            await egress_broker.grant_egress(handle, "user_tool_smoke", (sb.DOOR_HOST,))
    assert handle.egress is None and not egress_broker._grants
    assert all(flag_values(r, "--network") == ["none"] for r in egress_docker.sandbox_runs())
    assert len(egress_docker.sandbox_runs()) == 1, "no start on an egress network"
    assert egress_docker.networks == {}
    if revoke_push == "ok":
        assert egress_docker.grants_in_proxy() == {}
    else:
        assert egress_docker.proxy_argv is None, "a proxy that may hold the key stays up"
    assert not egress_broker._grants_stale
    await egress_broker.release_tool(handle)


async def test_remote_grant_push_fails_closed_on_revoke(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker,
) -> None:
    """Done-when 11 (§12.10 D3), the revoke half. A revoke whose push fails
    removes the proxy, so the dead token never stays live, and the revoke
    still ends clean. When that removal fails too, the proxy goes to the
    orphan record and the reaper removes it. Mutation: drop the proxy
    removal of ``_sync_remote_grants``, or the orphan record -> red."""
    with bound_run(ORG, thread=_tool_thread()):
        handle, grant = await _granted_tool(egress_broker)
        assert grant.key in egress_docker.grants_in_proxy()
        egress_docker.push_results = [1]
        assert await egress_broker.revoke_egress(handle) is True
    assert egress_docker.proxy_argv is None, "the proxy kept the dead token"
    assert flag_values(egress_docker.sandbox_runs()[-1], "--network") == ["none"]
    assert egress_docker.networks == {}
    with bound_run(ORG, thread=handle.binding.thread):
        grant = await egress_broker.grant_egress(handle, "user_tool_smoke", (sb.DOOR_HOST,))
        assert list(egress_docker.grants_in_proxy()) == [grant.key], "a fresh proxy gets the file"
        # Each flush of the revoke tries the push and the removal once.
        egress_docker.push_results = [1, 1]
        egress_docker.proxy_rm_fail = 2
        assert await egress_broker.revoke_egress(handle) is True
    assert egress_docker.proxy_argv is not None
    assert sb.EGRESS_PROXY_NAME in egress_broker._remote_orphans
    await egress_broker.reap_once()
    assert egress_docker.proxy_argv is None and not egress_broker._remote_orphans
    await egress_broker.release_tool(handle)
    await egress_broker.stop()


async def test_a_good_push_takes_the_proxy_off_the_orphan_record(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker,
) -> None:
    """A revoke that could not push or remove records the proxy. A later grant
    reuses the proxy and pushes a good file, so the reaper must leave it.
    Mutation: drop the discard of ``_push_grants`` -> red."""
    with bound_run(ORG, thread=_tool_thread()):
        handle, _grant = await _granted_tool(egress_broker)
        egress_docker.push_results = [1, 1]
        egress_docker.proxy_rm_fail = 2
        assert await egress_broker.revoke_egress(handle) is True
        others = {"cafe0123", "start:abc"}
        egress_broker._remote_orphans.update(others)
        # A grant whose push fails keeps the record of the proxy.
        egress_docker.push_results = [1, 1]
        egress_docker.proxy_rm_fail = 2
        with pytest.raises(sb.SandboxUnavailable):
            await egress_broker.grant_egress(handle, "user_tool_smoke", (sb.DOOR_HOST,))
        assert sb.EGRESS_PROXY_NAME in egress_broker._remote_orphans
        egress_docker.proxy_rm_fail = 0
        grant = await egress_broker.grant_egress(handle, "user_tool_smoke", (sb.DOOR_HOST,))
    assert sb.EGRESS_PROXY_NAME not in egress_broker._remote_orphans
    assert others <= egress_broker._remote_orphans, "a good push drops only the proxy name"
    egress_broker._remote_orphans.difference_update(others)
    await egress_broker.reap_once()
    assert egress_docker.proxy_argv is not None, "the reaper removed a live proxy"
    assert list(egress_docker.grants_in_proxy()) == [grant.key]
    await egress_broker.release_tool(handle)
    await egress_broker.stop()


async def test_remote_proxy_has_no_bind_mount(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker,
) -> None:
    """Done-when 12 (§12.10 D3, F4). The remote proxy takes no bind mount. It
    runs the copy of the image at ``/opt/mtr-egress``, and its grants dir is
    a tmpfs of uid 65534. The broker writes no proxy dir of this box. The
    image holds that copy, root owns it, and no uid can change it. Mutation:
    build the local argv on the remote backend, or drop the COPY -> red."""
    with bound_run(ORG, thread=_tool_thread()):
        handle, _grant = await _granted_tool(egress_broker)
    argv = egress_docker.proxy_argv
    assert argv is not None
    assert mounts_of(argv) == []
    assert not any(a in ("--mount", "--volume", "-v") or a.startswith(("--mount=", "--volume="))
                   for a in argv)
    assert flag_values(argv, "--tmpfs") == [sb.EGRESS_REMOTE_GRANTS_TMPFS]
    assert "uid=65534" in sb.EGRESS_REMOTE_GRANTS_TMPFS and "mode=0700" in sb.EGRESS_REMOTE_GRANTS_TMPFS
    assert argv[argv.index("python3"):][:3] == ["python3", "-I", "/opt/mtr-egress/egress_proxy.py"]
    assert flag_values(argv, "--user") == ["65534:65534"] and "--read-only" in argv
    assert not (egress_broker.state_dir() / "egress" / "bin").exists()
    push = next(c for c in egress_docker.calls if sb.EGRESS_GRANTS_PUSH in c)
    assert push[:3] == ["exec", "-i", sb.EGRESS_PROXY_NAME]
    dockerfile = (
        Path(sb.__file__).resolve().parents[1] / "Dockerfile.coding-sandbox"
    ).read_text(encoding="utf-8")
    lines = dockerfile.splitlines()
    copy = f"COPY --chmod=0444 sandbox/egress_proxy.py {sb.EGRESS_BIN_TARGET}/egress_proxy.py"
    made = f"RUN install -d -m 0755 {sb.EGRESS_BIN_TARGET}"
    assert copy in lines
    assert made in lines and lines.index(made) < lines.index(copy), (
        "uid 65534 must be able to open the dir of the proxy"
    )
    with pytest.raises(sb.SandboxRefused):
        sb.build_proxy_argv(image="sha256:" + "a" * 64, bin_dir=Path("/x"), grants_dir=None,
                            door_read_timeout_s=330, remote=True)
    with pytest.raises(sb.SandboxRefused):
        sb.build_proxy_argv(image="sha256:" + "a" * 64, bin_dir=None, grants_dir=None,
                            door_read_timeout_s=330)
    await egress_broker.release_tool(handle)


async def test_code_task_remote_egress_still_refused(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker, tmp_path: Path,
) -> None:
    """Done-when 13 (§12.10 scope). On ``docker-remote`` a ``code_task``
    handle gets no grant, and no network or proxy is made. ``build_run_argv``
    refuses a remote ``code_task`` start with a grant, and takes a remote
    ``tools`` start with one. The card of WS-43g2b keeps its refusal.
    Mutation: widen ``REMOTE_EGRESS_TARGETS``, or drop the target check of
    ``grant_egress`` or of ``_check_run_inputs`` -> red."""
    assert set(sb.REMOTE_EGRESS_TARGETS) == {sb.TOOLS_TARGET}
    with bound_run(ORG, thread="t-code"):
        code = await egress_broker.acquire()
        egress_docker.calls.clear()
        with pytest.raises(sb.SandboxRefused, match="docker-remote"):
            await egress_broker.grant_egress(code, "pip", (sb.DOOR_HOST,))
    assert egress_docker.calls == [] and code.egress is None
    for target_agent, ok in (("agent-x", False), (sb.USER_TOOL_AGENT, True)):
        binding = sb.RunBinding(org=ORG, agent=target_agent, thread="t", instance="",
                                workspace=tmp_path)
        grant = sb.EgressGrant(
            token="t" * 43, org=ORG, run="r", agent=target_agent, approver="m",
            hosts=(sb.DOOR_HOST,), expires_at=0.0, network="",
        )
        grant = dataclasses.replace(
            grant, network=sb.egress_network_name(ORG, binding.name, grant.key),
        )
        kwargs: dict[str, Any] = dict(
            binding=binding, mounts=(), uid=1000, gid=1000, image="sha256:" + "a" * 64,
            limits=sb.Limits("1", "1g", 64, 64), start_id="1" * 32, runtime=sb.RUNTIME_RUNSC,
            workspace_tmpfs_mb=512, egress=grant, egress_env_file=tmp_path / "e.env",
        )
        if ok:
            argv = sb.build_run_argv(**kwargs)
            assert flag_values(argv, "--network") == [grant.network]
        else:
            with pytest.raises(sb.SandboxRefused, match="cannot take an egress grant"):
                sb.build_run_argv(**kwargs)
    from acb_skills import sandbox_tools

    source = Path(sandbox_tools.__file__).read_text(encoding="utf-8")
    assert "the docker-remote sandbox has no network" in source, (
        "the card of WS-43g2b must keep its refusal on docker-remote"
    )
    await egress_broker.release(code)


async def test_remote_egress_network_orphan_reaped(
    egress_broker: sb.SandboxBroker, egress_docker: RemoteEgressDocker,
) -> None:
    """Done-when 14 (§12.10 D4, F9). A remote network whose removal fails
    goes to the network orphan record, and the next reaper tick removes it.
    The startup sweep on the remote backend removes each network labelled
    ``metorite.egress=1`` and empties the record. Mutation: drop the record,
    drop the reaper step, or keep the remote sweep away from the networks
    -> red."""
    with bound_run(ORG, thread=_tool_thread()):
        handle, grant = await _granted_tool(egress_broker)
        egress_docker.net_rm_fail = 1
        assert await egress_broker.revoke_egress(handle) is True
    assert grant.network in egress_docker.networks, "the failed removal left the network"
    assert egress_broker._network_orphans == {grant.network}
    assert egress_broker._reaper is not None and not egress_broker._reaper.done()
    await egress_broker.reap_once()
    assert egress_docker.networks == {} and not egress_broker._network_orphans
    await egress_broker.release_tool(handle)
    await egress_broker.stop()
    egress_docker.networks["mtr-egress-leaked"] = {"org": ORG, "run": "r"}
    egress_broker._network_orphans.add("mtr-egress-leaked")
    await egress_broker.sweep()
    assert ["network", "ls", "-q", "--filter", f"label={sb.LABEL_EGRESS}=1"] in egress_docker.calls
    assert egress_docker.networks == {} and not egress_broker._network_orphans
    egress_docker.networks["mtr-egress-again"] = {"org": ORG, "run": "r"}
    egress_docker.net_rm_fail = 1
    await egress_broker.sweep()
    assert egress_broker._network_orphans == {"mtr-egress-again"}
    await egress_broker.reap_once()
    assert egress_docker.networks == {} and not egress_broker._network_orphans
    await egress_broker.stop()


# ── DockerCLI.transfer with a real process ──────────────────────────────────


async def test_transfer_feeds_stdin_and_caps_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    """The stdin path that the copy in uses, with bytes and with a file."""
    cli = sb.DockerCLI()
    monkeypatch.setattr(cli, "_binary", lambda: sys.executable)
    echo = ["-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1])"]
    for source in (b"abc" * 1000, io.BytesIO(b"abc" * 1000)):
        sink = io.BytesIO()
        result = await cli.transfer(echo, timeout=60, source=source, sink=sink)
        assert result.rc == 0
        assert sink.getvalue() == (b"abc" * 1000)[::-1]
    sink = io.BytesIO()
    result = await cli.transfer(echo, timeout=60, source=b"x" * 5000, sink=sink, limit=100)
    assert result.rc == -1 and "limit" in result.stderr
    assert len(sink.getvalue()) <= 100


# ── SBX-15c: three follow-ups of the docker-remote backend ──────────────────


class _StreamProc:
    """A ``docker`` child for :meth:`DockerCLI.collect`, with two real readers."""

    def __init__(self, stdout: bytes, stderr: bytes) -> None:
        self.returncode = 0
        self.stdin = None
        self.stdout = asyncio.StreamReader()
        self.stdout.feed_data(stdout)
        self.stdout.feed_eof()
        self.stderr = asyncio.StreamReader()
        self.stderr.feed_data(stderr)
        self.stderr.feed_eof()

    async def wait(self) -> int:
        return 0


#: The stderr of a compute run when the ssh link drops: the docker CLI names
#: the ssh command line, the key file and the cert dir of the gateway box.
_SSH_DROP = (
    b"Traceback: ValueError: bad row\n"
    b"error during connect: command [ssh -o ConnectTimeout=30 -T -l sandbox -p 2222 -- "
    b"10.20.30.40 docker system dial-stdio] has exited with exit status 255: "
    b"sandbox@10.20.30.40: Connection reset.\n"
    b"Identity file /home/acb/.ssh/sandbox_key not accessible.\n"
    b"ssh: connect to host 10.20.30.40 port 2222: Connection refused\n"
    b"dial tcp 10.0.0.5:2376: connect: connection refused\n"
    b"open /etc/metorite/sandbox-tls/key.pem: permission denied\n"
    b"Authorization: Bearer abcdef0123456789 sk-ant-api03-abcdefghijklmnopqrstuvwx\n"
)


def _set_home(monkeypatch: pytest.MonkeyPatch, home: str) -> None:
    """Give ``Path.home()`` the POSIX path *home* on every platform. The broker
    runs on Linux. On Windows ``Path.home()`` does not read ``HOME``."""
    monkeypatch.setattr(sb.Path, "home", classmethod(lambda cls: PurePosixPath(home)))


async def test_the_stderr_of_a_compute_run_holds_no_address_path_or_key(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SBX-15c fix 1. ``run_compute`` gives the stderr of ``collect`` to the
    model, so ``collect`` scrubs it through ``_scrub``, the one scrub of the
    broker."""
    _set_home(monkeypatch, "/home/acb")
    monkeypatch.setattr(env["settings"], "sandbox_docker_cert_path", "/etc/metorite/sandbox-tls")

    async def fake_exec(*args: Any, **kw: Any) -> _StreamProc:
        return _StreamProc(b"result 42\n", _SSH_DROP)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    got = await cli.collect(["exec", "c", "python", "main.py"], timeout=5, cap=1 << 20)
    err = got.stderr.decode("utf-8")
    for leak in (
        "sandbox@", "-l sandbox", "2222", "/home/acb", "/etc/metorite/sandbox-tls",
        "sk-ant-api03", "abcdef0123456789", "10.20.30.40", "10.0.0.5", "2376",
    ):
        assert leak not in err, f"{leak!r} reached the stderr of a compute run: {err}"
    assert "-l (user) -p (port)" in err
    assert "connect to host (sandbox box) port (port)" in err  # review P3
    assert "dial tcp (sandbox box)" in err
    assert "(host path)/.ssh/sandbox_key" in err and "(secret)" in err
    assert "ValueError: bad row" in err, "the member's own error stays readable"
    assert got.stdout == b"result 42\n", "the stdout of the member's code stays as it is"


async def test_a_cut_stderr_of_collect_keeps_no_part_of_the_token_at_its_edge(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 5376. The cap cuts the stderr inside a key. The kept prefix is too
    short for its shape, so ``collect`` drops the token-like run at the cut
    before its scrub. A fail before the fix: the prefix reached the model."""
    head = b"ValueError: bad row\nkey ghp_AbCdEfGh"  # the shape needs 20 after "ghp_"
    stderr = head + b"IjKlMnOpQrStUvWxYz01\n"

    async def fake_exec(*args: Any, **kw: Any) -> _StreamProc:
        return _StreamProc(b"result 42\n", stderr)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    cli = sb.DockerCLI()
    cli._binary = lambda: "/usr/bin/docker"  # type: ignore[method-assign]
    got = await cli.collect(["exec", "c", "python", "main.py"], timeout=5, cap=len(head))
    err = got.stderr.decode("utf-8")
    assert got.truncated
    assert "ghp_" not in err and "AbCdEfGh" not in err, err
    assert err == "ValueError: bad row\nkey "
    assert got.stdout == b"result 42\n", "the stdout of collect stays raw"


def test_the_scrub_takes_a_whole_host_path_on_any_backend(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(env["settings"], "sandbox_backend", "docker")
    monkeypatch.setattr(env["settings"], "sandbox_docker_host", "")
    _set_home(monkeypatch, "/root")
    out = sb._scrub("open /root/.ssh/id: no; /rootfs/bin and /root.bak stay; /root. Bearer abc.def")
    assert out == (
        "open (host path)/.ssh/id: no; /rootfs/bin and /root.bak stay; (host path). (secret)"
    )
    _set_home(monkeypatch, "/")
    assert sb._scrub("/usr/bin/python") == "/usr/bin/python", "a home of / takes nothing"


async def test_a_failed_startup_removal_is_recorded_and_reaped(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """SBX-15c fix 2. The ssh link drops during the ``rm -f`` of the startup
    sweep. The old container of org A goes to the orphan record, the reaper
    removes it, and org B then starts."""
    docker.box = {"cid-old-a": ORG}
    docker.ps_ids = ["cid-old-a"]
    docker.fail_rm = 1
    await broker.sweep()
    assert docker.box == {"cid-old-a": ORG}, "the failed removal left the container"
    assert broker._remote_orphans == {"cid-old-a"}, "a failed sweep removal must be recorded"
    assert broker._reaper is not None, "the reaper runs while an orphan stays"
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy):
        await broker.acquire()
    docker.ps_ids = []
    await broker.reap_once()
    assert docker.box == {} and not broker._remote_orphans
    with bound_run(ORG_B, thread="t-b"):
        b = await broker.acquire()
    assert b.org == ORG_B
    await broker.stop()


async def test_a_startup_removal_that_raises_is_recorded_too(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, monkeypatch: pytest.MonkeyPatch,
) -> None:
    docker.box = {"cid-x": ORG}
    docker.ps_ids = ["cid-x"]
    real = docker.run

    async def broken(args: Sequence[str], *, timeout: float) -> sb.DockerResult:
        if list(args[:2]) == ["rm", "-f"]:
            raise OSError("ssh: broken pipe")
        return await real(args, timeout=timeout)

    monkeypatch.setattr(docker, "run", broken)
    assert await broker.sweep() == 0
    assert broker._remote_orphans == {"cid-x"}
    await broker.stop()


async def test_the_local_sweep_keeps_no_orphan_record(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The record is for the remote box. The local sweep runs at each start."""
    monkeypatch.setattr(env["settings"], "sandbox_backend", "docker")
    docker.ps_ids = ["cid-x"]
    docker.fail_rm = 1
    await broker.sweep()
    assert not broker._remote_orphans


def _late_daemon(docker: RemoteFakeDocker, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """``docker run`` times out. The test then makes the container, as a daemon
    that finishes the create after the CLI died does. The start-label lookup
    reads the daemon as it is."""
    seen: dict[str, str] = {}
    real = docker.run

    async def run(args: Sequence[str], *, timeout: float) -> sb.DockerResult:
        argv = list(args)
        if argv[0] == "run":
            docker.calls.append(argv)
            labels = dict(v.split("=", 1) for v in flag_values(argv, "--label"))
            seen.update(start=labels[sb.LABEL_START], org=labels[sb.LABEL_ORG])
            return sb.DockerResult(-1, "", "docker run timed out", timed_out=True)
        if argv[:3] == ["ps", "-aq", "--filter"] and argv[3].startswith(f"label={sb.LABEL_START}="):
            docker.calls.append(argv)
            sid = argv[3].split("=", 2)[2]
            ids = [cid for cid, start in docker.starts.items() if start == sid]
            return sb.DockerResult(0, "".join(f"{i}\n" for i in ids), "")
        return await real(args, timeout=timeout)

    monkeypatch.setattr(docker, "run", run)
    return seen


def _daemon_makes(docker: RemoteFakeDocker, seen: dict[str, str], cid: str = "cid-late") -> None:
    docker.box[cid] = seen["org"]
    docker.starts[cid] = seen["start"]


async def test_a_container_made_after_a_run_timeout_is_reaped(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SBX-15c fix 3. The cleanup looks up the start label and finds nothing,
    and the daemon makes the container after that. The start label stays in
    the orphan record, so the next tick finds the container and removes it."""
    seen = _late_daemon(docker, monkeypatch)
    with bound_run(ORG, thread="t-late"), pytest.raises(sb.SandboxUnavailable):
        await broker.acquire()
    entry = f"start:{seen['start']}"
    assert entry in broker._remote_orphans, "a run timeout must leave its start label"
    lookups = [c for c in docker.calls if c[:3] == ["ps", "-aq", "--filter"]]
    assert lookups, "the cleanup looked up the start label once"
    await broker.reap_once()
    assert entry in broker._remote_orphans, "an empty lookup inside the window keeps it"
    _daemon_makes(docker, seen)
    await broker.reap_once()
    assert ["rm", "-f", "cid-late"] in docker.calls
    assert docker.box == {} and not broker._remote_orphans and not broker._late_starts
    await broker.stop()


async def test_a_cancel_during_docker_run_leaves_its_start_label(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review P2. A cancel kills the CLI as a timeout does, so the daemon can
    make the container late on this path too."""
    docker.block_run = asyncio.Event()
    with bound_run(ORG, thread="t-cancel"):
        task = asyncio.create_task(broker.acquire())
        await until(lambda: docker.runs(), "docker run must be in flight")
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    labels = dict(v.split("=", 1) for v in flag_values(docker.runs()[-1], "--label"))
    entry = f"start:{labels[sb.LABEL_START]}"
    assert entry in broker._remote_orphans and entry in broker._late_starts
    await broker.stop()


async def test_a_late_start_entry_ends_with_its_window(
    docker: RemoteFakeDocker, env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    broker = sb.SandboxBroker(docker=docker, clock=lambda: now[0])  # type: ignore[arg-type]
    seen = _late_daemon(docker, monkeypatch)
    with bound_run(ORG, thread="t-late"), pytest.raises(sb.SandboxUnavailable):
        await broker.acquire()
    now[0] += sb._LATE_START_WINDOW_SECONDS - 1
    await broker.reap_once()
    assert f"start:{seen['start']}" in broker._remote_orphans
    now[0] += 2
    await broker.reap_once()
    assert not broker._remote_orphans and not broker._late_starts
    await broker.stop()


async def test_a_compute_run_timeout_leaves_its_start_label_too(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker, compute_on: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _late_daemon(docker, monkeypatch)
    with bound_run(ORG, thread="t-compute"):
        handle = await broker._compute_claim(sb.read_compute_binding())
        with pytest.raises(sb.SandboxUnavailable):
            await broker._compute_start(handle)
        broker._compute_drop(handle)
        await broker._remove(handle)  # the `finally` of run_compute
    assert f"start:{seen['start']}" in broker._remote_orphans
    _daemon_makes(docker, seen)
    await broker.reap_once()
    assert docker.box == {} and not broker._remote_orphans
    await broker.stop()


async def test_a_run_that_fails_in_time_records_no_late_start(
    broker: sb.SandboxBroker, docker: RemoteFakeDocker,
) -> None:
    """Only a timeout leaves a start label. A refused run made nothing."""
    docker.fail_run = True
    with bound_run(ORG, thread="t-fail"), pytest.raises(sb.SandboxUnavailable):
        await broker.acquire()
    assert not broker._remote_orphans and not broker._late_starts
    await broker.stop()


# ── SBX-MULTI: free the idle containers of another org (D227 item 6) ───────
#
# Every test here runs on ``OneOrgDaemon``. At each ``docker run`` of a
# sandbox it records a violation when a container or an egress network of
# another org is on the box, and the fixture fails the test on any one. So
# "two orgs never hold the box at the same instant" holds at every run.

ORG_C = "33333333-0000-0000-0000-000000000003"

#: The limit of each wait that a mutation can block. The fakes answer in
#: milliseconds, so only a blocked step reaches it.
WAIT_S = 10.0


class OneOrgDaemon(RemoteEgressDocker):
    """``RemoteEgressDocker`` that checks the one-org rule at each run.

    ``hidden`` ids do not show in the admit read, as a lagging listing.
    ``rm_lies`` answers that many ``rm -f`` calls with success and keeps the
    container, as an unconfirmed removal. ``net_ls_rc`` is the exit code of
    the network read.
    """

    def __init__(self) -> None:
        super().__init__()
        self.violations: list[str] = []
        self.hidden: set[str] = set()
        self.rm_lies = 0
        self.net_ls_rc = 0

    async def run(
        self, args: Sequence[str], *, timeout: float, stdin: bytes | None = None,
    ) -> sb.DockerResult:
        argv = list(args)
        if argv[0] == "run" and sb.EGRESS_PROXY_NAME not in argv:
            labels = dict(v.split("=", 1) for v in flag_values(argv, "--label"))
            org = labels.get(sb.LABEL_ORG, "")
            held = {*self.box.values(), *self.unknown_orgs}
            held |= {net["org"] for net in self.networks.values()}
            if held - {org}:
                self.violations.append(f"run of {org[:8]} while the box held {sorted(held)}")
        if argv[:2] == ["network", "ls"] and "--format" in argv:
            self.calls.append(argv)
            if self.net_ls_rc:
                return sb.DockerResult(self.net_ls_rc, "", "error during connect")
            orgs = "".join(f"{net['org']}\n" for net in self.networks.values())
            return sb.DockerResult(0, orgs, "")
        if argv[:2] == ["rm", "-f"] and self.rm_lies:
            self.calls.append(argv)
            self.rm_lies -= 1
            return sb.DockerResult(0, "", "")
        if argv[:1] == ["ps"] and "--format" in argv and sb.LABEL_START not in argv[-1]:
            self.calls.append(argv)
            lines = [f"{org}|c|" for cid, org in self.box.items() if cid not in self.hidden]
            lines += list(self.unknown_orgs)
            if self.proxy_argv is not None:
                lines.append(f"|{sb.EGRESS_PROXY_NAME}|proxy")
            return sb.DockerResult(0, "".join(f"{line}\n" for line in lines), "")
        return await super().run(args, timeout=timeout, stdin=stdin)


@pytest.fixture
def daemon() -> Any:
    box = OneOrgDaemon()
    yield box
    assert box.violations == [], "two orgs held the box at one docker run"


@pytest.fixture
def multi(
    daemon: OneOrgDaemon, remote_tools: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> sb.SandboxBroker:
    """A remote broker with the flag on for ORG, ORG_B and ORG_C."""
    s = remote_tools["settings"]
    monkeypatch.setattr(s, "sandbox_idle_evict_orgs", f"{ORG},{ORG_B} {ORG_C}")
    return sb.SandboxBroker(docker=daemon)  # type: ignore[arg-type]


async def _idle_a(broker: sb.SandboxBroker, thread: str = "t-a") -> tuple[sb.SandboxHandle, Path]:
    """Org A runs one command and releases its container: it is idle."""
    with bound_run(ORG, thread=thread) as workspace:
        (workspace / "keep.txt").write_text("from A", encoding="utf-8")
        handle = await broker.acquire()
        await broker.exec(handle, "true", 5)
        await broker.release(handle)
    return handle, workspace


def _has_file(fs: dict[str, bytes], name: str, body: bytes) -> bool:
    return any(key.rsplit("/", 1)[-1] == name and value == body for key, value in fs.items())


def test_the_eviction_flag_defaults_off_and_needs_an_org(monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-MULTI point 1. Empty is off for all, ``*`` is all, and no empty org
    is ever named. Mutation: return True on an empty list -> red."""
    from acb_common import get_settings

    s = get_settings()
    assert s.sandbox_idle_evict_orgs == ""
    monkeypatch.setattr(s, "sandbox_idle_evict_orgs", "")
    assert not sb.idle_evict_enabled(ORG)
    monkeypatch.setattr(s, "sandbox_idle_evict_orgs", f"{ORG}")
    assert sb.idle_evict_enabled(ORG) and not sb.idle_evict_enabled(ORG_B)
    monkeypatch.setattr(s, "sandbox_idle_evict_orgs", "*")
    assert sb.idle_evict_enabled(ORG_B)
    assert not sb.idle_evict_enabled("") and not sb.idle_evict_enabled(None)
    assert not sb.idle_evict_enabled("*")


@pytest.mark.parametrize("listed", ["", "a", "b"])
async def test_without_both_orgs_on_the_flag_the_box_refuses_as_before(
    daemon: OneOrgDaemon, remote_tools: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
    listed: str,
) -> None:
    """SBX-MULTI point 1. With the flag off, or naming one org of the two,
    org B gets the refusal of before, and the broker sends no removal and no
    network read. Mutation: read the flag of org B only, or skip the flag in
    ``_evict_idle_others`` -> red."""
    names = {"": "", "a": ORG, "b": ORG_B}
    monkeypatch.setattr(remote_tools["settings"], "sandbox_idle_evict_orgs", names[listed])
    broker = sb.SandboxBroker(docker=daemon)  # type: ignore[arg-type]
    a, _ws = await _idle_a(broker)
    calls = len(daemon.calls)
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await broker.acquire()
    assert daemon.calls[calls:] == [], "the refusal sends no docker call, as before"
    assert not a.removed and set(daemon.box.values()) == {ORG}
    await broker.stop()


async def test_an_idle_container_of_another_org_goes_and_the_new_org_starts(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI points 2 and 3. Org A is idle, so org B's start removes A's
    container, and the daemon holds only B at B's run. A's files stay on the
    host. A's next step refuses while B holds the box, never runs on the
    removed container, and later starts a fresh container that holds A's
    files again. Mutation: keep the raise of ``ONE_ORG_BUSY`` in ``_claim``
    -> red (B is busy)."""
    a, ws_a = await _idle_a(multi)
    with bound_run(ORG_B, thread="t-b"):
        b = await multi.acquire()
    assert b.org == ORG_B and a.removed
    assert a.container_id in daemon.removals()
    assert set(daemon.box.values()) == {ORG_B}
    assert (ws_a / "keep.txt").read_text(encoding="utf-8") == "from A"
    with bound_run(ORG, thread="t-a"):
        with pytest.raises(sb.SandboxRefused, match="stopped"):
            await multi.exec(a, "true", 5)
        with pytest.raises(sb.SandboxBusy, match="one organization"):
            await multi.acquire()
    await multi.release(b)
    with bound_run(ORG, thread="t-a"):
        again = await multi.acquire()
        await multi.exec(again, "true", 5)
    assert again is not a and again.container_id != a.container_id
    assert _has_file(daemon.fs[again.name], "keep.txt", b"from A")
    assert set(daemon.box.values()) == {ORG}
    await multi.stop()


async def test_a_compute_start_frees_the_box_of_idle_containers(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon, monkeypatch: pytest.MonkeyPatch,
    remote_tools: dict[str, Any],
) -> None:
    """SBX-MULTI point 2, the compute target. Mutation: keep the raise of
    ``ONE_ORG_BUSY`` in ``_compute_claim`` -> red."""
    s = remote_tools["settings"]
    monkeypatch.setattr(s, "maf_coding_scope", "code_task:*,tools:*,compute:*")
    monkeypatch.setattr(s, "compute_run_orgs", f"{ORG},{ORG_B}")
    a, _ws = await _idle_a(multi)
    handle = await _compute_started(multi, ORG_B, "t-compute")
    assert handle.remote and a.removed
    assert set(daemon.box.values()) == {ORG_B}
    await multi.stop()


async def test_a_tools_start_frees_the_box_of_an_idle_tools_container(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 2, the hard case: a warm ``tools`` container of org A,
    between two steps, with no grant. Its ``<tool-data>`` stays on the host.
    Mutation: drop ``TOOLS_TARGET`` handles from the eviction -> red."""
    with bound_run(ORG, thread=_tool_thread()):
        data = _seed_tool_data(sb.read_tool_binding())
        a = await multi.acquire_tool()
        await multi.exec(a, "true", 5)
        await multi.release_tool(a)
    with bound_run(ORG_B, thread=_tool_thread()):
        b = await multi.acquire_tool()
    assert b.org == ORG_B and a.removed
    assert (data / "pkg" / "main.py").read_bytes() == b"print('tool')\n"
    await multi.release_tool(b)
    await multi.stop()


async def test_a_tools_container_that_holds_a_grant_is_not_idle(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 2. A grant lives until the run ends, so a container
    that holds one is not idle, and org B refuses. The grant, its network and
    the proxy file stay. Two clauses refuse here: ``handle.egress is None`` of
    ``_evictable``, and the live grant clause of ``_eviction_blocked``.
    Mutation: drop both -> red. One of the two alone stays green here. The
    next two tests each fence one clause."""
    with bound_run(ORG, thread=_tool_thread()):
        a, grant = await _granted_tool(multi)
        await multi.release_tool(a)
    with bound_run(ORG_B, thread=_tool_thread()), pytest.raises(sb.SandboxBusy):
        await multi.acquire_tool()
    assert not a.removed and a.egress is grant
    assert daemon.networks[grant.network]["org"] == ORG
    assert list(daemon.grants_in_proxy()) == [grant.key]
    await multi.stop()


@pytest.mark.parametrize("mark", ["grant", "starting", "socket", "removed", "unregistered"])
async def test_each_other_mark_alone_makes_a_handle_not_idle(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon, mark: str,
) -> None:
    """SBX-MULTI point 2. The broker sets and clears these marks together with
    another mark that also refuses. So no flow of the broker shows one of them
    alone, and this test asks ``_evictable`` directly. Mutation, one for each
    case, in ``_evictable``: drop ``handle.egress is None`` (grant), ``not
    handle.starting`` (starting), ``not handle.lease`` (socket), ``not
    handle.removed`` (removed) or the ``_live`` check (unregistered) -> that
    case is red."""
    a, _ws = await _idle_a(multi)
    assert multi._evictable(a), "the handle is idle before the mark"
    if mark == "grant":
        a.egress = _grant_of(ORG)
    elif mark == "starting":
        a.starting = True
    elif mark == "socket":
        a.lease = "lease-1"
    elif mark == "removed":
        a.removed = True
    else:
        del multi._live[a.name]
    assert not multi._evictable(a)
    await multi.stop()


def _grant_of(org: str) -> sb.EgressGrant:
    """A grant of *org* that no flow of the broker made."""
    return sb.EgressGrant(
        token="t", org=org, run="r-old", agent="agent", approver="a@example.test",
        hosts=(sb.DOOR_HOST,), expires_at=0.0, network="mtr-egress-old",
    )


async def test_a_live_grant_of_another_org_alone_blocks_the_eviction(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 3. The broker holds a grant of org A that no handle
    carries, and the handle of A is idle. Org B refuses and removes nothing.
    Mutation: drop the ``self._grants`` clause of ``_eviction_blocked`` ->
    red."""
    a, _ws = await _idle_a(multi)
    grant = _grant_of(ORG)
    multi._grants[grant.key] = grant
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await multi.acquire()
    assert not a.removed and daemon.removals() == []
    multi._grants.clear()
    await multi.stop()


@pytest.mark.parametrize("state", ["lease", "lock", "build", "failed"])
async def test_a_container_that_is_not_idle_keeps_the_box(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon, state: str,
) -> None:
    """SBX-MULTI points 2 and 5. A lease, the dir lock (an exec, a copy or a
    host file call), a tool build that holds the container, or a failed
    start: each keeps org A's container, and org B refuses as today, with no
    removal. Mutation, one for each case, in ``_evictable``: drop
    ``handle.leases == 0`` (lease), ``not handle.lock.locked()`` (lock), the
    ``_tool_builds`` check (build) or ``not handle.failed`` (failed) -> that
    case is red."""
    thread = _tool_thread()
    with bound_run(ORG, thread=thread):
        if state == "build":
            a = await multi.acquire_tool()
            await multi.release(a)  # the lease goes, the build stays
        else:
            a = await multi.acquire()
            if state != "lease":
                await multi.release(a)
    if state == "lock":
        await a.lock.acquire()
    if state == "failed":
        a.failed = True
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await asyncio.wait_for(multi.acquire(), WAIT_S)
    assert daemon.removals() == [] and not a.removed
    if state == "lock":
        a.lock.release()
    await multi.stop()


async def test_an_unconfirmed_removal_refuses_at_the_admit(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 3. The daemon answers the ``rm -f`` with success and
    keeps the container. The daemon read of ``_remote_org_admit`` stays the
    last gate, so org B refuses and never runs. Mutation: skip the daemon
    read of ``_remote_org_admit`` -> red (a violation at B's run)."""
    a, _ws = await _idle_a(multi)
    daemon.rm_lies = 1
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await multi.acquire()
    assert set(daemon.box.values()) == {ORG} and a.removed
    assert len(daemon.sandbox_runs()) == 1
    await multi.stop()


async def test_a_failed_removal_refuses_even_when_the_listing_lags(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 3. The ``rm -f`` fails, and the admit read does not
    show the container yet. The orphan record refuses the start. The reaper
    then removes the orphan, and org B starts. Mutation: drop both
    ``_eviction_blocked`` checks of the start -> red (a violation)."""
    a, _ws = await _idle_a(multi)
    daemon.fail_rm = 1
    daemon.hidden.add(a.container_id)
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await multi.acquire()
    assert multi._remote_orphans and set(daemon.box.values()) == {ORG}
    assert len(daemon.sandbox_runs()) == 1
    await multi.reap_once()
    with bound_run(ORG_B, thread="t-b"):
        b = await multi.acquire()
    assert set(daemon.box.values()) == {ORG_B} and b.org == ORG_B
    await multi.stop()


@pytest.mark.parametrize("leak", ["network", "read"])
async def test_an_egress_network_of_the_old_org_refuses_the_start(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon, leak: str,
) -> None:
    """SBX-MULTI point 3. An egress network of org A that no grant of this
    broker knows is still on the box, or the network read fails. Org B
    refuses, so the proxy never serves B while it holds a network of A.
    Mutation: drop the network read of ``_confirm_eviction`` -> red."""
    a, _ws = await _idle_a(multi)
    if leak == "network":
        daemon.networks["mtr-egress-old"] = {"org": ORG, "run": "r-old"}
    else:
        daemon.net_ls_rc = 1
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await multi.acquire()
    assert a.removed and daemon.box == {}
    assert len(daemon.sandbox_runs()) == 1
    await multi.stop()


async def test_a_stale_grant_or_a_network_orphan_blocks_the_eviction(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 3. A network orphan, a late start or a remote orphan
    may hold data of org A that no handle shows. The claim then drops
    nothing. Mutation: return False from ``_eviction_blocked`` -> red."""
    a, _ws = await _idle_a(multi)
    for name, value in (
        ("_network_orphans", {"mtr-egress-x"}), ("_remote_orphans", {"cid-x"}),
        ("_late_starts", {"start:x": 1e12}),
    ):
        saved = getattr(multi, name)
        setattr(multi, name, value)
        with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy):
            await multi.acquire()
        setattr(multi, name, saved)
        assert not a.removed, name
    await multi.stop()


async def test_a_step_of_the_old_org_during_the_removal_refuses(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 4. Org A's exec and A's new start arrive while A's
    container is being removed. The exec refuses on the removed handle, and
    the start refuses, because B's start is in flight. Mutation: let
    ``_require_live`` pass a removed handle -> red."""
    a, _ws = await _idle_a(multi)
    daemon.block_rm = asyncio.Event()

    async def start_b() -> sb.SandboxHandle:
        with bound_run(ORG_B, thread="t-b"):
            return await multi.acquire()

    started = asyncio.create_task(start_b())
    await asyncio.wait_for(
        until(lambda: daemon.removals(), "the removal of A must be in flight"), WAIT_S,
    )
    with bound_run(ORG, thread="t-a"):
        with pytest.raises(sb.SandboxRefused):
            await asyncio.wait_for(multi.exec(a, "true", 5), WAIT_S)
        with pytest.raises(sb.SandboxBusy, match="one organization"):
            await asyncio.wait_for(multi.acquire(), WAIT_S)
    daemon.block_rm.set()
    b = await asyncio.wait_for(started, WAIT_S)
    assert b.org == ORG_B and set(daemon.box.values()) == {ORG_B}
    assert len(daemon.sandbox_runs()) == 2
    await multi.stop()


async def test_two_orgs_that_evict_at_once_give_one_start(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 4. Org B and org C both find org A idle. One claim
    takes the box. The other claim sees a start in flight, and it refuses
    while the removal of A still waits. Either org can claim first. Mutation:
    drop both ``handle.leases == 0`` and ``not handle.starting`` from
    ``_evictable`` -> red, because the second claim then drops the first
    start and waits too. One of the two alone stays green, because a start in
    flight has both marks."""
    await _idle_a(multi)
    gate = daemon.block_rm = asyncio.Event()

    async def start(org: str) -> Any:
        with bound_run(org, thread=f"t-{org[:2]}"):
            return await multi.acquire()

    tasks = [asyncio.create_task(start(ORG_B)), asyncio.create_task(start(ORG_C))]
    try:
        await asyncio.wait_for(
            until(lambda: daemon.removals(), "a removal must be in flight"), WAIT_S,
        )
        refused, waiting = await asyncio.wait(
            tasks, timeout=WAIT_S, return_when=asyncio.FIRST_COMPLETED,
        )
        assert len(refused) == 1, "one start must refuse at its claim"
        assert isinstance(refused.pop().exception(), sb.SandboxBusy)
        gate.set()
        won = await asyncio.wait_for(waiting.pop(), WAIT_S)
        assert won.org in {ORG_B, ORG_C} and not won.removed
        assert len(daemon.sandbox_runs()) == 2
        assert set(daemon.box.values()) == {won.org}
    finally:
        gate.set()
        await asyncio.wait(tasks, timeout=WAIT_S)
        await asyncio.wait_for(multi.stop(), WAIT_S)


async def test_a_start_in_flight_is_never_evicted(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 4. Org A's ``docker run`` is in flight. Org B refuses
    and removes nothing. Mutation: drop both ``handle.leases == 0`` and ``not
    handle.starting`` from ``_evictable`` -> red. One of the two alone stays
    green here, because a start in flight has both marks.
    ``test_each_other_mark_alone_makes_a_handle_not_idle[starting]`` fences
    ``not handle.starting`` alone. Each wait has a limit, so a mutation fails
    and does not hang."""
    gate = daemon.block_run = asyncio.Event()

    async def start_a() -> sb.SandboxHandle:
        with bound_run(ORG, thread="t-a"):
            return await multi.acquire()

    started = asyncio.create_task(start_a())
    try:
        await asyncio.wait_for(
            until(lambda: daemon.sandbox_runs(), "A's docker run must be in flight"), WAIT_S,
        )
        with bound_run(ORG_B, thread="t-b"), pytest.raises(
            sb.SandboxBusy, match="one organization",
        ):
            await asyncio.wait_for(multi.acquire(), WAIT_S)
        gate.set()
        a = await asyncio.wait_for(started, WAIT_S)
        assert not a.removed and daemon.removals() == []
    finally:
        gate.set()
        await asyncio.wait([started], timeout=WAIT_S)
        await asyncio.wait_for(multi.stop(), WAIT_S)


@pytest.mark.parametrize("path", ["mounted", "compute"])
async def test_a_start_that_fails_before_the_confirm_still_removes_the_evicted(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon, monkeypatch: pytest.MonkeyPatch,
    remote_tools: dict[str, Any], path: str,
) -> None:
    """SBX-MULTI point 3. The claim of org B drops the idle handle of org A.
    Then B's start fails before ``_confirm_eviction``. The failure path still
    removes A's container, because no registry holds it now. Mutation: remove
    the ``_remove_evicted`` call from ``_abandon`` (mounted) or from
    ``_compute_drop`` (compute) -> that case is red."""
    s = remote_tools["settings"]
    monkeypatch.setattr(s, "maf_coding_scope", "code_task:*,tools:*,compute:*")
    monkeypatch.setattr(s, "compute_run_orgs", f"{ORG},{ORG_B}")
    a, _ws = await _idle_a(multi)

    def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("the start fails here")

    if path == "mounted":
        monkeypatch.setattr(multi, "_record_dir", boom)
    else:
        monkeypatch.setattr(sb, "build_run_argv", boom)
    with bound_run(ORG_B, thread="t-b"), pytest.raises(RuntimeError, match="fails here"):
        if path == "mounted":
            await asyncio.wait_for(multi.acquire(), WAIT_S)
        else:
            await asyncio.wait_for(
                multi.run_compute({"main.py": b"print(1)"}, timeout_s=5), WAIT_S,
            )
    await asyncio.wait_for(multi.settle(), WAIT_S)
    assert a.removed and a.container_id in daemon.removals()
    assert daemon.box == {} and len(daemon.sandbox_runs()) == 1
    await multi.stop()


@pytest.mark.parametrize("path", ["mounted", "compute"])
async def test_a_grant_of_another_org_after_the_confirm_still_refuses_at_the_gate(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon, monkeypatch: pytest.MonkeyPatch,
    remote_tools: dict[str, Any], path: str,
) -> None:
    """SBX-MULTI point 3 (review P2, 2026-12-10). The eviction is confirmed,
    and then, before the start gate, a grant of org A appears. The second
    ``_eviction_blocked`` check under the gate refuses B, and no ``docker
    run`` of B goes. Mutation: delete that check in ``_start`` (mounted) or in
    ``_compute_start`` (compute) -> that case is red."""
    s = remote_tools["settings"]
    monkeypatch.setattr(s, "maf_coding_scope", "code_task:*,tools:*,compute:*")
    monkeypatch.setattr(s, "compute_run_orgs", f"{ORG},{ORG_B}")
    await _idle_a(multi)
    runs_before = len(daemon.sandbox_runs())
    confirm = multi._confirm_eviction
    grant = _grant_of(ORG)

    async def confirm_then_grant(handle: Any) -> None:
        await confirm(handle)
        multi._grants[grant.key] = grant

    monkeypatch.setattr(multi, "_confirm_eviction", confirm_then_grant)
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        if path == "mounted":
            await asyncio.wait_for(multi.acquire(), WAIT_S)
        else:
            await asyncio.wait_for(
                multi.run_compute({"main.py": b"print(1)"}, timeout_s=5), WAIT_S,
            )
    assert len(daemon.sandbox_runs()) == runs_before
    multi._grants.clear()
    await asyncio.wait_for(multi.settle(), WAIT_S)
    await asyncio.wait_for(multi.stop(), WAIT_S)


async def test_after_a_restart_a_container_no_registry_knows_still_refuses(
    multi: sb.SandboxBroker, daemon: OneOrgDaemon,
) -> None:
    """SBX-MULTI point 4. A new broker finds a container of org A on the box
    that no registry knows. The eviction never removes it, and the admit
    refuses org B. Mutation: let the eviction remove labelled containers by
    a daemon read -> red (a removal)."""
    daemon.box["cid-before-restart"] = ORG
    with bound_run(ORG_B, thread="t-b"), pytest.raises(sb.SandboxBusy, match="one organization"):
        await multi.acquire()
    assert daemon.removals() == [] and daemon.sandbox_runs() == []
    await multi.stop()


# ═════════════════════════ the real-Docker half ═════════════════════════════

DOCKER_ORG = f"eeeeeeee-0000-0000-0000-{uuid.uuid4().hex[:12]}"


def _docker(*args: str, host: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DOCKER_HOST": host}
    env.pop("DOCKER_CONTEXT", None)
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout,
        encoding="utf-8", errors="replace", env=env,
    )


def _test_host() -> str:
    """The daemon of the Docker half. ``SANDBOX_REMOTE_TEST_DOCKER_HOST`` names a
    second daemon. With none, the same daemon by its explicit address."""
    given = os.environ.get("SANDBOX_REMOTE_TEST_DOCKER_HOST", "").strip()
    if given:
        return given
    return "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"


@pytest.fixture
async def remote(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, coding_sandbox_image: str,  # noqa: F811
) -> Any:
    host = _test_host()
    values = configure_env(monkeypatch, tmp_path)
    s = values["settings"]
    monkeypatch.setattr(s, "sandbox_image", coding_sandbox_image)
    monkeypatch.setattr(s, "maf_coding_scope", "code_task:*")
    monkeypatch.setattr(s, "acb_env", "dev")
    monkeypatch.setattr(s, "sandbox_backend", "docker-remote")
    monkeypatch.setattr(s, "sandbox_docker_host", host)
    monkeypatch.setattr(
        s, "sandbox_runtime", os.environ.get("SANDBOX_REMOTE_TEST_RUNTIME", "runc"),
    )
    monkeypatch.setattr(sb, "_process_ids", _REAL_PROCESS_IDS)
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    broker = sb.SandboxBroker()
    values.update(broker=broker, host=host)
    try:
        yield values
    finally:
        await broker.settle()
        await broker.stop()
        left = _docker(
            "ps", "-aq", "--filter", f"label=metorite.org={DOCKER_ORG}", host=host,
        ).stdout.split()
        if left:
            _docker("rm", "-f", *left, host=host)


@pytest.mark.sandbox_docker
async def test_docker_the_remote_path_moves_files_through_the_daemon(remote: dict[str, Any]) -> None:
    broker, host = remote["broker"], remote["host"]
    assert await broker.probe_docker(), f"the daemon at {sb.redact_docker_host(host)} did not answer"
    with bound_run(DOCKER_ORG, thread="t-remote") as ws:
        (ws / "agent-data").mkdir()
        (ws / "agent-data" / "in.txt").write_text("hello from the host\n")
        (ws / "agent-data" / "gone.txt").write_text("delete me\n")
        (ws / ".git").mkdir()
        (ws / ".git" / "config").write_text("url = https://x-token:secret@h\n")
        handle = await broker.acquire()
        inspect = _docker("inspect", "--format", "{{json .Mounts}}|{{json .HostConfig.Tmpfs}}",
                          handle.container_id, host=host)
        assert inspect.returncode == 0, inspect.stderr
        mounts, tmpfs = inspect.stdout.strip().split("|", 1)
        assert json.loads(mounts) in ([], None), f"a remote container mounts nothing: {mounts}"
        assert "/workspace" in json.loads(tmpfs)

        result = await broker.exec(
            handle,
            "cat agent-data/in.txt; test -e .git || echo no-git; "
            "mkdir -p outputs && printf out > outputs/o.txt; rm agent-data/gone.txt; "
            "ln -s /etc/passwd outputs/link; mkdir -p .local/b && printf '#!/bin/sh\\necho ran\\n' "
            "> .local/b/t && chmod +x .local/b/t && .local/b/t",
            60,
        )
        assert result.exit_code == 0, result.output
        assert "hello from the host" in result.output
        assert "no-git" in result.output
        assert "ran" in result.output, "the workspace tmpfs must allow exec"
        assert result.message == ""
        assert (ws / "outputs" / "o.txt").read_text() == "out"
        assert not (ws / "agent-data" / "gone.txt").exists()
        assert not (ws / "outputs" / "link").exists()
        assert "secret" in (ws / ".git" / "config").read_text()

        second = await broker.exec(handle, "cat outputs/o.txt", 30)
        assert second.output.strip() == "out", "a second command sees the first one's files"
        await broker.release(handle)
        assert await broker.end_run() is True
        await broker.settle()
    gone = _docker("ps", "-aq", "--filter", f"label=metorite.start={handle.start_id}", host=host)
    assert gone.stdout.strip() == "", "the remote container outlived its run"


@pytest.mark.sandbox_docker
async def test_docker_a_name_that_cannot_come_back_never_touches_the_host(
    remote: dict[str, Any],
) -> None:
    r"""Review P1 with real GNU tar. The container writes ``a\b`` beside the
    host's real ``a/b``, and a name with the byte 0xE9. Neither reaches the
    host, and the real ``a/b`` keeps its bytes. A UTF-8 name goes in and
    comes back as itself."""
    broker, host = remote["broker"], remote["host"]
    with bound_run(DOCKER_ORG, thread="t-names") as ws:
        (ws / "a").mkdir()
        (ws / "a" / "b").write_bytes(b"real")
        (ws / "café.txt").write_bytes(b"cafe")
        handle = await broker.acquire()
        # Raw strings: `\b` and `\351` must reach bash as text, so that
        # bash makes the backslash name and the byte 0xE9.
        result = await broker.exec(
            handle,
            r"printf x > 'a\b'; printf y > " + r'"$(printf ' + r"'lat\351.txt')" + '"; '
            "printf z > a/new.txt; printf n > naïve.txt; cat café.txt; "
            r"ls -b",
            30,
        )
        assert result.exit_code == 0, result.output
        assert "lat\\351.txt" in result.output and "a\\\\b" in result.output, result.output
        assert result.message == "", result.message
        assert "cafe" in result.output, "a UTF-8 name goes in as itself"
        assert (ws / "a" / "b").read_bytes() == b"real"
        assert (ws / "a" / "new.txt").read_bytes() == b"z"
        assert (ws / "naïve.txt").read_bytes() == b"n", "a UTF-8 name comes back as itself"
        assert not [p for p in ws.rglob("*") if "lat" in p.name or "\\" in p.name]
        second = await broker.exec(handle, "cat a/b", 30)
        assert second.output.strip() == "real", "the real a/b still goes in whole"
        await broker.release(handle)
        assert await broker.end_run() is True
        await broker.settle()
    gone = _docker("ps", "-aq", "--filter", f"label=metorite.start={handle.start_id}", host=host)
    assert gone.stdout.strip() == ""


# ── SBX-15c on a real daemon ────────────────────────────────────────────────


class _OwnOrgCLI(sb.DockerCLI):
    """The real CLI, with two changes for a test on a shared daemon.

    The sweep sees only the containers of ``DOCKER_ORG``, so it never removes
    a sandbox of another session on this daemon. ``fail_rm`` refuses that many
    ``rm -f`` calls, as a dropped ssh link does. ``late_run`` makes each
    ``docker run`` time out before it reaches the daemon, and keeps its labels.
    """

    def __init__(self) -> None:
        self.fail_rm = 0
        self.late_run = False
        self.labels: dict[str, str] = {}

    async def run(
        self, args: Sequence[str], *, timeout: float, stdin: bytes | None = None,
    ) -> sb.DockerResult:
        argv = list(args)
        if argv == ["ps", "-aq", "--filter", f"label={sb.LABEL_SANDBOX}=1"]:
            argv += ["--filter", f"label={sb.LABEL_ORG}={DOCKER_ORG}"]
        if argv[:2] == ["rm", "-f"] and self.fail_rm:
            self.fail_rm -= 1
            return sb.DockerResult(1, "", "error during connect: ssh: connection reset")
        if argv[:1] == ["run"] and self.late_run:
            self.labels = dict(v.split("=", 1) for v in flag_values(argv, "--label"))
            return sb.DockerResult(-1, "", "docker run timed out", timed_out=True)
        return await super().run(argv, timeout=timeout, stdin=stdin)


def _labelled(host: str, image: str, labels: dict[str, str]) -> str:
    made = _docker(
        "create", *[f"--label={k}={v}" for k, v in labels.items()], image, "true", host=host,
    )
    assert made.returncode == 0, made.stderr
    return made.stdout.strip()


def _exists(host: str, cid: str) -> bool:
    return _docker("ps", "-aq", "--no-trunc", "--filter", f"id={cid}", host=host).stdout.strip() != ""


@pytest.mark.sandbox_docker
async def test_docker_the_stderr_of_collect_is_scrubbed_on_a_real_daemon(
    remote: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SBX-15c fix 1 through real pipes: a container writes the daemon address,
    a path of this box's home and a key to its stderr."""
    host = remote["host"]
    monkeypatch.setenv("HOME", "/home/acb")
    script = f"echo {host} /home/acb/.ssh/k sk-ant-api03-abcdefghijklmnopqrstuvwx >&2; echo out"
    got = await sb.DockerCLI().collect(
        ["run", "--rm", f"--label={sb.LABEL_ORG}={DOCKER_ORG}", "--network=none",
         remote["settings"].sandbox_image, "sh", "-c", script],
        timeout=120, cap=1 << 20,
    )
    assert got.rc == 0, got.stderr
    err = got.stderr.decode("utf-8")
    assert host not in err and "/home/acb" not in err and "sk-ant-api03" not in err, err
    assert sb.redact_docker_host(host) in err
    assert "(host path)/.ssh/k" in err and "(secret)" in err
    assert got.stdout == b"out\n"


@pytest.mark.sandbox_docker
async def test_docker_a_failed_sweep_removal_is_reaped_on_a_real_daemon(
    remote: dict[str, Any],
) -> None:
    """SBX-15c fix 2: the sweep's ``rm -f`` fails, and the reaper removes the
    container from the real daemon."""
    host, image = remote["host"], remote["settings"].sandbox_image
    cid = _labelled(host, image, {sb.LABEL_SANDBOX: "1", sb.LABEL_ORG: DOCKER_ORG})
    cli = _OwnOrgCLI()
    broker = sb.SandboxBroker(docker=cli)
    cli.fail_rm = 1
    assert await broker.sweep() == 0, "a failed removal removed nothing"
    assert _exists(host, cid), "the failed removal left the container"
    assert any(cid.startswith(o) for o in broker._remote_orphans)
    await broker.reap_once()
    assert not _exists(host, cid) and not broker._remote_orphans
    await broker.stop()


@pytest.mark.sandbox_docker
async def test_docker_a_container_made_after_a_run_timeout_is_reaped_on_a_real_daemon(
    remote: dict[str, Any],
) -> None:
    """SBX-15c fix 3: the daemon makes the container after the cleanup lookup.
    The next reaper tick finds it by its start label on the real daemon."""
    host, image = remote["host"], remote["settings"].sandbox_image
    cli = _OwnOrgCLI()
    cli.late_run = True
    broker = sb.SandboxBroker(docker=cli)
    with bound_run(DOCKER_ORG, thread="t-late"), pytest.raises(sb.SandboxUnavailable):
        await broker.acquire()
    start = cli.labels[sb.LABEL_START]
    assert f"start:{start}" in broker._remote_orphans
    cid = _labelled(host, image, cli.labels)
    await broker.reap_once()
    assert not _exists(host, cid), "the late container outlived the reaper tick"
    assert not broker._remote_orphans and not broker._late_starts
    await broker.stop()

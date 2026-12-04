"""BH-3a — the broker socket, compute only, dark (``box_hardening.md`` §5 BH-3).

The gateway sends a compute run to the broker unit through a Unix socket.
The server (``orchestrator.sandbox_broker_server``) wraps the broker, and the
client (``orchestrator.sandbox_broker_client``) starts no process. Here the
server runs on a short tmp socket, over the fake Docker of the broker fences.

What breaks this fence: the empty setting stops being the in-process path.
The socket result differs from the in-process result. The gateway in socket
mode starts a ``docker`` child, starts a container or sweeps. A peer uid off
the list gets in. A frame over the cap, an unknown verb, an extra key, an
empty org or ``*`` reaches Docker. The server trusts the gateway's org. An
error kind comes back as another class. A down server gives anything but
``SandboxUnavailable``, or the gateway falls back to its own broker. A client
that leaves keeps its container. The server does not sweep once at its start.

BH-3b (task 5067) adds the verbs of the ``tools`` target. What breaks it: the
tools cycle through the socket gives another result, other Docker calls,
another copy in or other removals than in process. The gateway starts a
``docker`` child, a container or a reaper for it. The server takes a working
dir outside the sandbox roots or of another org, a mount, an unknown lease or
the lease of another org, or an org off its own settings, before Docker. An
error that is not a sandbox error comes back as one. A full server queues a
connection instead of ``busy``.

Tasks 5066 and 5067, parent task 579.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import struct
import sys
import tempfile
from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
import structlog
from orchestrator import sandbox_broker as sb
from orchestrator import sandbox_broker_client as client
from orchestrator.sandbox_broker_server import BrokerServer

from tests.unit._sandbox_broker_fakes import bound_run, configure_env, until
from tests.unit.test_sandbox_broker_compute import ComputeDocker, _Undone

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="the broker socket is a Unix socket",
)

ORG = "cccccccc-0000-0000-0000-00000000000c"
OTHER = "cccccccc-0000-0000-0000-00000000000d"
MAIN = b"print('hi')\n"
FILES = {"main.py": MAIN, "inputs/tr_0123abcd.txt": b"x,y\n1,2\n"}


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    e = configure_env(monkeypatch, tmp_path)
    e["settings"] = _Undone(e["settings"], monkeypatch)
    e["settings"].maf_coding_scope = "code_task:*,app_builder:*,compute:*"
    e["settings"].compute_run_orgs = ORG
    e["settings"].acb_env = "dev"
    e["settings"].sandbox_broker_socket = ""
    e["settings"].sandbox_broker_peer_uids = ""
    return e


@pytest.fixture
def sock_path() -> Iterator[str]:
    """A short path: a Unix socket path has a limit of about 100 bytes."""
    folder = tempfile.mkdtemp(prefix="bh3a-", dir="/tmp")
    try:
        yield os.path.join(folder, "broker.sock")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def docker() -> ComputeDocker:
    return ComputeDocker()


def _fixed_clock(broker: sb.SandboxBroker) -> sb.SandboxBroker:
    broker._clock = lambda: 0.0
    return broker


@pytest.fixture
async def served(
    env: dict[str, Any], docker: ComputeDocker, sock_path: str,
) -> AsyncIterator[BrokerServer]:
    broker = _fixed_clock(sb.SandboxBroker(docker=docker))  # type: ignore[arg-type]
    server = BrokerServer(sock_path, broker=broker)
    await server.start()
    await until(
        lambda: broker._startup is not None and broker._startup.done(),
        "the startup sweep must end",
    )
    try:
        yield server
    finally:
        await server.close()


def _scrub_start(argv: Sequence[str]) -> list[str]:
    """An argv with the start id taken out: each start has a new one."""
    return [a for a in argv if not a.startswith(f"{sb.LABEL_START}=")]


def _container_calls(docker: ComputeDocker) -> list[list[str]]:
    return [_scrub_start(c) for c in docker.calls if c[0] in ("run", "exec")]


async def _raw(path: str, payload: bytes) -> dict[str, Any]:
    """Send raw bytes, and read the one reply frame."""
    reader, writer = await asyncio.open_unix_connection(path)
    try:
        writer.write(payload)
        await writer.drain()
        return await client.read_frame(reader, cap=client.REPLY_MAX_BYTES)
    finally:
        writer.close()


def _compute_request(**override: Any) -> dict[str, Any]:
    request: dict[str, Any] = {
        "verb": "compute_run", "org": ORG, "member": "m@example.com", "thread": "t-1",
        "files": client.encode_files({"main.py": MAIN}), "timeout_s": 5,
    }
    request.update(override)
    return request


# ── 1. the empty setting is the in-process path ─────────────────────────────


def test_the_settings_ship_dark() -> None:
    from acb_common.settings import Settings

    fields = Settings.model_fields
    assert fields["sandbox_broker_socket"].default == ""
    assert fields["sandbox_broker_peer_uids"].default == ""


async def test_the_empty_setting_keeps_the_in_process_path(
    env: dict[str, Any], docker: ComputeDocker, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Criterion 1. The module seam runs the run in this process, and the
    startup sweep runs here. The existing suites run with no edit."""
    broker = sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]
    monkeypatch.setattr(sb, "_BROKER", broker)

    async def no_client(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the empty setting must not use the client")

    monkeypatch.setattr(client, "run_compute", no_client)
    assert sb.broker_socket_path() == ""
    with bound_run(ORG):
        result = await sb.run_compute({"main.py": MAIN}, timeout_s=5)
    assert result.exit_code == 0 and docker.execs_of("python")
    sb.start_sandbox_broker()
    assert broker._startup is not None
    await broker._startup
    await broker.settle()
    await broker.stop()


# ── 2. the socket result equals the in-process result ───────────────────────


async def test_compute_run_through_the_socket_equals_the_in_process_run(
    served: BrokerServer, docker: ComputeDocker,
) -> None:
    """Criterion 2. The same result, the same docker argv, the same input tar."""
    local_docker = ComputeDocker()
    local = _fixed_clock(sb.SandboxBroker(docker=local_docker))  # type: ignore[arg-type]
    with bound_run(ORG, thread="t-eq", member="m@example.com"):
        want = await local.run_compute(FILES, timeout_s=10)
        binding = sb.read_compute_binding()
    got = await client.run_compute(
        served.path, org=binding.org, member=binding.member, thread=binding.thread,
        files=FILES, timeout_s=10,
    )
    assert got == want
    assert got.files == {"result.csv": b"a,b\n1,2\n"}
    assert _container_calls(docker) == _container_calls(local_docker)
    assert docker.stdins == local_docker.stdins
    await served.broker.settle()
    await local.settle()
    assert docker.removals() == local_docker.removals() == ["cid-1"]


# ── 3. the gateway in socket mode starts no docker child ─────────────────────


async def test_in_socket_mode_the_gateway_starts_no_docker_child(
    served: BrokerServer, docker: ComputeDocker, env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Criterion 3. The server is in this process, but its broker is the fake,
    so any real ``docker`` child is the gateway's."""
    env["settings"].sandbox_broker_socket = served.path

    async def no_child(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the gateway side started a process in socket mode")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_child)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", no_child)
    gateway = sb.SandboxBroker()  # the real DockerCLI
    monkeypatch.setattr(sb, "_BROKER", gateway)
    with bound_run(ORG):
        result = await sb.run_compute({"main.py": MAIN}, timeout_s=5)
        with pytest.raises(sb.SandboxUnavailable):
            await gateway.acquire()
        # BH-3b: acquire_tool goes to the broker unit, and its settings name
        # no tools target, so it refuses before any Docker call.
        with pytest.raises(sb.SandboxRefused):
            await gateway.acquire_tool()
        with pytest.raises(sb.SandboxUnavailable):
            await gateway.grant_egress(None, "why", ["pypi.org"])  # type: ignore[arg-type]
        with pytest.raises(sb.SandboxUnavailable):
            await gateway.run_compute({"main.py": MAIN}, timeout_s=5)
    assert result.exit_code == 0 and result.stdout == "hi\n"
    assert docker.execs_of("python"), "the run must reach the server's broker"
    env["settings"].maf_coding_scope = f"projects:{ORG},compute:*"
    assert not gateway.covers(sb.PROJECTS_AGENT, ORG)
    assert not sb.covers(sb.PROJECTS_AGENT, ORG)
    sb.start_sandbox_broker()
    assert gateway._startup is None, "the gateway must not sweep in socket mode"
    assert gateway._compute_live == {} and gateway._live == {}


async def test_the_server_runs_in_process_with_the_socket_setting_set(
    served: BrokerServer, docker: ComputeDocker, env: dict[str, Any],
) -> None:
    """The broker unit reads the same setting, to know where to listen. Its
    own broker never becomes a client of itself."""
    env["settings"].sandbox_broker_socket = served.path
    assert not served.broker._client_mode()
    result = await client.run_compute(
        served.path, org=ORG, member="", thread="t-x", files={"main.py": MAIN}, timeout_s=5,
    )
    assert result.exit_code == 0


# ── 4. a peer uid off the list is refused ────────────────────────────────────


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="SO_PEERCRED is Linux")
async def test_a_peer_uid_that_is_not_allowed_is_refused(
    served: BrokerServer, docker: ComputeDocker, env: dict[str, Any],
) -> None:
    """Criterion 4. The log line names the uid."""
    me = os.getuid()
    before = list(docker.calls)
    env["settings"].sandbox_broker_peer_uids = str(me + 1)
    with structlog.testing.capture_logs() as logs:
        with pytest.raises(sb.SandboxRefused):
            await client.status(served.path)
        with pytest.raises(sb.SandboxRefused):
            await client.run_compute(
                served.path, org=ORG, member="", thread="t-1",
                files={"main.py": MAIN}, timeout_s=5,
            )
    refused = [e for e in logs if e["event"] == "sandbox_broker_server.peer_refused"]
    assert len(refused) == 2 and all(e["uid"] == me for e in refused)
    assert docker.calls == before
    env["settings"].sandbox_broker_peer_uids = "not-a-uid"
    with pytest.raises(sb.SandboxRefused):
        await client.status(served.path)
    env["settings"].sandbox_broker_peer_uids = f"{me + 1}, {me}"
    assert (await client.status(served.path))["serving"] is True


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="SO_PEERCRED is Linux")
async def test_the_default_peer_is_the_servers_own_uid(served: BrokerServer) -> None:
    from orchestrator.sandbox_broker_server import allowed_uids

    assert allowed_uids(sb.get_settings()) == frozenset({os.getuid()})
    status = await client.status(served.path)
    assert status["serving"] is True and status["compute_live"] == 0


# ── 5. refused before any Docker call ────────────────────────────────────────


def _frame(message: Any) -> bytes:
    import json

    body = json.dumps(message).encode("utf-8")
    return struct.pack(">I", len(body)) + body


@pytest.mark.parametrize(("label", "payload"), [
    ("over the cap", struct.pack(">I", client.REQUEST_MAX_BYTES + 1)),
    ("not an object", _frame(["compute_run"])),
    ("not json", struct.pack(">I", 3) + b"{x}"),
    ("unknown verb", _frame({"verb": "docker_run"})),
    ("no verb", _frame({"org": ORG})),
    ("extra key on status", _frame({"verb": "status", "image": "x"})),
    ("a docker argument", _frame(_compute_request(argv=["run", "-v", "/:/host", "x"]))),
    ("a mount", _frame(_compute_request(mounts=["/:/host"]))),
    ("a missing key", _frame({k: v for k, v in _compute_request().items() if k != "thread"})),
    ("empty org", _frame(_compute_request(org=""))),
    ("star org", _frame(_compute_request(org="*"))),
    ("org with a space", _frame(_compute_request(org=f"{ORG} x"))),
    ("org not text", _frame(_compute_request(org=7))),
    ("empty thread", _frame(_compute_request(thread=""))),
    ("bad base64", _frame(_compute_request(files={"main.py": "@@@"}))),
    ("a bad input name", _frame(_compute_request(
        files=client.encode_files({"main.py": MAIN, "../x.py": b"x"})))),
    ("timeout not a number", _frame(_compute_request(timeout_s="5"))),
    ("timeout a bool", _frame(_compute_request(timeout_s=True))),
])
async def test_a_bad_frame_is_refused_before_any_docker_call(
    label: str, payload: bytes, served: BrokerServer, docker: ComputeDocker,
) -> None:
    """Criterion 5. The sweep made the only calls, before the frame came."""
    before = list(docker.calls)
    reply = await _raw(served.path, payload)
    assert reply["ok"] is False and reply["error"] == "refused", label
    assert docker.calls == before, label
    assert served.broker._compute_live == {}


# ── 6. the server's own settings decide ─────────────────────────────────────


async def test_an_org_off_the_servers_settings_is_refused(
    served: BrokerServer, docker: ComputeDocker, env: dict[str, Any],
) -> None:
    """Criterion 6. The client is called straight, as a gateway that allowed
    the org would call it. The server's settings no longer name the org."""
    before = list(docker.calls)
    env["settings"].compute_run_orgs = OTHER
    with structlog.testing.capture_logs() as logs, pytest.raises(sb.SandboxRefused):
        await client.run_compute(
            served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
        )
    assert any(
        e["event"] == "sandbox_broker_server.org_refused" and e["org"] == ORG for e in logs
    )
    env["settings"].compute_run_orgs = ORG
    env["settings"].maf_coding_scope = "code_task:*"
    with pytest.raises(sb.SandboxRefused):
        await client.run_compute(
            served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
        )
    assert docker.calls == before


# ── 7. the error kinds come back as the same class ──────────────────────────


@pytest.mark.parametrize("cls", [sb.SandboxRefused, sb.SandboxBusy, sb.SandboxUnavailable])
async def test_each_error_kind_comes_back_as_the_same_class(
    cls: type[sb.SandboxError], served: BrokerServer, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Criterion 7."""
    async def fail(*_a: Any, **_k: Any) -> Any:
        raise cls("the broker said no")

    monkeypatch.setattr(served.broker, "run_compute_bound", fail)
    with pytest.raises(cls, match="the broker said no") as caught:
        await client.run_compute(
            served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
        )
    assert type(caught.value) is cls


async def test_another_error_in_the_server_is_failed_and_not_a_sandbox_error(
    served: BrokerServer, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BH-3b review P3 (a). In process, an error that is not a sandbox error
    reaches ``compute_run`` as it is, so the cap slot is not given back. The
    socket keeps that: the kind ``failed`` is :class:`BrokerRunFailed`.
    Mutation: map it to ``unavailable`` again -> red."""
    async def fail(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(served.broker, "run_compute_bound", fail)
    with pytest.raises(client.BrokerRunFailed) as caught:
        await client.run_compute(
            served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
        )
    assert not isinstance(caught.value, sb.SandboxError)
    assert "boom" not in str(caught.value), "the server's error text stays in the server"
    assert client.kind_of(RuntimeError()) == client.KIND_FAILED
    assert client.kind_of(sb.SandboxError("x")) == client.KIND_UNAVAILABLE


async def test_a_real_busy_and_a_real_failed_start_keep_their_class(
    served: BrokerServer, docker: ComputeDocker,
) -> None:
    served.broker._compute_live["held"] = sb.SandboxHandle(
        binding=sb.compute_binding_for(ORG, "", "t-held"), lock=asyncio.Lock(),
    )
    with pytest.raises(sb.SandboxBusy):
        await client.run_compute(
            served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
        )
    served.broker._compute_live.clear()
    docker.fail_run = True
    with pytest.raises(sb.SandboxUnavailable):
        await client.run_compute(
            served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
        )


async def test_a_server_that_is_down_gives_unavailable_and_no_fallback(
    env: dict[str, Any], sock_path: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Criterion 7. No socket file, and then a socket file that no one serves.
    The gateway's own broker runs nothing."""
    local_docker = ComputeDocker()
    gateway = sb.SandboxBroker(docker=local_docker)  # type: ignore[arg-type]
    monkeypatch.setattr(sb, "_BROKER", gateway)
    env["settings"].sandbox_broker_socket = sock_path
    with pytest.raises(sb.SandboxUnavailable):
        await client.status(sock_path)
    with bound_run(ORG), pytest.raises(sb.SandboxUnavailable):
        await sb.run_compute({"main.py": MAIN}, timeout_s=5)
    import socket

    dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        dead.bind(sock_path)  # bound, never listening
        with bound_run(ORG), pytest.raises(sb.SandboxUnavailable):
            await sb.run_compute({"main.py": MAIN}, timeout_s=5)
    finally:
        dead.close()
    assert local_docker.calls == [] and gateway._compute_live == {}


async def test_a_closed_server_gives_unavailable(
    env: dict[str, Any], docker: ComputeDocker, sock_path: str,
) -> None:
    server = BrokerServer(sock_path, broker=sb.SandboxBroker(docker=docker))  # type: ignore[arg-type]
    await server.start()
    assert (await client.status(sock_path))["serving"] is True
    await server.close()
    assert not os.path.exists(sock_path)
    with pytest.raises(sb.SandboxUnavailable):
        await client.status(sock_path)


# ── 8. a client that leaves gets its container removed ──────────────────────


async def test_the_server_removes_the_container_when_the_client_leaves(
    served: BrokerServer, docker: ComputeDocker,
) -> None:
    """Criterion 8."""
    gate = asyncio.Event()

    async def hang(args: Sequence[str], *, timeout: float, cap: int) -> sb.CollectResult:
        docker.calls.append(list(args))
        if "python" in args:
            await gate.wait()
        return sb.CollectResult(0, b"", b"", False, False)

    docker.collect = hang  # type: ignore[method-assign]
    _reader, writer = await asyncio.open_unix_connection(served.path)
    with structlog.testing.capture_logs() as logs:
        writer.write(client.encode_frame(_compute_request(), cap=client.REQUEST_MAX_BYTES))
        await writer.drain()
        await until(lambda: bool(docker.execs_of("python")), "the script must start")
        writer.close()
        await until(lambda: docker.removals() == ["cid-1"], "the server must remove the container")
        await until(lambda: served.broker._compute_live == {}, "the slot must be free")
    assert any(e["event"] == "sandbox_broker_server.client_gone" for e in logs)
    gate.set()


# ── 9. the server sweeps once at its start ──────────────────────────────────


async def test_the_server_sweeps_once_at_its_start(
    served: BrokerServer, docker: ComputeDocker,
) -> None:
    """Criterion 9. The startup sweep runs once, and a request does not sweep again."""
    sweep = ["ps", "-aq", "--filter", f"label={sb.LABEL_SANDBOX}=1"]
    assert docker.calls.count(sweep) == 1
    await client.status(served.path)
    await client.run_compute(
        served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
    )
    assert docker.calls.count(sweep) == 1


async def test_the_server_refuses_a_path_that_holds_another_file(
    env: dict[str, Any], docker: ComputeDocker, sock_path: str,
) -> None:
    Path(sock_path).write_text("keep me", encoding="utf-8")
    server = BrokerServer(sock_path, broker=sb.SandboxBroker(docker=docker))  # type: ignore[arg-type]
    with pytest.raises(OSError):
        await server.start()
    await server.broker.stop()
    assert Path(sock_path).read_text(encoding="utf-8") == "keep me"


def test_the_server_module_refuses_to_start_with_no_path(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orchestrator import sandbox_broker_server as server

    # The real call configures structlog for the whole process.
    monkeypatch.setattr(server, "configure_logging", lambda *_a, **_k: None)
    assert server.main([]) == 2


# ── BH-3b: the tools target through the socket (task 5067) ─────────────────

from tests.unit.test_sandbox_remote_backend import (  # noqa: E402
    HOST,
    TOOL_TOKEN,
    RemoteEgressDocker,
    _seed_tool_data,
)

TOOL_COMMAND = "python3 /workspace/.run/pkg/main.py"


class _NoDocker:
    """The Docker of the gateway in socket mode. Each call is a failure."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the gateway used docker.{name} in socket mode")


class _Recording(RemoteEgressDocker):
    """``RemoteEgressDocker`` that keeps each copy-in archive as it came."""

    def __init__(self) -> None:
        super().__init__()
        self.push_archives: list[list[tuple[str, str, bytes]]] = []

    async def transfer(self, args: Sequence[str], **kw: Any) -> sb.DockerResult:
        source = kw.get("source")
        if source is not None and sb.PUSH_SCRIPT in args:
            raw = source if isinstance(source, bytes) else source.read()
            self.push_archives.append(_members(raw))
            kw["source"] = raw
        return await super().transfer(args, **kw)


def _members(raw: bytes) -> list[tuple[str, str, bytes]]:
    """The members of a tar as (name, type, content). The mtime is left out:
    a file that a test writes again has a new one."""
    import io
    import tarfile

    out = []
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for member in tar:
            data = tar.extractfile(member).read() if member.isreg() else b""  # type: ignore[union-attr]
            out.append((member.name, member.type.decode(), data))
    return out


def _scrub(argv: Sequence[str]) -> list[str]:
    """An argv with the start id and the env file path taken out."""
    out, skip = [], False
    for part in argv:
        if skip:
            out.append("<env-file>")
            skip = False
            continue
        if part.startswith(f"{sb.LABEL_START}="):
            continue
        skip = part == "--env-file"
        out.append(part)
    return out


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*")) if p.is_file()
    }


@pytest.fixture
def tools_env(env: dict[str, Any]) -> dict[str, Any]:
    """The remote env of a tool build, as ``test_sandbox_remote_backend`` sets it."""
    s = env["settings"]
    s.acb_env = "prod"
    s.sandbox_backend = "docker-remote"
    s.sandbox_docker_host = HOST
    s.sandbox_runtime = "runsc"
    s.maf_coding_scope = "code_task:*,compute:*,tools:*"
    s.sandbox_egress_enabled = True
    s.sandbox_egress_door_upstream = "10.0.0.5:8080"
    s.sandbox_max_per_org = 4
    s.sandbox_max_total = 8
    return env


@pytest.fixture
def tools_docker() -> _Recording:
    return _Recording()


@pytest.fixture
async def tools_served(
    tools_env: dict[str, Any], tools_docker: _Recording, sock_path: str,
) -> AsyncIterator[BrokerServer]:
    broker = sb.SandboxBroker(docker=tools_docker)  # type: ignore[arg-type]
    server = BrokerServer(sock_path, broker=broker)
    await server.start()
    await until(
        lambda: broker._startup is not None and broker._startup.done(),
        "the startup sweep must end",
    )
    try:
        yield server
    finally:
        await server.close()


@pytest.fixture
def gateway(
    tools_served: BrokerServer, tools_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> sb.SandboxBroker:
    """The gateway in socket mode: its Docker fails on any use."""
    tools_env["settings"].sandbox_broker_socket = tools_served.path
    broker = sb.SandboxBroker(docker=_NoDocker())  # type: ignore[arg-type]
    monkeypatch.setattr(sb, "_BROKER", broker)
    return broker


async def _cycle(
    broker: sb.SandboxBroker, docker: _Recording, thread: str, command_text: str = TOOL_COMMAND,
) -> tuple[sb.ExecResult, bool, int, dict[str, bytes], bool]:
    """acquire -> exec -> read the quota -> release -> end of the run.

    The command changes a file, so the copy out writes the host dir.
    """
    with bound_run(ORG, thread=thread):
        data = _seed_tool_data(sb.read_tool_binding())
        handle = await broker.acquire_tool()

        async def command(_argv: list[str]) -> None:
            files = docker.fs[handle.name]
            files["outputs/result.json"] = b'{"ok": true}\n'
            files[".local/bin/stray"] = b"x\n"

        docker.on_stream = command
        ran = await broker.exec(
            handle, command_text, 10, env_file={"METORITE_API_TOKEN": TOOL_TOKEN},
        )
        docker.on_stream = None
        async with broker.host_files(handle):
            tree = _tree(data)
        over = broker.quota_exceeded(handle)
        used = await broker.measure_workspace(handle)
        await broker.release_tool(handle)
        ended = await broker.end_run()
    return ran, over, used, tree, ended


async def test_the_tools_cycle_through_the_socket_equals_the_in_process_cycle(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any],
) -> None:
    """BH-3b criterion 7. The same result, the same docker argv, the same
    copy in and the same removals, for acquire -> exec -> quota -> release ->
    end of the run. Mutation: skip the apply of the copy out on the gateway,
    send the stream twice, or let the server measure the quota -> red."""
    import dataclasses
    import uuid

    thread = str(uuid.uuid4())
    base = len(tools_docker.calls)  # the startup sweep of the server
    local_docker = _Recording()
    local = sb.SandboxBroker(docker=local_docker)  # type: ignore[arg-type]
    settings = tools_env["settings"]
    path, settings.sandbox_broker_socket = settings.sandbox_broker_socket, ""
    want = await _cycle(local, local_docker, thread)  # the in-process path
    await local.settle()
    assert local_docker.push_archives, "the in-process cycle must run its own docker"
    settings.sandbox_broker_socket = path
    got = await _cycle(gateway, tools_docker, thread)
    await tools_served.broker.settle()

    def same(result: sb.ExecResult) -> sb.ExecResult:
        return dataclasses.replace(result, duration_s=0.0)

    assert same(got[0]) == same(want[0])
    assert ".local/bin/stray" in got[0].message, "the gateway names the stray"
    assert got[1:] == want[1:]
    assert got[3]["outputs/result.json"] == b'{"ok": true}\n'
    assert got[4] is True
    calls = [_scrub(c) for c in tools_docker.calls[base:]]
    assert calls == [_scrub(c) for c in local_docker.calls]
    assert tools_docker.push_archives == local_docker.push_archives
    assert tools_docker.removals() == local_docker.removals() == ["cid-1"]
    assert tools_served.broker._live == {} and tools_served._leases == {}
    assert gateway._live == {} and gateway._proxy_runs == set()


async def test_in_socket_mode_the_tools_cycle_starts_no_docker_child(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BH-3b criterion 3. acquire, grant, exec, revoke, release and the end
    of the run go through the socket. The gateway starts no process, no
    container and no reaper. The token of the grant stays in the broker unit.
    Mutation: drop the ``lease`` branch of ``exec`` or ``grant_egress`` -> red."""
    import uuid

    async def no_child(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the gateway side started a process in socket mode")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_child)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", no_child)
    with bound_run(ORG, thread=str(uuid.uuid4())):
        _seed_tool_data(sb.read_tool_binding())
        handle = await gateway.acquire_tool()
        assert handle.lease and handle.remote
        grant = await gateway.grant_egress(handle, "user_tool_smoke", (sb.DOOR_HOST,))
        assert grant.token == "" and grant.hosts == (sb.DOOR_HOST,)
        ran = await gateway.exec(handle, TOOL_COMMAND, 10)
        assert ran.exit_code == 0 and ran.output == "ok\n"
        assert await gateway.revoke_egress(handle) is True
        assert await gateway.revoke_egress(handle) is False
        await gateway.release_tool(handle)
        assert await sb.end_sandbox_run() is True
    await tools_served.broker.settle()
    server_grants = [c for c in tools_docker.sandbox_runs() if grant.network in c]
    assert server_grants, "the grant must reach the server's broker"
    assert gateway._startup is None and gateway._reaper is None
    assert gateway._live == {} and gateway._grants == {} and gateway._tool_builds == set()
    assert tools_served.broker._grants == {}


def _tool_keys(**override: Any) -> dict[str, Any]:
    from acb_skills.agent_paths import agent_state_dir, tenant_instance

    keys: dict[str, Any] = {
        "org": ORG, "agent": "agent-x", "thread": "11111111-2222-4333-8444-555555555555",
        "instance": tenant_instance(ORG),
        "workspace": str(agent_state_dir("agent-x", tenant_instance(ORG))),
        "member": "m@example.com",
    }
    keys.update(override)
    return keys


def _bad_tool_frames() -> list[tuple[str, dict[str, Any]]]:
    from acb_skills.agent_paths import agent_state_dir, tenant_instance

    acquire = {"verb": "tool_acquire"}
    return [
        ("a mount", {**acquire, **_tool_keys(), "mounts": ["/:/host"]}),
        ("a docker argument", {**acquire, **_tool_keys(), "argv": ["run", "-v", "/:/host"]}),
        ("a working dir outside the roots", {**acquire, **_tool_keys(workspace="/etc")}),
        ("a working dir with dots", {**acquire, **_tool_keys(
            workspace=_tool_keys()["workspace"] + "/../../..")}),
        ("another org's tenant dir", {**acquire, **_tool_keys(
            instance=tenant_instance(OTHER),
            workspace=str(agent_state_dir("agent-x", tenant_instance(OTHER))))}),
        ("no store key", {**acquire, **_tool_keys(instance="")}),
        ("star org", {**acquire, **_tool_keys(org="*")}),
        ("org not text", {**acquire, **_tool_keys(org=7)}),
        ("empty thread", {**acquire, **_tool_keys(thread="")}),
        ("a bad agent", {**acquire, **_tool_keys(agent="../x")}),
        ("a missing key", {"verb": "tool_acquire", **{
            k: v for k, v in _tool_keys().items() if k != "workspace"}}),
        ("an unknown lease to release", {"verb": "tool_release", "org": ORG, "lease": "x" * 43}),
        ("an unknown lease to revoke", {"verb": "revoke_egress", "org": ORG, "lease": "x"}),
        ("an unknown lease to grant", {
            "verb": "grant_egress", "org": ORG, "lease": "x", "run": "r",
            "approver": "m@example.com", "reason": "", "hosts": [sb.DOOR_HOST]}),
        ("end_run outside the roots", {"verb": "end_run", **_tool_keys(workspace="/tmp")}),
    ]


@pytest.mark.parametrize("label", [label for label, _ in _bad_tool_frames()])
async def test_a_bad_tools_frame_is_refused_before_any_docker_call(
    label: str, tools_served: BrokerServer, tools_docker: _Recording,
) -> None:
    """BH-3b criterion 4. Each frame is refused, and Docker sees nothing.
    Mutation: drop ``_mount_source_for`` from ``tool_binding_for``, or the
    org check of a lease -> red."""
    with bound_run(ORG, thread=_tool_keys()["thread"]):
        pass  # makes the tenant dir of ORG
    frame = dict(_bad_tool_frames())[label]
    before = list(tools_docker.calls)
    reply = await _raw(tools_served.path, _frame(frame))
    assert reply["ok"] is False and reply["error"] == "refused", (label, reply)
    assert tools_docker.calls == before, label
    assert tools_served.broker._live == {}


async def test_a_lease_of_another_org_or_an_unknown_lease_is_refused(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
) -> None:
    """BH-3b criterion 4. A lease id is unguessable, and it is bound to the
    org that acquired it. Another org's request with the right id, and a
    request with a wrong id, get one refusal and no Docker call. Mutation:
    look a lease up by id alone -> red."""
    import uuid

    with bound_run(ORG, thread=str(uuid.uuid4())):
        _seed_tool_data(sb.read_tool_binding())
        handle = await gateway.acquire_tool()
    assert len(handle.lease) >= 40
    before = list(tools_docker.calls)
    frames = [
        {"verb": "tool_exec", "org": OTHER, "lease": handle.lease, "command": "id",
         "timeout_s": 5, "env": None},
        {"verb": "tool_exec", "org": ORG, "command": "id", "timeout_s": 5, "env": None,
         "lease": handle.lease[:-1] + ("B" if handle.lease.endswith("A") else "A")},
        {"verb": "tool_release", "org": OTHER, "lease": handle.lease},
        {"verb": "revoke_egress", "org": OTHER, "lease": handle.lease},
        {"verb": "grant_egress", "org": OTHER, "lease": handle.lease, "run": "r",
         "approver": "m@example.com", "reason": "", "hosts": [sb.DOOR_HOST]},
    ]
    with structlog.testing.capture_logs() as logs:
        for frame in frames:
            payload = _frame(frame)
            if frame["verb"] == "tool_exec":
                payload += struct.pack(">I", 0)  # an empty copy-in stream
            reply = await _raw(tools_served.path, payload)
            assert reply == {"ok": False, "error": "refused", "message": reply["message"]}
            assert "not known" in reply["message"]
    assert tools_docker.calls == before
    reasons = [e["reason"] for e in logs if e["event"] == "sandbox_broker_server.lease_refused"]
    assert "other_org" in reasons and "unknown" in reasons
    assert handle.lease in tools_served._leases, "a refused request keeps the real lease"
    await gateway.release_tool(handle)
    assert tools_served._leases == {}


async def test_an_org_off_the_servers_tools_scope_is_refused(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any],
) -> None:
    """BH-3b criterion 4. The broker unit's settings decide. The tools scope
    off, a kill switch for the org, and the local backend refuse an acquire
    before any Docker call. Mutation: drop the remote-only check -> red. The
    scope check of a later command and grant is
    ``test_a_lease_whose_org_lost_the_tools_scope_is_refused``."""
    import uuid

    s = tools_env["settings"]
    before = list(tools_docker.calls)
    for change in (
        {"maf_coding_scope": "code_task:*"},
        {"user_tool_disabled_orgs": ORG},
        {"sandbox_backend": "docker"},
    ):
        for name, value in change.items():
            old = getattr(s, name)
            setattr(s, name, value)
            with bound_run(ORG, thread=str(uuid.uuid4())), pytest.raises(sb.SandboxRefused):
                await gateway.acquire_tool()
            setattr(s, name, old)
    assert tools_docker.calls == before
    assert tools_served._leases == {} and tools_served.broker._live == {}


async def test_a_tools_error_that_is_not_a_sandbox_error_is_failed(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BH-3b review P3 (a), for a command."""
    import uuid

    with bound_run(ORG, thread=str(uuid.uuid4())):
        _seed_tool_data(sb.read_tool_binding())
        handle = await gateway.acquire_tool()

        async def fail(*_a: Any, **_k: Any) -> Any:
            raise KeyError("boom")

        with monkeypatch.context() as patch:
            patch.setattr(tools_served.broker, "exec", fail)
            with pytest.raises(client.BrokerRunFailed) as caught:
                await gateway.exec(handle, TOOL_COMMAND, 10)
        assert not isinstance(caught.value, sb.SandboxError)
        await gateway.release_tool(handle)


async def test_a_full_server_answers_busy_at_once(
    served: BrokerServer, docker: ComputeDocker,
) -> None:
    """BH-3b review P3 (b). The semaphore holds the connections. A connection
    past it gets ``busy`` at once, and holds no slot. Mutation: ``async with``
    the semaphore with no ``locked()`` check -> red (the client waits)."""
    from orchestrator.sandbox_broker_server import CONNECTION_MARGIN, connection_limit

    settings = sb.get_settings()
    assert connection_limit(settings) == (
        2 * settings.compute_max_total + 2 * settings.user_tool_max_total + CONNECTION_MARGIN
    )
    served._gate = asyncio.Semaphore(1)
    _reader, writer = await asyncio.open_unix_connection(served.path)
    try:
        await until(lambda: served._gate.locked(), "the first connection must hold the slot")
        async with asyncio.timeout(5):
            with pytest.raises(sb.SandboxBusy):
                await client.status(served.path)
    finally:
        writer.close()
    await until(lambda: not served._gate.locked(), "the slot must come back")
    assert (await client.status(served.path))["serving"] is True


async def test_an_idle_lease_ends_after_the_lifetime(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_env: dict[str, Any],
) -> None:
    """A gateway that died never sends its release. The next request ends
    each lease that no request used for ``sandbox_max_lifetime_seconds``, so
    the thread can build again. Mutation: drop ``_expire_leases`` -> red."""
    import uuid

    now = [1000.0]
    tools_served.broker._clock = lambda: now[0]
    thread = str(uuid.uuid4())
    with bound_run(ORG, thread=thread):
        _seed_tool_data(sb.read_tool_binding())
        await gateway.acquire_tool()  # never released
    assert (ORG, thread) in tools_served.broker._tool_builds
    from acb_skills import sandbox_meter
    from orchestrator.sandbox_broker_server import LEASE_IDLE_S, lease_idle_seconds

    assert LEASE_IDLE_S == sandbox_meter.SANDBOX_MAX_BUDGET_S + sandbox_meter.SANDBOX_RECORD_SLACK_S
    idle = lease_idle_seconds(tools_env["settings"])
    assert idle == min(LEASE_IDLE_S, tools_env["settings"].sandbox_max_lifetime_seconds)
    now[0] += idle - 1
    await client.status(tools_served.path)
    assert len(tools_served._leases) == 1, "a lease inside the idle limit stays"
    now[0] += 2
    await client.status(tools_served.path)  # status sweeps the leases too
    assert tools_served._leases == {}
    await until(
        lambda: (ORG, thread) not in tools_served.broker._tool_builds,
        "the expired lease must free its thread",
    )



# ── BH-3b fix round 1 ───────────────────────────────────────────────────────

TWO_LINES = "printf 'a\tb\\n'\ncat <<'X'\nline two\nX"


async def test_a_command_with_a_newline_and_a_tab_runs_as_in_process(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any],
) -> None:
    """Fix round 1, P1. A heredoc or a two-line script runs in process, so
    it runs through the socket too, and reaches ``docker exec`` unchanged.
    Mutation: check the command with ``isprintable()`` again -> red."""
    import dataclasses
    import uuid

    assert "\n" in TWO_LINES and "\t" in TWO_LINES
    thread = str(uuid.uuid4())
    local_docker = _Recording()
    local = sb.SandboxBroker(docker=local_docker)  # type: ignore[arg-type]
    settings = tools_env["settings"]
    path, settings.sandbox_broker_socket = settings.sandbox_broker_socket, ""
    want = await _cycle(local, local_docker, thread, TWO_LINES)
    await local.settle()
    settings.sandbox_broker_socket = path
    got = await _cycle(gateway, tools_docker, thread, TWO_LINES)
    await tools_served.broker.settle()
    assert dataclasses.replace(got[0], duration_s=0.0) == dataclasses.replace(
        want[0], duration_s=0.0)
    (call,) = tools_docker.command_execs()
    assert call[-1] == TWO_LINES
    assert local_docker.command_execs()[0][-1] == TWO_LINES


async def test_the_end_of_the_run_releases_a_lease_that_the_gateway_lost(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
) -> None:
    """Fix round 1, P2 (a). A gateway that cancels after the server wrote its
    reply holds no handle. The end of the run releases the lease, and the
    idle container goes. Mutation: drop the release in the ``end_run`` verb -> red."""
    import uuid

    thread = str(uuid.uuid4())
    with bound_run(ORG, thread=thread):
        _seed_tool_data(sb.read_tool_binding())
        await gateway.acquire_tool()  # lost: never released
        assert len(tools_served._leases) == 1
        assert await gateway.end_run() is True
    await tools_served.broker.settle()
    assert tools_served._leases == {}
    assert (ORG, thread) not in tools_served.broker._tool_builds
    assert tools_served.broker._live == {} and tools_docker.removals() == ["cid-1"]


async def test_a_new_boot_of_the_gateway_releases_the_leases_of_the_old_one(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fix round 1, P2 (b). Each lease carries the boot id of its gateway.
    The gateway's start sends ``hello``, and the server releases each lease
    of another boot id. The same boot id releases nothing. Mutation: keep
    the leases on ``hello`` -> red."""
    import uuid

    thread = str(uuid.uuid4())
    with bound_run(ORG, thread=thread):
        _seed_tool_data(sb.read_tool_binding())
        await gateway.acquire_tool()
    (entry,) = tools_served._leases.values()
    assert entry.boot == client.BOOT_ID
    assert await client.hello(tools_served.path) == 0, "the same boot keeps its lease"
    assert len(tools_served._leases) == 1
    monkeypatch.setattr(client, "BOOT_ID", uuid.uuid4().hex)
    seen: list[str] = []
    real = client.hello

    async def spy(path: str) -> int:
        seen.append(path)
        return await real(path)

    monkeypatch.setattr(client, "hello", spy)
    sb.start_sandbox_broker()  # the gateway's lifespan in client mode
    assert sb._HELLO is not None and await sb._HELLO == 1
    assert seen == [tools_served.path]
    assert tools_served._leases == {}
    assert (ORG, thread) not in tools_served.broker._tool_builds
    reply = await _raw(tools_served.path, _frame({"verb": "hello", "boot": "not-hex"}))
    assert reply["error"] == "refused"


async def test_a_refused_command_reads_none_of_its_stream(
    tools_served: BrokerServer, tools_docker: _Recording, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fix round 1, P2. The lease and the org are checked before the copy-in
    stream, so a refused request costs no read of its archive. The client
    reads the reply while it sends, and stops at it. Mutation: read the
    stream first again -> red."""
    import io

    from orchestrator import sandbox_broker_server as server_module

    reads: list[int] = []
    real = server_module.read_stream

    async def counted(*a: Any, **k: Any) -> int:
        reads.append(1)
        return await real(*a, **k)

    monkeypatch.setattr(server_module, "read_stream", counted)
    before = list(tools_docker.calls)
    total = 64 * client.CHUNK_MAX_BYTES
    request = {"verb": "tool_exec", "org": ORG, "lease": "unknown", "command": "id",
               "timeout_s": 5, "env": None}
    async with asyncio.timeout(30):
        with pytest.raises(sb.SandboxRefused, match="not known"):
            await client.call_exec(
                tools_served.path, request, source=io.BytesIO(b"\0" * total),
                sink=io.BytesIO(), sink_cap=total, wait_s=30,
            )
    assert reads == [] and tools_docker.calls == before
    assert tools_served.dropped < total // 2, "the client must stop at the reply"


async def test_a_lease_whose_org_lost_the_tools_scope_is_refused(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any],
) -> None:
    """Fix round 1, verifier item 7. The server's own settings decide on each
    command and each grant, not only on the acquire. Mutation: make
    ``_check_tools_org`` a no-op -> red."""
    import uuid

    with bound_run(ORG, thread=str(uuid.uuid4())):
        _seed_tool_data(sb.read_tool_binding())
        handle = await gateway.acquire_tool()
        before = list(tools_docker.calls)
        tools_env["settings"].user_tool_disabled_orgs = ORG  # the server's kill switch
        with pytest.raises(sb.SandboxRefused, match="tools target is off"):
            await gateway.exec(handle, TOOL_COMMAND, 10)
        with pytest.raises(sb.SandboxRefused, match="tools target is off"):
            await gateway.grant_egress(handle, "user_tool_smoke", (sb.DOOR_HOST,))
        assert tools_docker.calls == before
        tools_env["settings"].user_tool_disabled_orgs = ""
        await gateway.release_tool(handle)


async def test_a_timeout_that_is_not_finite_is_refused(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
) -> None:
    """Fix round 1 nit. ``Infinity`` parses as JSON. It is refused, never a
    ``failed`` from an overflow."""
    import json
    import uuid

    with bound_run(ORG, thread=str(uuid.uuid4())):
        _seed_tool_data(sb.read_tool_binding())
        handle = await gateway.acquire_tool()
    before = list(tools_docker.calls)
    for value in ("Infinity", "NaN"):
        body = (
            f'{{"verb":"tool_exec","org":"{ORG}","lease":{json.dumps(handle.lease)},'
            f'"command":"id","env":null,"timeout_s":{value}}}'
        ).encode()
        reply = await _raw(tools_served.path, struct.pack(">I", len(body)) + body
                           + struct.pack(">I", 0))
        assert reply["error"] == "refused", value
    assert tools_docker.calls == before
    await gateway.release_tool(handle)

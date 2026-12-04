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

Task 5066, parent task 579.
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
        with pytest.raises(sb.SandboxUnavailable):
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


async def test_another_error_in_the_server_is_unavailable(
    served: BrokerServer, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(served.broker, "run_compute_bound", fail)
    with pytest.raises(sb.SandboxUnavailable):
        await client.run_compute(
            served.path, org=ORG, member="", thread="t-1", files={"main.py": MAIN}, timeout_s=5,
        )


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

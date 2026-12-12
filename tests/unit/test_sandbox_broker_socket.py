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
import io
import os
import shutil
import struct
import sys
import tarfile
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


def test_the_compute_frame_cap_holds_the_broker_input_cap() -> None:
    """Task 5399: a compute frame at the broker cap of 128 MiB is not refused
    on the wire. Each other verb keeps 12 MiB."""
    assert sb.COMPUTE_MAX_INPUT_BYTES == 128 * 1024 * 1024
    assert client.REQUEST_MAX_BYTES == 12 * 1024 * 1024
    base64_len = 4 * ((sb.COMPUTE_MAX_INPUT_BYTES + 2) // 3)
    assert base64_len < client.COMPUTE_REQUEST_MAX_BYTES <= base64_len + 1024 * 1024


async def test_a_compute_input_over_the_old_12_mib_cap_runs_through_the_socket(
    served: BrokerServer, docker: ComputeDocker,
) -> None:
    """Task 5399: 16 MiB of input makes a frame of about 21 MiB."""
    big = {"main.py": MAIN, "inputs/tr_0123abcd.txt": b"1,2\n" * (4 * 1024 * 1024)}
    got = await client.run_compute(
        served.path, org=ORG, member="m@example.com", thread="t-big", files=big, timeout_s=5,
    )
    assert got.exit_code == 0
    (stdin,) = docker.stdins
    with tarfile.open(fileobj=io.BytesIO(stdin or b"")) as tar:
        member = tar.extractfile("inputs/tr_0123abcd.txt")
        assert member is not None and member.read() == big["inputs/tr_0123abcd.txt"]


async def test_the_client_drops_the_base64_text_and_the_frame_before_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 5399 fix round 1: the copies of the input end before the long wait
    for the reply. Only the caller's input bytes stay for the run."""
    import gc
    import weakref

    class _Text(dict):  # a dict subclass takes a weak reference
        pass

    class _Frame(bytearray):
        pass

    refs: dict[str, Any] = {}
    real_encode_files, real_encode_frame = client.encode_files, client.encode_frame

    def encode_files(files: dict[str, bytes]) -> Any:
        text = _Text(real_encode_files(files))
        refs["text"] = weakref.ref(text)
        return text

    def encode_frame(message: dict[str, Any], *, cap: int) -> Any:
        frame = _Frame(real_encode_frame(message, cap=cap))
        refs["frame"] = weakref.ref(frame)
        return frame

    class _Writer:
        def write(self, data: Any) -> None:
            refs["sent"] = len(data)

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def open_unix_connection(path: str, limit: int) -> Any:
        return object(), _Writer()

    alive: dict[str, bool] = {}

    async def read_frame(reader: Any, *, cap: int) -> dict[str, Any]:
        gc.collect()
        alive.update(text=refs["text"]() is not None, frame=refs["frame"]() is not None)
        wire = client.result_to_wire(sb.ComputeResult(0, "", "", False, {}, 1))
        return {"ok": True, "result": wire}

    monkeypatch.setattr(client, "encode_files", encode_files)
    monkeypatch.setattr(client, "encode_frame", encode_frame)
    monkeypatch.setattr(client, "read_frame", read_frame)
    monkeypatch.setattr(client.asyncio, "open_unix_connection", open_unix_connection)
    got = await client.run_compute(
        "/nowhere.sock", org=ORG, member="m@example.com", thread="t-1",
        files={"main.py": MAIN, "inputs/tr_0123abcd.txt": b"x" * 1024 * 1024}, timeout_s=5,
    )
    assert got.exit_code == 0 and refs["sent"] > 1024 * 1024
    assert alive == {"text": False, "frame": False}


async def test_a_status_frame_over_12_mib_is_refused_by_the_size_cap(
    served: BrokerServer,
) -> None:
    body = b'{"verb":"status"}' + b" " * client.REQUEST_MAX_BYTES
    reply = await _raw(served.path, struct.pack(">I", len(body)) + body)
    assert reply == {"ok": False, "error": "refused", "message": "The frame is over the size cap."}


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
        # BH-3b2: acquire goes to the broker unit, and its backend is not
        # docker-remote, so it refuses before any Docker call.
        with pytest.raises(sb.SandboxRefused, match="docker-remote only"):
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


async def test_the_compute_reply_of_the_socket_holds_no_secret(
    served: BrokerServer, docker: ComputeDocker, env: dict[str, Any],
) -> None:
    """Task 5376. The broker unit serves the compute verb through
    ``run_compute_bound``, so its reply stdout gets the model scrub too."""
    env["settings"].sandbox_broker_socket = served.path
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
    docker.python_result = sb.CollectResult(0, f"total 42 {token}\n".encode(), b"", False, False)
    result = await client.run_compute(
        served.path, org=ORG, member="", thread="t-x", files={"main.py": MAIN}, timeout_s=5,
    )
    assert token not in result.stdout
    assert result.stdout == "total 42 (secret)\n"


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
    ("over the compute cap", struct.pack(">I", client.COMPUTE_REQUEST_MAX_BYTES + 1)),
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


async def test_t6028_a_lost_reply_is_not_a_failed_connect(sock_path: str) -> None:
    """Task 6028: a broker that took the request and closed gives
    ``SandboxLost``, because the work may have run. No socket at all gives
    plain ``SandboxUnavailable``. Mutation: one class for both -> red."""
    async def drop(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(4)
        writer.close()

    path = sock_path
    with pytest.raises(sb.SandboxUnavailable) as none:
        await client.call(path, {"verb": "status"}, wait_s=5)
    assert not isinstance(none.value, sb.SandboxLost)
    server = await asyncio.start_unix_server(drop, path)
    try:
        with pytest.raises(sb.SandboxLost) as lost:
            await client.call(path, {"verb": "status"}, wait_s=5)
        assert "nothing ran" not in str(lost.value)
    finally:
        server.close()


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


async def test_t6028_a_lease_that_faults_is_a_sandbox_that_did_not_start(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 6028: a lease runs no user code, so a fault of the broker unit in
    it is ``SandboxUnavailable``, which run_tool and run_module answer.
    Mutation: drop the catch of ``lease_tool`` -> red."""
    async def fail(*_a: Any, **_k: Any) -> Any:
        raise KeyError("boom")

    monkeypatch.setattr(tools_served.broker, "acquire_tool_bound", fail)
    with bound_run(ORG), pytest.raises(sb.SandboxUnavailable) as caught:
        await gateway.acquire_tool()
    assert not isinstance(caught.value, sb.SandboxLost) and "boom" not in str(caught.value)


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


# ── BH-3b2: the code_task and projects targets through the socket (task 5138) ─

SANDBOX_COMMAND = "python3 agent-data/r.py"


def _seed_workspace(ws: Path) -> None:
    """The same working dir before each cycle: the last cycle's changes go."""
    for name in ("agent-data", "outputs"):
        shutil.rmtree(ws / name, ignore_errors=True)
    (ws / "agent-data").mkdir()
    (ws / "agent-data" / "r.py").write_bytes(b"print(1)\n")
    (ws / "agent-data" / "old.txt").write_bytes(b"old\n")


async def _sandbox_cycle(
    broker: sb.SandboxBroker, docker: _Recording, thread: str,
) -> tuple[sb.ExecResult, bool, int, dict[str, bytes], bool, bool]:
    """acquire -> exec -> read the quota -> release -> end of the run, for code_task.

    The command changes and deletes a file, so the copy out writes the host dir.
    """
    with bound_run(ORG, thread=thread) as ws:
        _seed_workspace(ws)
        handle = await broker.acquire()
        assert handle.binding.target == "code_task" and handle.remote

        async def command(_argv: list[str]) -> None:
            files = docker.fs[handle.name]
            files["agent-data/r.py"] = b"print(2)\n"
            files["outputs/chart.txt"] = b"chart\n"
            del files["agent-data/old.txt"]

        docker.on_stream = command
        ran = await broker.exec(handle, SANDBOX_COMMAND, 10)
        docker.on_stream = None
        async with broker.host_files(handle):
            tree = _tree(ws)
        over = broker.quota_exceeded(handle)
        used = await broker.measure_workspace(handle)
        refused = broker.writes_refused(ws)
        await broker.release(handle)
        ended = await broker.end_run()
    return ran, over, used, tree, refused, ended


async def test_the_code_task_cycle_through_the_socket_equals_the_in_process_cycle(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BH-3b2 criterion 4. The same result, the same files, the same docker
    argv, the same copy in and the same removals, for acquire -> exec ->
    quota -> release -> end of the run. In socket mode the gateway starts no
    process. Mutation: route ``acquire`` to the in-process path in client
    mode, or skip the apply of the copy out -> red."""
    import dataclasses
    import uuid

    thread = str(uuid.uuid4())
    base = len(tools_docker.calls)  # the startup sweep of the server
    local_docker = _Recording()
    local = sb.SandboxBroker(docker=local_docker)  # type: ignore[arg-type]
    settings = tools_env["settings"]
    path, settings.sandbox_broker_socket = settings.sandbox_broker_socket, ""
    want = await _sandbox_cycle(local, local_docker, thread)  # the in-process path
    await local.settle()
    assert local_docker.push_archives, "the in-process cycle must run its own docker"
    settings.sandbox_broker_socket = path

    async def no_child(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the gateway side started a process in socket mode")

    with monkeypatch.context() as patch:
        patch.setattr(asyncio, "create_subprocess_exec", no_child)
        patch.setattr(asyncio, "create_subprocess_shell", no_child)
        got = await _sandbox_cycle(gateway, tools_docker, thread)
    await tools_served.broker.settle()

    def same(result: sb.ExecResult) -> sb.ExecResult:
        return dataclasses.replace(result, duration_s=0.0)

    assert same(got[0]) == same(want[0])
    assert got[1:] == want[1:]
    assert got[3]["agent-data/r.py"] == b"print(2)\n" and "agent-data/old.txt" not in got[3]
    assert got[5] is True
    calls = [_scrub(c) for c in tools_docker.calls[base:]]
    assert calls == [_scrub(c) for c in local_docker.calls]
    assert tools_docker.push_archives == local_docker.push_archives
    assert tools_docker.removals() == local_docker.removals() == ["cid-1"]
    assert tools_served.broker._live == {} and tools_served._leases == {}
    assert gateway._live == {} and gateway._leased == {} and gateway._proxy_runs == set()
    assert gateway._startup is None and gateway._reaper is None


async def test_the_projects_acquire_through_the_socket_equals_the_in_process_acquire(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any],
) -> None:
    """BH-3b2 criterion 4, the projects target. The projects target needs a
    mount of this box, so docker-remote refuses it in process. Through the
    socket the broker unit gives the same refusal, and Docker sees nothing in
    either mode. Mutation: let the server start a projects target -> red."""
    import uuid

    settings = tools_env["settings"]
    settings.maf_coding_scope = "code_task:*,projects:*,tools:*"
    thread = str(uuid.uuid4())
    base = len(tools_docker.calls)
    local_docker = _Recording()
    local = sb.SandboxBroker(docker=local_docker)  # type: ignore[arg-type]
    path, settings.sandbox_broker_socket = settings.sandbox_broker_socket, ""
    with bound_run(ORG, agent=sb.PROJECTS_AGENT, thread=thread):
        with pytest.raises(sb.SandboxRefused) as want:
            await local.acquire()
        settings.sandbox_broker_socket = path
        with pytest.raises(sb.SandboxRefused) as got:
            await gateway.acquire()
        assert await gateway.end_run() is False
    assert str(got.value) == str(want.value)
    assert "needs a mount of this box" in str(got.value)
    assert local_docker.calls == [] and tools_docker.calls[base:] == []
    assert tools_served._leases == {} and gateway._leased == {}


async def test_covers_reads_the_answer_of_the_broker_unit_and_caches_it(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BH-3b2 criterion 2. In socket mode ``covers()`` is the answer of the
    broker unit, cached for ``_HEALTH_TTL_SECONDS`` as ``healthy()`` is.
    Before the first answer it is False. A broker unit that is down gives
    False after the cache ends, and ``lifts_shell_block`` stays False.
    Mutation: answer True with no reply, or keep an answer past the TTL -> red."""
    tools_env["settings"].maf_coding_scope = f"projects:{ORG},tools:*"
    now = [100.0]
    gateway._clock = lambda: now[0]
    agent = sb.PROJECTS_AGENT
    # The real answer on docker-remote: the projects target does not run there.
    assert tools_served.broker.covers_here(agent, ORG) is False
    assert await gateway.probe_socket_covers(agent, ORG) is False
    asked: list[tuple[str, str]] = []

    def unit_answer(a: str, o: str) -> bool:
        asked.append((a, o))
        return o == ORG

    monkeypatch.setattr(tools_served.broker, "covers_here", unit_answer)
    gateway._cover_answers.clear()
    assert gateway.covers(agent, ORG) is False, "no answer yet: fail closed"
    await gateway._cover_probes[(agent, ORG)]
    assert gateway.covers(agent, ORG) is True
    assert sb.lifts_shell_block(agent, ORG) is False
    assert asked == [(agent, ORG)]
    assert gateway.covers(agent, OTHER) is False
    await gateway._cover_probes[(agent, OTHER)]
    assert gateway.covers(agent, OTHER) is False, "the unit's own settings decide"
    assert not gateway.covers("agent-x", ORG), "a code_task agent is never covered"
    asked.clear()
    now[0] += sb._HEALTH_TTL_SECONDS - 1
    assert gateway.covers(agent, ORG) is True and asked == [], "inside the TTL: no request"
    tools_env["settings"].sandbox_broker_socket = tools_served.path + ".gone"  # the unit is down
    now[0] += 2
    assert gateway.covers(agent, ORG) is True, "a stale answer serves until its probe ends"
    await gateway._cover_probes[(agent, ORG)]
    assert gateway.covers(agent, ORG) is False, "a unit that is down fails closed"
    assert sb.lifts_shell_block(agent, ORG) is False


async def test_the_server_checks_the_scope_of_an_acquire_before_any_lock_or_docker_call(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BH-3b2 criterion 5. The broker unit checks MAF_CODING_SCOPE for the
    target with its own settings, and its backend, before it calls
    ``acquire_bound``. Mutation: drop ``_check_acquire_org`` from ``_acquire``
    -> red (``acquire_bound`` runs)."""
    import uuid

    calls: list[sb.RunBinding] = []

    async def spy(binding: sb.RunBinding) -> sb.SandboxHandle:
        calls.append(binding)
        raise AssertionError("acquire_bound must not run for a refused acquire")

    monkeypatch.setattr(tools_served.broker, "acquire_bound", spy)
    s = tools_env["settings"]
    before = list(tools_docker.calls)
    with structlog.testing.capture_logs() as logs:
        for name, value, text in (
            ("maf_coding_scope", f"code_task:{OTHER},tools:*", "MAF_CODING_SCOPE"),
            ("maf_coding_scope", "tools:*", "MAF_CODING_SCOPE"),
            ("sandbox_backend", "docker", "docker-remote only"),
        ):
            old = getattr(s, name)
            setattr(s, name, value)
            with bound_run(ORG, thread=str(uuid.uuid4())), pytest.raises(
                sb.SandboxRefused, match=text,
            ):
                await gateway.acquire()
            setattr(s, name, old)
        with bound_run(ORG, agent=sb.USER_TOOL_AGENT, thread=str(uuid.uuid4())), pytest.raises(
            sb.SandboxRefused, match="only through build_tool",
        ):
            await gateway.acquire()
    assert calls == [] and tools_docker.calls == before
    assert tools_served._leases == {} and tools_served.broker._live == {}
    assert any(e["event"] == "sandbox_broker_server.org_refused" for e in logs)


def _bad_sandbox_frames() -> list[tuple[str, dict[str, Any]]]:
    from acb_skills.agent_paths import agent_state_dir, tenant_instance

    acquire = {"verb": "acquire", "boot": client.BOOT_ID}
    return [
        ("a mount", {**acquire, **_tool_keys(), "mounts": ["/:/host"]}),
        ("a docker argument", {**acquire, **_tool_keys(), "argv": ["run", "-v", "/:/host"]}),
        ("a working dir outside the roots", {**acquire, **_tool_keys(workspace="/etc")}),
        ("a working dir with dots", {**acquire, **_tool_keys(
            workspace=_tool_keys()["workspace"] + "/../../..")}),
        ("another org's tenant dir", {**acquire, **_tool_keys(
            instance=tenant_instance(OTHER),
            workspace=str(agent_state_dir("agent-x", tenant_instance(OTHER))))}),
        ("star org", {**acquire, **_tool_keys(org="*")}),
        ("a bad boot", {**acquire, "boot": "x", **_tool_keys()}),
        ("a missing key", {"verb": "acquire", **_tool_keys()}),
        ("an unknown lease to release", {"verb": "release", "org": ORG, "lease": "x" * 43}),
        ("covers with an extra key", {"verb": "covers", "agent": "a", "org": ORG, "x": 1}),
        ("covers with no org", {"verb": "covers", "agent": sb.PROJECTS_AGENT, "org": ""}),
    ]


@pytest.mark.parametrize("label", [label for label, _ in _bad_sandbox_frames()])
async def test_a_bad_sandbox_frame_is_refused_before_any_docker_call(
    label: str, tools_served: BrokerServer, tools_docker: _Recording,
) -> None:
    """BH-3b2 criterion 5. Mutation: drop ``_mount_source_for`` from
    ``sandbox_binding_for``, or the org check of a lease -> red."""
    with bound_run(ORG, thread=_tool_keys()["thread"]):
        pass  # makes the tenant dir of ORG
    frame = dict(_bad_sandbox_frames())[label]
    before = list(tools_docker.calls)
    reply = await _raw(tools_served.path, _frame(frame))
    assert reply["ok"] is False and reply["error"] == "refused", (label, reply)
    assert tools_docker.calls == before, label
    assert tools_served.broker._live == {}


async def test_a_code_task_lease_of_another_org_or_off_the_scope_is_refused(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
    tools_env: dict[str, Any],
) -> None:
    """BH-3b2 criterion 5. A code_task lease is bound to its org, and each
    command and grant checks the scope of its own target again with the
    settings of the broker unit. Mutation: make ``_check_lease_scope`` check
    only a tools lease -> red."""
    import uuid

    with bound_run(ORG, thread=str(uuid.uuid4())) as ws:
        _seed_workspace(ws)
        handle = await gateway.acquire()
        before = list(tools_docker.calls)
        for frame in (
            {"verb": "release", "org": OTHER, "lease": handle.lease},
            {"verb": "revoke_egress", "org": OTHER, "lease": handle.lease},
        ):
            reply = await _raw(tools_served.path, _frame(frame))
            assert reply["error"] == "refused" and "not known" in reply["message"]
        tools_env["settings"].maf_coding_scope = "tools:*"  # the unit's scope drops code_task
        with pytest.raises(sb.SandboxRefused, match="MAF_CODING_SCOPE"):
            await gateway.exec(handle, SANDBOX_COMMAND, 10)
        assert tools_docker.calls == before
        tools_env["settings"].maf_coding_scope = "code_task:*,compute:*,tools:*"
        await gateway.release(handle)
    assert tools_served._leases == {} and gateway._leased == {}


async def test_the_end_of_a_run_releases_only_the_leases_of_its_working_dir(
    gateway: sb.SandboxBroker, tools_served: BrokerServer,
) -> None:
    """BH-3b2, P3 (a) of task 5138. ``end_run`` compares the org, the thread
    AND the working dir, as ``end_run_for`` does. Mutation: drop the working
    dir from the filter -> red."""
    import uuid

    thread = str(uuid.uuid4())
    with bound_run(ORG, agent="agent-x", thread=thread):
        _seed_tool_data(sb.read_tool_binding())
        handle = await gateway.acquire_tool()
    with bound_run(ORG, agent="agent-y", thread=thread):
        keys = sb.run_keys()
    assert keys["workspace"] != str(handle.workspace)
    reply = await _raw(tools_served.path, _frame({"verb": "end_run", **keys}))
    assert reply["ok"] is True
    assert handle.lease in tools_served._leases, "another dir's run keeps this lease"
    await gateway.release_tool(handle)
    assert tools_served._leases == {}


async def test_a_full_server_answers_busy_to_a_command_with_a_stream(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BH-3b2, P3 (b) of task 5138. A full server discards what the client
    still sends before it closes, so a command with a large copy-in stream
    reads ``busy``, not a reset. The client here reads its reply late, so
    its stream meets a closed socket first when the server does not discard.
    Mutation: drop ``_drop_rest`` from the busy path of ``_handle`` -> red."""
    import io

    real_read = client.read_frame

    async def late_read(*a: Any, **k: Any) -> dict[str, Any]:
        await asyncio.sleep(0.5)
        return await real_read(*a, **k)

    monkeypatch.setattr(client, "read_frame", late_read)
    tools_served._gate = asyncio.Semaphore(1)
    _reader, writer = await asyncio.open_unix_connection(tools_served.path)
    total = 64 * client.CHUNK_MAX_BYTES
    request = {"verb": "tool_exec", "org": ORG, "lease": "x", "command": "id",
               "timeout_s": 5, "env": None}
    try:
        await until(lambda: tools_served._gate.locked(), "the first connection must hold the slot")
        for _ in range(3):
            async with asyncio.timeout(30):
                with pytest.raises(sb.SandboxBusy):
                    await client.call_exec(
                        tools_served.path, request, source=io.BytesIO(b"\0" * total),
                        sink=io.BytesIO(), sink_cap=total, wait_s=30,
                    )
    finally:
        writer.close()
    await until(lambda: not tools_served._gate.locked(), "the slot must come back")


def _many_gateway_processes(files: Sequence[Path]) -> list[str]:
    """Each line of *files* that starts more than one gateway process."""
    import re

    faults: list[str] = []
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if text.startswith("ExecStart=") and text != "ExecStart=":
                workers = re.findall(r"--workers(?:=|\s+)(\S+)", text)
                if "gunicorn" in text or any(value != "1" for value in workers):
                    faults.append(f"{path.name}: {text}")
            if text.startswith("Environment"):
                for value in re.findall(r"WEB_CONCURRENCY=([^\s\"']+)", text):
                    if value != "1":
                        faults.append(f"{path.name}: {text}")
    return faults


def test_the_gateway_unit_runs_one_process_for_the_hello_rule(tmp_path: Path) -> None:
    """BH-3b2, P3 (c) of task 5138. The ``hello`` rule releases each lease of
    another boot id, so it needs ONE gateway process for each broker unit. A
    second uvicorn worker would end the leases of the first. This reads the
    gateway unit and each drop-in, and fails on ``--workers`` above 1 or on
    ``WEB_CONCURRENCY`` above 1. The second half proves that the reader sees
    each shape of a second worker."""
    units = Path(__file__).resolve().parents[2] / "deploy" / "hostinger"
    files = [units / "acb-gateway.service", *sorted((units / "acb-gateway.service.d").glob("*.conf"))]
    assert files[0].is_file()
    text = "\n".join(p.read_text(encoding="utf-8") for p in files)
    assert "gateway.main:app" in text, "the gateway unit must name the gateway"
    assert _many_gateway_processes(files) == []
    for bad in (
        "ExecStart=uv run uvicorn gateway.main:app --workers 2",
        "ExecStart=uv run uvicorn gateway.main:app --workers=4",
        'Environment="WEB_CONCURRENCY=3"',
        "Environment=WEB_CONCURRENCY=2 OTHER=1",
        "ExecStart=gunicorn gateway.main:app",
    ):
        unit = tmp_path / "x.conf"
        unit.write_text(f"[Service]\n{bad}\n", encoding="utf-8")
        assert _many_gateway_processes([unit]), bad
    one = tmp_path / "one.conf"
    one.write_text("[Service]\nExecStart=uvicorn gateway.main:app --workers 1\n", encoding="utf-8")
    assert _many_gateway_processes([one]) == []


async def test_a_grant_whose_approver_is_not_the_member_of_the_lease_is_refused(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
) -> None:
    """BH-3b2, P3 (d) of task 5138. In process the approver of a grant is the
    member of the run binding (``_grant_inputs``). The broker unit compares
    it with the member of the binding that took the lease. Mutation: drop
    the compare in ``_grant`` -> red (the grant opens)."""
    import uuid

    with bound_run(ORG, thread=str(uuid.uuid4()), member="member@example.com"):
        _seed_tool_data(sb.read_tool_binding())
        handle = await gateway.acquire_tool()
    before = list(tools_docker.calls)
    frame = {"verb": "grant_egress", "org": ORG, "lease": handle.lease, "run": "r",
             "approver": "someone.else@example.com", "reason": "", "hosts": [sb.DOOR_HOST]}
    with structlog.testing.capture_logs() as logs:
        reply = await _raw(tools_served.path, _frame(frame))
    assert reply["error"] == "refused" and "approver" in reply["message"]
    assert tools_docker.calls == before and tools_served.broker._grants == {}
    assert any(e["event"] == "sandbox_broker_server.approver_refused" for e in logs)
    ok = await _raw(tools_served.path, _frame({**frame, "approver": "member@example.com"}))
    assert ok["ok"] is True
    await gateway.release_tool(handle)


async def test_two_members_of_one_shared_container_each_get_their_grant(
    gateway: sb.SandboxBroker, tools_served: BrokerServer, tools_docker: _Recording,
) -> None:
    """BH-3b2 fix round 1, P2. Two members of one room thread build in turn.
    The second build reuses the idle ``user-tool`` container, so its binding
    still names the first member. Each lease keeps the member of its own
    acquire, and the grant compares with that. Mutation: compare with
    ``entry.handle.binding.member`` again -> red (B's grant is refused)."""
    import uuid

    thread = str(uuid.uuid4())
    with bound_run(ORG, thread=thread, member="a@example.com"):
        _seed_tool_data(sb.read_tool_binding())
        first = await gateway.acquire_tool()
        grant = await gateway.grant_egress(first, "user_tool_smoke", (sb.DOOR_HOST,))
        assert grant.approver == "a@example.com"
        assert await gateway.revoke_egress(first) is True
        shared = tools_served._leases[first.lease].handle
        await gateway.release_tool(first)
    with bound_run(ORG, thread=thread, member="b@example.com"):
        second = await gateway.acquire_tool()
        entry = tools_served._leases[second.lease]
        assert entry.handle is shared, "the second build must reuse the container"
        assert entry.handle.binding.member == "a@example.com" and entry.member == "b@example.com"
        grant = await gateway.grant_egress(second, "user_tool_smoke", (sb.DOOR_HOST,))
        assert grant.approver == "b@example.com"
        assert await gateway.revoke_egress(second) is True
        before = list(tools_docker.calls)
        reply = await _raw(tools_served.path, _frame({
            "verb": "grant_egress", "org": ORG, "lease": second.lease, "run": "r",
            "approver": "a@example.com", "reason": "", "hosts": [sb.DOOR_HOST]}))
        assert reply["error"] == "refused" and "approver" in reply["message"]
        assert tools_docker.calls == before
        await gateway.release_tool(second)


async def test_a_cover_probe_that_ended_leaves_no_task(
    gateway: sb.SandboxBroker, tools_served: BrokerServer,
) -> None:
    """BH-3b2 fix round 1, P3. The map of probes holds only a probe that
    runs. Mutation: drop the done callback -> red."""
    assert gateway.covers(sb.PROJECTS_AGENT, ORG) is False
    probe = gateway._cover_probes[(sb.PROJECTS_AGENT, ORG)]
    await probe
    await asyncio.sleep(0)  # the done callback runs on the next loop pass
    assert gateway._cover_probes == {}
    assert (sb.PROJECTS_AGENT, ORG) in gateway._cover_answers

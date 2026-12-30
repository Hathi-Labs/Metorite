"""WS-49 BH-9b (task 619): which addresses the gateway listens on.

Spec: ``project-docs/specs/box_hardening.md`` BH-9.

* ``bind-launcher``: ``gateway.serve`` holds 127.0.0.1 and at most one more private
  address. A second address that is wrong or fails never stops the gateway.
* ``bind-peer``: a request on the second socket keeps its real peer, so its proxy
  headers count for nothing.
* ``bind-units``: no unit file starts the gateway on each interface, but the two
  lines of today. BH-9b3 removes them from ``OPEN_TODAY``.

The servers here are real processes on real sockets, with a small app.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from gateway import serve

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy"

linux = pytest.mark.skipif(sys.platform != "linux", reason="127.0.0.2 and IP_FREEBIND are Linux")

PROBE = '''
import asyncio, contextlib, os
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route
from gateway.public_door import client_address

async def who(request: Request):
    return JSONResponse({"peer": request.client.host, "address": client_address(request)})

async def stream(request: Request):
    async def body():
        while True:
            yield b"x"
            await asyncio.sleep(0.05)
    return StreamingResponse(body())

@contextlib.asynccontextmanager
async def lifespan(app):
    await asyncio.sleep(float(os.environ.get("BIND_PROBE_START_S", "0")))
    yield

app = Starlette(lifespan=lifespan, routes=[Route("/who", who), Route("/stream", stream)])
'''


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Server:
    def __init__(self, tmp: Path, *args: str, **env: str) -> None:
        (tmp / "bind_probe.py").write_text(PROBE, encoding="utf-8")
        self.port = _free_port()
        self.log = tmp / "server.log"
        code = "import sys; from gateway import serve; serve.main(sys.argv[1:], app='bind_probe:app')"
        with self.log.open("wb") as out:
            self.proc = subprocess.Popen(
                [sys.executable, "-c", code, "--port", str(self.port), *args],
                cwd=tmp, stdout=out, stderr=out,
                env={**os.environ, "PYTHONPATH": str(tmp), **env})

    def text(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def get(self, host: str = "127.0.0.1", source: str | None = None, **headers: str) -> dict:
        c = http.client.HTTPConnection(host, self.port, timeout=5,
                                       source_address=(source, 0) if source else None)
        try:
            c.request("GET", "/who", headers=headers)
            return json.loads(c.getresponse().read())
        finally:
            c.close()

    def ready(self) -> _Server:
        end = time.monotonic() + 60
        while time.monotonic() < end:
            assert self.proc.poll() is None, self.text()
            try:
                self.get()
                return self
            except OSError:
                time.sleep(0.1)
        raise AssertionError(f"the server did not start: {self.text()}")

    def wait_for(self, words: str) -> None:
        end = time.monotonic() + 60
        while words not in self.text():
            assert self.proc.poll() is None and time.monotonic() < end, self.text()
            time.sleep(0.02)

    def listens_on(self) -> set[str]:
        """The IPv4 addresses in LISTEN state on the port, from the kernel."""
        found = set()
        for line in Path("/proc/net/tcp").read_text(encoding="ascii").splitlines()[1:]:
            local, state = line.split()[1], line.split()[3]
            raw, port = local.split(":")
            if state == "0A" and int(port, 16) == self.port:
                found.add(socket.inet_ntoa(bytes.fromhex(raw)[::-1]))
        return found


@pytest.fixture
def start(tmp_path):
    running: list[_Server] = []

    def _start(*args: str, **env: str) -> _Server:
        s = _Server(tmp_path, *args, **env)
        running.append(s)
        return s

    yield _start
    for s in running:
        if s.proc.poll() is None:
            s.proc.kill()
        s.proc.wait(timeout=10)


# ── bind-launcher ────────────────────────────────────────────────────────────


@linux
def test_with_no_second_address_only_loopback_listens(start) -> None:
    s = start().ready()
    assert s.listens_on() == {"127.0.0.1"}


@linux
def test_an_address_that_no_interface_holds_yet_does_not_stop_the_start(start) -> None:
    """The tunnel can come up after the gateway. 10.255.255.1 is on no interface."""
    s = start("--also", "10.255.255.1").ready()
    assert s.listens_on() == {"127.0.0.1", "10.255.255.1"}
    assert s.get()["peer"] == "127.0.0.1"


@linux
@pytest.mark.parametrize("bad", ["0.0.0.0", "::", "", "8.8.8.8", "a-host"])
def test_a_refused_address_leaves_loopback_and_one_error_line(start, bad) -> None:
    s = start("--also", bad).ready()
    assert s.listens_on() == {"127.0.0.1"}
    errors = [ln for ln in s.text().splitlines() if "no socket on" in ln]
    assert len(errors) == 1 and repr(bad) in errors[0], s.text()


@linux
def test_a_second_address_that_is_taken_leaves_loopback(start) -> None:
    port = _free_port()
    with socket.socket() as other:
        other.bind(("127.0.0.3", port))
        other.listen()
        socks = serve.open_sockets(port, "127.0.0.3")
        try:
            assert [s.getsockname() for s in socks] == [("127.0.0.1", port)]
        finally:
            for s in socks:
                s.close()


@linux
def test_a_taken_loopback_port_ends_the_process_with_an_error(start) -> None:
    first = start().ready()
    port = str(first.port)
    second = start("--port", port)
    assert second.proc.wait(timeout=60) == serve.STARTUP_FAILURE
    assert first.get()["peer"] == "127.0.0.1"


def _rival(address: str, port: int) -> socket.socket:
    """Another process that listens on a port which the launcher holds bound."""
    rival = socket.socket()
    rival.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    rival.bind((address, port))
    rival.listen()
    return rival


@linux
@pytest.mark.parametrize("address", ["127.0.0.1", "0.0.0.0"])
def test_a_port_that_is_taken_during_the_startup_ends_the_process(start, address) -> None:
    """🔴 uvloop reports no error here. Without the check the process stays up with no
    listener, and systemd never starts it again."""
    s = start(BIND_PROBE_START_S="3")
    s.wait_for("gateway.serve: sockets on")
    with _rival(address, s.port):
        assert s.proc.wait(timeout=60) == serve.STARTUP_FAILURE
    assert "another process took 127.0.0.1" in s.text()
    assert "Application shutdown complete" in s.text()


@linux
def test_a_second_address_that_is_taken_during_the_startup_leaves_loopback(start) -> None:
    s = start("--also", "127.0.0.3", BIND_PROBE_START_S="3")
    s.wait_for("gateway.serve: sockets on")
    with _rival("127.0.0.3", s.port):
        s.ready()
        assert s.get()["peer"] == "127.0.0.1"
        errors = [ln for ln in s.text().splitlines() if "no socket on" in ln]
        assert len(errors) == 1 and "127.0.0.3" in errors[0], s.text()
        s.proc.send_signal(signal.SIGTERM)
        s.proc.wait(timeout=20)
        assert "Application shutdown complete" in s.text() and "Traceback" not in s.text()


@pytest.mark.parametrize("address,ok", [
    ("10.77.0.1", True), ("192.168.1.5", True), ("172.17.0.1", True), ("127.0.0.3", True),
    ("0.0.0.0", False), ("0.1.2.3", False), ("255.255.255.255", False), ("127.0.0.1", False),
    ("169.254.169.254", False), ("224.0.0.1", False), ("100.64.0.1", False),
    ("192.0.2.1", False), ("198.18.0.1", False), ("172.32.0.1", False), ("010.77.0.1", False),
    ("187.127.172.200", False), ("::", False), ("::1", False), ("fd00::1", False),
    ("10.77.0.0/24", False), ("10.77.0.1 ", False), ("localhost", False), ("", False),
])
def test_only_one_exact_private_ipv4_address_passes(address, ok) -> None:
    assert (serve.why_refused(address) is None) is ok


@linux
def test_no_child_inherits_a_socket() -> None:
    socks = serve.open_sockets(0, "127.0.0.3")
    try:
        assert len(socks) == 2 and not any(s.get_inheritable() for s in socks)
    finally:
        for s in socks:
            s.close()


def test_the_launcher_reads_no_environment() -> None:
    """The gateway can write .env, so an injected agent could open the port."""
    source = Path(serve.__file__).read_text(encoding="utf-8")
    assert "environ" not in source.split('"""', 2)[2] and "getenv" not in source


@linux
def test_a_stop_with_an_open_stream_ends_inside_the_bound(start) -> None:
    s = start("--timeout-graceful-shutdown", "1").ready()
    c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=5)
    try:
        c.request("GET", "/stream")
        assert c.getresponse().read(1) == b"x"
        began = time.monotonic()
        s.proc.send_signal(signal.SIGTERM)
        s.proc.wait(timeout=20)
        assert time.monotonic() - began < 8
    finally:
        c.close()


# ── bind-peer ────────────────────────────────────────────────────────────────


@linux
def test_a_request_on_the_second_socket_keeps_its_peer(start) -> None:
    """🔴 The launcher holds the socket itself, so the peer is the sandbox box and
    not this box. X-Forwarded-For counts from 127.0.0.1 only, and .env cannot widen it."""
    s = start("--also", "127.0.0.3", FORWARDED_ALLOW_IPS="*").ready()
    assert s.listens_on() == {"127.0.0.1", "127.0.0.3"}
    got = s.get("127.0.0.3", source="127.0.0.2", **{"X-Forwarded-For": "9.9.9.9"})
    assert got["peer"] == "127.0.0.2"
    # The same header from 127.0.0.1 counts, so the check above can fail.
    assert s.get(**{"X-Forwarded-For": "9.9.9.9"})["peer"] == "9.9.9.9"


def test_the_tunnel_peer_may_not_set_its_address() -> None:
    from gateway.public_door import client_address
    from starlette.requests import Request

    def _address(peer: str) -> str:
        return client_address(Request({
            "type": "http", "client": (peer, 1), "headers": [(b"x-real-ip", b"9.9.9.9")]}))

    assert _address("10.77.0.2") == "10.77.0.2"
    assert _address("127.0.0.1") == "9.9.9.9", "a forwarder would give this answer"


# ── bind-units ───────────────────────────────────────────────────────────────

#: The files that start the gateway on each interface today. BH-9b3 empties this set.
OPEN_TODAY = {
    "hostinger/acb-gateway.service",
    "hostinger/acb-gateway.service.d/50-hardening.conf",
}
#: The way back. No deploy installs it.
WAY_BACK = "hostinger/rollback/acb-gateway-90-bind-open.conf"


def _gateway_starts(unit: str) -> list[str]:
    """The lines of *unit* that start the gateway. systemd joins a line that ends with
    a backslash to the next one, and it takes spaces around the equals sign."""
    joined = re.sub(r"\\\n\s*", " ", unit)
    return [ln.strip() for ln in joined.splitlines()
            if re.match(r"\s*ExecStart\s*=", ln)
            and re.search(r"gateway\.main|gateway\.serve|start_gateway", ln)]


def _starts() -> dict[str, list[str]]:
    """Each line that starts the gateway app, by unit file under deploy/."""
    out: dict[str, list[str]] = {}
    for f in [*DEPLOY.rglob("*.service"), *DEPLOY.rglob("*.conf")]:
        if not f.is_file():
            continue
        hits = _gateway_starts(f.read_text(encoding="utf-8"))
        if hits:
            out[f.relative_to(DEPLOY).as_posix()] = hits
    return out


def _closed(line: str) -> bool:
    """True when *line* names each address itself, and each one is private."""
    if "gateway.serve" in line:
        also = re.findall(r"--also[ =](\S+)", line)
        return "$" not in line and len(also) <= 1 and all(
            serve.why_refused(a) is None for a in also)
    return re.findall(r"--host[ =](\S+)", line) == ["127.0.0.1"]


def test_no_new_unit_file_opens_the_port() -> None:
    found = {name for name, lines in _starts().items() if not all(map(_closed, lines))}
    assert found == OPEN_TODAY | {WAY_BACK}, (
        "a unit file starts the gateway on more than named private addresses, or a file "
        "of OPEN_TODAY is closed now. Then remove its row")


@pytest.mark.parametrize("line,closed", [
    ("ExecStart=/v/bin/uvicorn gateway.main:app --host 127.0.0.1 --port 8080", True),
    ("ExecStart=/v/bin/uvicorn gateway.main:app --host 0.0.0.0 --port 8080", False),
    ("ExecStart=/v/bin/uvicorn gateway.main:app --host :: --port 8080", False),
    ("ExecStart=/v/bin/uvicorn gateway.main:app --host ${GATEWAY_HOST}", False),
    ("ExecStart=/v/bin/uvicorn gateway.main:app --port 8080", False),
    ("ExecStart=/v/bin/python -m gateway.serve --port 8080", True),
    ("ExecStart=/v/bin/python -m gateway.serve --also 10.77.0.1", True),
    ("ExecStart=/v/bin/python -m gateway.serve --also 0.0.0.0", False),
    ("ExecStart=/v/bin/python -m gateway.serve --also $DOOR", False),
])
def test_the_unit_fence_can_fail(line, closed) -> None:
    assert _closed(line) is closed


@pytest.mark.parametrize("unit", [
    "ExecStart=/v/bin/uvicorn \\\n  gateway.main:app --host 0.0.0.0",
    "ExecStart = /v/bin/uvicorn gateway.main:app --host 0.0.0.0",
    "ExecStart=/v/bin/uvicorn gateway.main:app --host 127.0.0.1 \\\n --host 0.0.0.0",
    "ExecStart=/bin/bash /opt/acb/app/scripts/start_gateway.sh",
])
def test_the_unit_fence_reads_each_form_of_a_start_line(unit) -> None:
    (line,) = _gateway_starts("[Service]\n" + unit + "\n")
    assert not _closed(line)


def test_the_way_back_is_the_start_line_of_today_and_no_deploy_installs_it() -> None:
    def _start(name: str) -> list[str]:
        return [ln for ln in (DEPLOY / name).read_text(encoding="utf-8").splitlines()
                if ln.startswith("ExecStart=")]

    assert _start(WAY_BACK) == _start("hostinger/acb-gateway.service.d/50-hardening.conf")
    name = Path(WAY_BACK).name
    for root in ("scripts", "deploy", ".github"):
        for f in (REPO / root).rglob("*"):
            if f.is_file() and f.suffix in {".sh", ".yml", ".yaml", ".py", ".service"}:
                assert name not in f.read_text(encoding="utf-8", errors="replace"), f


def test_no_unit_uses_the_launcher_yet() -> None:
    """BH-9b1 lands dark. BH-9b3 deletes this test."""
    assert not [n for n, lines in _starts().items() if any("gateway.serve" in x for x in lines)]

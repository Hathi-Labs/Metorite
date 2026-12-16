"""AROH-ZDT (task 6362): the downtime probe of an Aroh release.

``scripts/aroh/zdt_probe.sh`` is the evidence of a release with no downtime.
It reads the three sites once a second, and its summary counts the failed
lines and names each sha switch. These tests run it against a local http
server, so they reach no real host. Fences:

1. a run with only good answers and a sha change ends with ``failed=0``,
   one ``ZDT-SWITCH`` line and exit code 0,
2. one bad answer (a 502 of the app, or an api with no sha) counts as a
   failure, and the exit code is not 0,
3. the probe refuses a base host with a shell character.
"""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / "scripts" / "aroh" / "zdt_probe.sh"
SHA_A = "a" * 40
SHA_B = "b" * 40

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("curl") is None,
    reason="needs bash and curl",
)


class _State:
    sha = SHA_A
    app_code = 200
    api_has_sha = True


def _server() -> tuple[ThreadingHTTPServer, type[_State]]:
    state = type("S", (_State,), {})

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep the test output clean
            pass

        def do_GET(self):  # noqa: N802
            host = (self.headers.get("Host") or "").split(".")[0]
            if host == "api" and self.path == "/version":
                body = (
                    f'{{"sha":"{state.sha}","env":"test"}}'
                    if state.api_has_sha
                    else '{"env":"test"}'
                )
                self._send(200, body)
            elif host == "app" and self.path == "/signin":
                self._send(state.app_code, "<html>sign in</html>")
            elif host == "operator" and self.path == "/":
                self.send_response(307)
                self.send_header("Location", "/signin")
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._send(404, "no")

        def _send(self, code: int, body: str) -> None:
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def _run(srv: ThreadingHTTPServer, log: Path, secs: int) -> subprocess.Popen:
    port = srv.server_address[1]
    env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "ZDT_PROBE_SCHEME": "http",
        "ZDT_PROBE_CONNECT_TO": f"::127.0.0.1:{port}",
        "ZDT_PROBE_TIMEOUT": "3",
    }
    return subprocess.Popen(
        ["bash", str(PROBE), "zdt.test", str(log), str(secs)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )


def _summary(log: Path) -> str:
    return Path(str(log) + ".summary").read_text(encoding="utf-8")


def test_good_run_counts_no_failure_and_names_the_switch(tmp_path: Path) -> None:
    srv, state = _server()
    try:
        log = tmp_path / "probe.log"
        p = _run(srv, log, 5)
        time.sleep(2.5)
        state.sha = SHA_B
        out, _ = p.communicate(timeout=30)
        assert p.returncode == 0, out
        s = _summary(log)
        assert " failed=0 " in s, s
        assert f"first_sha={SHA_A[:12]}" in s and f"last_sha={SHA_B[:12]}" in s, s
        assert s.count("ZDT-SWITCH ") == 1, s
        assert f"from={SHA_A[:12]} to={SHA_B[:12]}" in s, s
        assert len(log.read_text(encoding="utf-8").splitlines()) >= 4
    finally:
        srv.shutdown()


@pytest.mark.parametrize("fault", ["app_502", "api_no_sha"])
def test_a_bad_answer_fails_the_run(tmp_path: Path, fault: str) -> None:
    srv, state = _server()
    try:
        if fault == "app_502":
            state.app_code = 502
        else:
            state.api_has_sha = False
        log = tmp_path / "probe.log"
        p = _run(srv, log, 2)
        out, _ = p.communicate(timeout=30)
        assert p.returncode != 0, out
        s = _summary(log)
        assert " failed=0 " not in s and "first_fail=" in s, s
    finally:
        srv.shutdown()


def test_the_stop_file_ends_the_run_early(tmp_path: Path) -> None:
    srv, _ = _server()
    try:
        log = tmp_path / "probe.log"
        p = _run(srv, log, 600)
        time.sleep(2)
        Path(str(log) + ".stop").touch()
        out, _ = p.communicate(timeout=30)
        assert p.returncode == 0, out
        assert " failed=0 " in _summary(log)
    finally:
        srv.shutdown()


def test_refuses_a_base_host_with_a_shell_character(tmp_path: Path) -> None:
    r = subprocess.run(
        ["bash", str(PROBE), "x;rm", str(tmp_path / "l.log"), "1"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert r.returncode == 2
    assert "not allowed" in r.stderr

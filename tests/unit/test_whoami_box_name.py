"""The name of a box in ``whoami``, and the last line of ``box_connect.sh``.

BOX-ON-2, Metorite task 4895. The owner chose option (a). ``whoami`` gains
``connection_name``, for a box token only. Its value is the ``client_name``
of the connection row, cleaned by the one clean of ``agent_runs._box_place``
(``agent_oauth.clean_agent_name``), as untrusted text. Every other
credential gets null. ``scripts/box_connect.sh`` then ends with
"Connected as <member> on <box name>". It calls ``whoami`` with
``BOX_WHOAMI_PY`` of the header helper, the proof of
``metorite_switch_org.sh``. A failed call prints one plain line, and the exit
code of a connected box stays 0.

Hermetic. The script runs with the temp ``HOME`` and the fake ``claude`` of
``test_box_token_secret_rules.py``, a throwaway MCP server on 127.0.0.1, and
a ``python3`` shim that logs the argv and the environment of each call. Each
sample token is made at run time, so the repo holds no token literal.

Mutations that turn this file red (R7):

1. No credential test in ``tools.box_connection_name``:
   ``test_an_oauth_connection_gets_no_name``.
2. No clean of the name: ``test_a_dirty_name_is_cleaned_and_capped``.
3. A last line with no box name: ``test_a_connected_box_names_the_member_and_the_box``.
4. A failed whoami that stops the script (``|| who_rc=$?`` removed):
   ``test_a_failed_whoami_keeps_the_exit_code``.
5. The token in the argv of the proof: ``test_no_python_call_gets_the_token``.
6. No ``BOX_WHOAMI_PY=""`` before the helper is sourced:
   ``test_a_helper_with_no_proof_stops_before_the_token``.
"""
from __future__ import annotations

import inspect
import json
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_auth import agent_oauth
from acb_auth.agent_tokens import TokenLookup
from agent_edge import tools
from gateway.routes.projects import agent_runs

from tests.unit.test_box_token_secret_rules import Box, _assert_no_token, _token

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "box_connect.sh"
_HELPER = _ROOT / "scripts" / "metorite_box_headers.sh"
_SWITCH = _ROOT / "scripts" / "metorite_switch_org.sh"
_MEMBER = "member@x.test"
_ORG = "11111111-1111-4111-8111-111111111111"
_TAIL = "The Agents map shows this box under its name when its first agent starts work."


# ── 1. The edge: tools.box_connection_name ─────────────────────────────────

def _caller(credential: str, name: str) -> SimpleNamespace:
    lookup = TokenLookup(
        connection_id="c", organization_id=_ORG, kind="access", client_id=None,
        resource=None, scope="", expires_at=datetime.now(UTC) + timedelta(hours=1),
        credential=credential, client_name=name)
    return SimpleNamespace(lookup=lookup, scopes=frozenset())


def test_a_box_connection_gets_its_name_as_untrusted_text() -> None:
    assert tools.box_connection_name(_caller(agent_oauth.BOX_CREDENTIAL, "VJ laptop")) == {
        "untrusted_text": "VJ laptop"}


def test_an_oauth_connection_gets_no_name() -> None:
    """An OAuth row can hold a ``client_name`` too: the name of the client."""
    assert tools.box_connection_name(_caller("oauth", "Claude Code")) is None
    assert tools.box_connection_name(_caller("", "Claude Code")) is None


def test_a_dirty_name_is_cleaned_and_capped() -> None:
    dirty = "  VJ‮ \x1b[2J\x00 laptop\n\t" + "x" * 80
    got = tools.box_connection_name(_caller("box", dirty))
    assert got == {"untrusted_text": agent_oauth.clean_agent_name(dirty, tools.AGENT_PLACE_MAX)}
    text = got["untrusted_text"]
    assert text.startswith("VJ [2J laptop x")
    assert len(text) == tools.AGENT_PLACE_MAX
    assert not any(ord(c) < 32 or c in "‮\x7f" for c in text)


@pytest.mark.parametrize("name", ["", "   ", "​‮"])
def test_an_empty_name_is_null(name: str) -> None:
    assert tools.box_connection_name(_caller("box", name)) is None


def test_a_name_with_a_box_token_shape_is_null() -> None:
    assert tools.box_connection_name(_caller("box", f"box {_token()}"[:60])) is None


def test_the_gateway_and_the_edge_share_one_clean() -> None:
    """``_box_place`` and ``whoami`` give the same name for the same row."""
    for raw in ("  VJ‮  laptop ", "a\tb\nc", "x" * 90, "​", None):
        assert agent_runs.clean_agent_place(raw) == agent_oauth.clean_agent_name(
            raw, tools.AGENT_PLACE_MAX)
    assert "agent_oauth.clean_agent_name(value, cap)" in inspect.getsource(
        agent_runs._clean_name)


def test_the_schema_keeps_the_new_key_optional() -> None:
    schema = tools.WHOAMI.output_schema
    assert "connection_name" in schema["properties"]
    assert "connection_name" not in schema["required"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(tools.WHOAMI_KEYS) - {"connection_name"}


# ── 2. The script: scripts/box_connect.sh ──────────────────────────────────

class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_a: object) -> None:
        return

    def _send(self, code: int, payload: dict | None) -> None:
        data = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        srv = self.server.state  # type: ignore[attr-defined]
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        auth = self.headers.get("Authorization") or ""
        srv.requests.append({"auth": auth, "method": body.get("method")})
        if auth != f"Bearer {srv.good}":
            self._send(401, {"error": "invalid_token"})
            return
        if body.get("method") == "initialize":
            result: dict = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                            "serverInfo": {"name": "throwaway", "version": "0"}}
        elif body.get("method") == "tools/call" and body["params"]["name"] == "whoami":
            who = {"email": _MEMBER, "organization_id": _ORG,
                   "connection_name": srv.name}
            result = {"structuredContent": who,
                      "content": [{"type": "text", "text": json.dumps(who)}]}
        else:
            result = {}
        self._send(200, {"jsonrpc": "2.0", "id": body.get("id"), "result": result})


class _Server:
    def __init__(self, good: str, name: object) -> None:
        self.good = good
        self.name = name
        self.requests: list[dict] = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.state = self  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/mcp"

    def __enter__(self) -> _Server:
        self.thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=10)


#: A python3 on the PATH of the script. It logs the argv and the environment
#: of each call, then runs the real interpreter.
_PY_SHIM = """#!/bin/sh
{{ printf 'ARGV'; printf ' %s' "$@"; printf '\\n'; env; }} >>"{log}"
exec "{python}" "$@"
"""


@pytest.fixture
def box(tmp_path: Path) -> Box:
    b = Box(tmp_path)
    shim = b.bin / "python3"
    shim.write_text(_PY_SHIM.format(log=tmp_path / "py.log", python=sys.executable),
                    encoding="utf-8")
    shim.chmod(0o755)
    b.py_log = tmp_path / "py.log"  # type: ignore[attr-defined]
    return b


def _last(out: str) -> str:
    return out.rstrip("\n").split("\n")[-1]


pytestmark_posix = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("timeout") is None, reason="needs bash and timeout")


@pytestmark_posix
def test_a_connected_box_names_the_member_and_the_box(box: Box) -> None:
    tok = _token()
    with _Server(tok, {"untrusted_text": "VJ laptop"}) as server:
        run = box.run(tok + "\n", "--url", server.url)
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    assert _last(run.stdout) == f"box-connect: Connected as {_MEMBER} on VJ laptop. {_TAIL}"
    _assert_no_token(out, tok)
    assert [r["method"] for r in server.requests] == ["initialize", "tools/call"]
    assert all(r["auth"] == f"Bearer {tok}" for r in server.requests)


@pytestmark_posix
def test_a_null_name_names_the_member_only(box: Box) -> None:
    tok = _token()
    with _Server(tok, None) as server:
        run = box.run(tok + "\n", "--url", server.url)
    assert run.returncode == 0, run.stdout + run.stderr
    assert _last(run.stdout) == f"box-connect: Connected as {_MEMBER}. {_TAIL}"


@pytestmark_posix
def test_the_script_cleans_a_hostile_name_again(box: Box) -> None:
    """The server cleans the name. The script does not trust it either."""
    tok = _token()
    other = _token()
    with _Server(tok, {"untrusted_text": "\x1b[31mred‮\tbox"}) as server:
        run = box.run(tok + "\n", "--url", server.url)
    assert run.returncode == 0, run.stdout + run.stderr
    assert _last(run.stdout) == f"box-connect: Connected as {_MEMBER} on [31mred box. {_TAIL}"
    assert "\x1b" not in run.stdout
    with _Server(tok, {"untrusted_text": f"leak {other}"}) as server:
        run = box.run(tok + "\n", "--url", server.url, "--replace")
    assert run.returncode == 0, run.stdout + run.stderr
    assert _last(run.stdout) == f"box-connect: Connected as {_MEMBER}. {_TAIL}"
    _assert_no_token(run.stdout + run.stderr, other)


@pytestmark_posix
def test_a_failed_whoami_keeps_the_exit_code(box: Box) -> None:
    """The fake claude says Connected, and the server refuses the token."""
    tok = _token()
    with _Server(_token(), None) as server:
        run = box.run(tok + "\n", "--url", server.url)
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    lines = run.stdout.rstrip("\n").split("\n")
    assert lines[-2] == (
        "box-connect: could not read the name of this box: initialize answered HTTP 401."
        " The box is connected. An agent on this box can call whoami to see its name.")
    assert lines[-1] == f"box-connect: Connected. {_TAIL}"
    _assert_no_token(out, tok)


@pytestmark_posix
def test_an_unreachable_server_keeps_the_exit_code(box: Box) -> None:
    tok = _token()
    run = box.run(tok + "\n", "--url", "http://127.0.0.1:9/mcp")
    assert run.returncode == 0, run.stdout + run.stderr
    assert "initialize did not reach the server (URLError)" in run.stdout
    assert _last(run.stdout) == f"box-connect: Connected. {_TAIL}"


@pytestmark_posix
def test_no_python_call_gets_the_token(box: Box) -> None:
    """Not in argv and not in the environment, for each python3 call."""
    tok = _token()
    with _Server(tok, {"untrusted_text": "VJ laptop"}) as server:
        run = box.run(tok + "\n", "--url", server.url, METORITE_BOX_TOKEN=_token())
    assert run.returncode == 0, run.stdout + run.stderr
    log = box.py_log.read_text(encoding="utf-8")  # type: ignore[attr-defined]
    # The program text is one argument over many lines. Its last line ends
    # with the six other arguments: paths and fixed words only.
    tail = (f" {server.url} {box.helper} {box.env_file} box-token-helper-refused"
            " could not read the name of this box box-connect")
    assert sum(ln.endswith(tail) for ln in log.splitlines()) == 1
    _assert_no_token(log, tok)
    assert "METORITE_BOX_TOKEN=" not in log


@pytestmark_posix
def test_xtrace_of_the_proof_prints_no_token(box: Box) -> None:
    tok = _token()
    with _Server(tok, {"untrusted_text": "VJ laptop"}) as server:
        run = box.run(tok + "\n", "--url", server.url, xtrace=True)
    assert run.returncode == 0, run.stderr
    _assert_no_token(run.stdout + run.stderr, tok)


@pytestmark_posix
def test_a_variable_of_the_caller_never_runs_as_the_proof(box: Box, tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    tok = _token()
    with _Server(tok, {"untrusted_text": "VJ laptop"}) as server:
        run = box.run(tok + "\n", "--url", server.url,
                      BOX_WHOAMI_PY=f"open({str(marker)!r}, 'w').write('x')")
    assert run.returncode == 0, run.stdout + run.stderr
    assert not marker.exists()
    assert _last(run.stdout).startswith(f"box-connect: Connected as {_MEMBER} on VJ laptop.")


@pytestmark_posix
def test_a_helper_with_no_proof_stops_before_the_token(box: Box, tmp_path: Path) -> None:
    """An old helper next to the script defines no proof. The variable of the
    caller must not fill the gap: the script stops with exit 4."""
    checkout = tmp_path / "old" / "scripts"
    checkout.mkdir(parents=True)
    shutil.copy2(_SCRIPT, checkout / _SCRIPT.name)
    helper = _HELPER.read_text(encoding="utf-8")
    start = helper.index("  BOX_WHOAMI_PY='")
    end = helper.index("'\n  return 0\n", start) + 2
    (checkout / _HELPER.name).write_text(helper[:start] + helper[end:], encoding="utf-8")
    marker = tmp_path / "ran"
    run = subprocess.run(
        ["bash", str(checkout / _SCRIPT.name), "--home", str(box.home), "--config-dir",
         str(box.cfg)], input=_token() + "\n", cwd=box.home, capture_output=True, text=True,
        encoding="utf-8", timeout=60, check=False,
        env=box.env(BOX_WHOAMI_PY=f"open({str(marker)!r}, 'w').write('x')"))
    assert run.returncode == 4, run.stdout + run.stderr
    assert "does not define TOKEN_RE, REFUSED_BEARER and BOX_WHOAMI_PY" in run.stderr
    assert not marker.exists()
    assert not box.env_file.exists()


def test_one_copy_of_the_proof() -> None:
    """The helper holds the proof. The two scripts run it and hold no copy."""
    helper = _HELPER.read_text(encoding="utf-8")
    assert helper.count("BOX_WHOAMI_PY='") == 1
    for script in (_SCRIPT, _SWITCH):
        text = script.read_text(encoding="utf-8")
        assert '{"name": "whoami"' not in text and "urllib.request" not in text, script.name
        assert 'BOX_WHOAMI_PY=""' in text, script.name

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
7. The token check after the cut to 60, at the edge or in the script: the
   ``*_token_shape_is_null`` cases and
   ``test_the_script_shows_no_part_of_a_token_in_the_name``.
8. A ``print`` of the last line in place of the UTF-8 bytes:
   ``test_a_cjk_name_on_an_ascii_stdout_still_proves_the_token``.
10. No run rule of 24 at the edge or in the script: the
    ``*_token_body*`` cases.
9. No ``except Exception`` in ``call``: ``test_a_broken_answer_gives_one_plain_line``
   and ``test_a_bad_address_gives_one_plain_line``.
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
    dirty = "  VJ‮ \x1b[2J\x00 laptop\n\t" + "xyz." * 20  # no run of 24 (fix round 2)
    got = tools.box_connection_name(_caller("box", dirty))
    assert got == {"untrusted_text": agent_oauth.clean_agent_name(dirty, tools.AGENT_PLACE_MAX)}
    text = got["untrusted_text"]
    assert text.startswith("VJ [2J laptop xyz.")
    assert len(text) == tools.AGENT_PLACE_MAX
    assert not any(ord(c) < 32 or c in "‮\x7f" for c in text)


@pytest.mark.parametrize("name", ["", "   ", "​‮"])
def test_an_empty_name_is_null(name: str) -> None:
    assert tools.box_connection_name(_caller("box", name)) is None


def _part() -> str:
    """``mbt_`` and 10 token characters, with no whole token after it."""
    return _token()[:14]


#: BOX-ON-2 fix round 1. Each name holds a token or the start of one, and no
#: case cuts its input. The gateway takes a box name of up to 100 characters
#: (``agent_access._box_name_ok``). A check after the cut to 60 let 36 of the
#: 43 secret characters out for the case ``after_20``.
_TOKEN_NAMES = {
    "at_0": lambda: _token(),
    "after_20": lambda: "x" * 20 + _token(),
    "after_55": lambda: "x" * 55 + _token(),  # 102: past the gateway limit, still safe
    "cut_by_the_cap": lambda: "x" * 52 + _token(),
    "max_100": lambda: "x" * 53 + _token(),
    "part_only": lambda: "my box " + _part(),
    "part_upper": lambda: "my box " + _part().upper(),
    "zero_width_split": lambda: (lambda t: t[:20] + "\u200b" + t[20:])(_token()),
}


@pytest.mark.parametrize("case", sorted(_TOKEN_NAMES))
def test_a_name_with_a_box_token_shape_is_null(case: str) -> None:
    name = _TOKEN_NAMES[case]()
    assert case != "max_100" or len(name) == 100
    assert tools.box_connection_name(_caller("box", name)) is None


#: BOX-ON-2 fix round 2. The body of a token with no ASCII ``mbt_`` and 8
#: token characters before it. Each holds a run of 24 or more token
#: characters, so each shows no name.
_SEPARATORS = {"space": " ", "dot": ".", "nbsp": "\u00a0", "line_sep": "\u2028",
               "para_sep": "\u2029", "acute": "\u0301", "cgj": "\u034f",
               "vs16": "\ufe0f", "hangul_filler": "\u3164"}
_BODY_NAMES = {
    "body_alone": lambda t: "box " + t[4:],
    "prefix_then_space": lambda t: "mbt_ " + t[4:],
    "full_width_prefix": lambda t: "\uff4d\uff42\uff54\uff3f" + t[4:],
    **{f"split_{k}": (lambda sep: lambda t: t[:7] + sep + t[7:])(v)
       for k, v in _SEPARATORS.items()},
}


@pytest.mark.parametrize("case", sorted(_BODY_NAMES))
def test_a_name_with_a_token_body_is_null(case: str) -> None:
    tok = _token()
    assert tools.box_connection_name(_caller("box", _BODY_NAMES[case](tok))) is None


#: Names that a member gives a box. None holds a run of 24 or more.
_PLAIN_NAMES = [
    "metorite-home", "VJ laptop", "aroh-dev-1", "\u6771\u4eac box \u00e9 \U0001f680",
    "metorite-home-lane-1.aroh-dev-box-2.vj-laptop-3.ci-runner-4",
    "a" * 23 + " " + "b" * 23,
]


@pytest.mark.parametrize("name", _PLAIN_NAMES)
def test_a_plain_name_still_shows(name: str) -> None:
    assert tools.box_connection_name(_caller("box", name)) == {"untrusted_text": name}


def test_a_run_of_24_shows_no_name() -> None:
    assert len(_PLAIN_NAMES[4]) == 59
    assert tools.BOX_NAME_RUN_MAX == 23
    assert tools.box_connection_name(_caller("box", "a" * 24)) is None
    assert tools.box_connection_name(_caller("box", "a" * 23)) == {"untrusted_text": "a" * 23}


def test_a_token_split_by_a_space_is_two_words() -> None:
    """A space splits the shape, so no whole token and no 8-character start
    remain. Decided: such a name shows, cut to 60 characters."""
    tok = _token()
    name = f"{tok[:7]} {tok[7:11]} box"
    assert tools.box_connection_name(_caller("box", name)) == {"untrusted_text": name}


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
    assert set(schema["required"]) == set(tools.WHOAMI_KEYS) - {
        "connection_name", "studio_access"}


# ── 2. The script: scripts/box_connect.sh ──────────────────────────────────

class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_a: object) -> None:
        return

    def _cut(self) -> None:
        """A broken answer: no HTTP status line, then the end of the link.
        ``http.client`` raises ``BadStatusLine``, which is no ``OSError``. A
        short body does not raise: ``read(amt)`` gives the bytes it got."""
        self.wfile.write(b"garbage\r\n\r\n")
        self.close_connection = True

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
        elif body.get("method") == "tools/call" and srv.cut:
            self._cut()
            return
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
        self.cut = False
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
    # BOX-ON-3 item 1: a box name is never empty, so a null name was hidden.
    assert run.stdout.rstrip("\n").split("\n")[-2] == _WHY


#: BOX-ON-3 item 1. The line before the last when the name is hidden.
_WHY = ("box-connect: the box name is not shown here or on the Agents map, because it"
        " can hold a box token: mbt_ and 8 more characters, or a run of 24 or more"
        " letters, digits, dashes and underscores. To show a name, make the next token"
        " with a space or a dot in that run.")


@pytestmark_posix
def test_a_shown_name_gets_no_why_line(box: Box) -> None:
    tok = _token()
    with _Server(tok, {"untrusted_text": "VJ laptop"}) as server:
        run = box.run(tok + "\n", "--url", server.url)
    assert run.returncode == 0, run.stdout + run.stderr
    assert _WHY not in run.stdout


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


# ── 3. Fix round 1: the token before the cut, the locale, every fault ─────

@pytestmark_posix
@pytest.mark.parametrize("case", ["after_20", "after_55", "cut_by_the_cap", "max_100",
                                  "part_only"])
def test_the_script_shows_no_part_of_a_token_in_the_name(box: Box, case: str) -> None:
    """The server may send a raw name. The script checks before its cut."""
    tok = _token()
    name = _TOKEN_NAMES[case]()
    with _Server(tok, {"untrusted_text": name}) as server:
        run = box.run(tok + "\n", "--url", server.url)
    assert run.returncode == 0, run.stdout + run.stderr
    assert _last(run.stdout) == f"box-connect: Connected as {_MEMBER}. {_TAIL}"
    secret = name[name.lower().index("mbt_") + 4:]
    assert secret[:4] not in run.stdout + run.stderr


def _proof(server: _Server, box: Box, url: str | None = None,
           ascii_stdout: bool = False) -> subprocess.CompletedProcess:
    """Run BOX_WHOAMI_PY alone, the way the two scripts run it. With
    *ascii_stdout*, ``sys.stdout`` refuses each character above ASCII, as a
    latin-1 or C locale with no UTF-8 coercion does for a CJK name. The
    ``-I`` flag ignores PYTHONIOENCODING, so a wrapper sets it."""
    program = subprocess.run(
        ["bash", "-c", '. "$1"; printf %s "$BOX_WHOAMI_PY"', "x", str(_HELPER)],
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=True).stdout
    args = [url or server.url, str(box.helper), str(box.env_file), "box-token-helper-refused",
            "proof", "test"]
    if ascii_stdout:
        wrap = ("import io, sys; src = open(sys.argv[1], encoding='utf-8').read();"
                " sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='ascii');"
                " sys.argv = ['-c'] + sys.argv[2:]; exec(compile(src, '<proof>', 'exec'))")
        prog_file = box.home.parent / "proof.py"
        prog_file.write_text(program, encoding="utf-8")
        cmd = [sys.executable, "-I", "-c", wrap, str(prog_file), *args]
    else:
        cmd = [sys.executable, "-I", "-c", program, *args]
    return subprocess.run(cmd, capture_output=True, timeout=60, check=False,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(box.home)})


@pytestmark_posix
def test_a_cjk_name_on_an_ascii_stdout_still_proves_the_token(box: Box) -> None:
    """P3-a. A print to a latin-1 stdout raised UnicodeEncodeError, and the
    org switch then put the old box.env back with exit 10."""
    tok = _token()
    with _Server(tok, None) as server:
        assert box.run(tok + "\n", "--url", server.url).returncode == 0
        server.name = {"untrusted_text": "東京 box \U0001f680"}
        run = _proof(server, box, ascii_stdout=True)
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    assert run.stdout == f"{_MEMBER}\t{_ORG}\t東京 box \U0001f680\n".encode()


@pytestmark_posix
def test_a_broken_answer_gives_one_plain_line(box: Box) -> None:
    """P3-b. A broken status line raised ``BadStatusLine`` as a traceback."""
    tok = _token()
    with _Server(tok, None) as server:
        server.cut = True
        run = box.run(tok + "\n", "--url", server.url)
        direct = _proof(server, box)
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    assert "Traceback" not in out
    lines = run.stdout.rstrip("\n").split("\n")
    assert lines[-2].startswith(
        "box-connect: could not read the name of this box: tools/call failed (")
    assert lines[-1] == f"box-connect: Connected. {_TAIL}"
    assert direct.returncode == 1
    assert direct.stderr.decode().startswith("proof: tools/call failed (")
    assert b"Traceback" not in direct.stderr


@pytestmark_posix
@pytest.mark.parametrize("url", ["https://a:b:c/mcp", "http://127.0.0.1:99999/mcp",
                                 "http://[::1/mcp"])
def test_a_bad_address_gives_one_plain_line(box: Box, url: str) -> None:
    """P3-b. A bad host or port raised ValueError or OverflowError."""
    tok = _token()
    with _Server(tok, None) as server:
        assert box.run(tok + "\n", "--url", server.url).returncode == 0
        run = _proof(server, box, url=url)
    err = run.stderr.decode("utf-8", "replace")
    assert run.returncode == 1, err
    assert "Traceback" not in err
    assert err.startswith("proof: initialize ") and err.count("\n") == 1, err


@pytestmark_posix
def test_a_bad_port_keeps_the_exit_code_of_the_script(box: Box) -> None:
    tok = _token()
    run = box.run(tok + "\n", "--url", "http://127.0.0.1:99999/mcp")
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    assert "Traceback" not in out
    assert "could not read the name of this box: initialize " in run.stdout
    assert _last(run.stdout) == f"box-connect: Connected. {_TAIL}"


@pytestmark_posix
@pytest.mark.parametrize("case", ["body_alone", "prefix_then_space", "full_width_prefix",
                                  "split_dot", "split_acute", "split_hangul_filler"])
def test_the_script_shows_no_token_body(box: Box, case: str) -> None:
    """Fix round 2. The server sends the raw name. The script refuses the run."""
    tok = _token()
    fake = _token()
    with _Server(tok, {"untrusted_text": _BODY_NAMES[case](fake)}) as server:
        run = box.run(tok + "\n", "--url", server.url)
    assert run.returncode == 0, run.stdout + run.stderr
    assert _last(run.stdout) == f"box-connect: Connected as {_MEMBER}. {_TAIL}"
    _assert_no_token(run.stdout + run.stderr, fake)


@pytestmark_posix
@pytest.mark.parametrize("name", [_PLAIN_NAMES[2], _PLAIN_NAMES[3], _PLAIN_NAMES[4]])
def test_the_script_shows_a_plain_name(box: Box, name: str) -> None:
    tok = _token()
    with _Server(tok, {"untrusted_text": name}) as server:
        run = box.run(tok + "\n", "--url", server.url)
    assert run.returncode == 0, run.stdout + run.stderr
    assert _last(run.stdout) == f"box-connect: Connected as {_MEMBER} on {name}. {_TAIL}"


# ── BOX-ON-3 items 3 and 6: Python 3.6, and one rule on two machines ────────

def _program() -> str:
    return subprocess.run(
        ["bash", "-c", '. "$1"; printf %s "$BOX_WHOAMI_PY"', "x", str(_HELPER)],
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=True).stdout


def test_the_proof_takes_no_keyword_of_python_3_7() -> None:
    """Item 3. ``capture_output`` and ``text`` of ``subprocess.run`` are new in
    Python 3.7. On a box with 3.6, they raised a TypeError and a traceback."""
    import ast
    tree = ast.parse(_program(), feature_version=(3, 6))
    words = {kw.arg for node in ast.walk(tree) if isinstance(node, ast.Call)
             for kw in node.keywords}
    assert not words & {"capture_output", "text"}, words


#: Item 6. One list of names for the two copies of the rule: the server
#: (``agent_oauth.box_name_shown``) and the proof on the box
#: (``BOX_WHOAMI_PY``). Each kind of case is here: a plain name, a cut, a
#: token, its start, a body, each separator, white space and marks.
def _drift_names() -> list[str]:
    tok = _token()
    names = [*_PLAIN_NAMES, "x" * 70, "  two   spaces  ", "tab\tand\nnewline",
             "caf\u00e9-box", "e\u0301-box", "\u200bzero-width\u200b box",
             "metorite-home-builder-lane-2", "gke-prod-default-pool-1a2b3c4d-xyz9",
             f"{tok[:7]} {tok[7:11]} box", "a" * 23, "a" * 24,
             "x" * 20 + tok[:20] + "\u034f" + tok[20:],
             # Only the probe joins these: each run is 23 or fewer, and no
             # ASCII "mbt_" and 8 characters stand together.
             "box " + tok[:7] + "\u034f" + tok[7:30] + "\u034f" + tok[30:],
             "box " + tok[:7] + "\u3164" + tok[7:30] + "\u3164" + tok[30:],
             "box \uff4d\uff42\uff54\uff3f" + tok[4:14]]
    names += [make() for make in _TOKEN_NAMES.values()]
    names += [make(tok) for make in _BODY_NAMES.values()]
    return names


@pytestmark_posix
def test_the_server_and_the_proof_show_the_same_name(box: Box) -> None:
    """Item 6. The name rule lives in ``agent_oauth`` and in ``BOX_WHOAMI_PY``,
    on two machines. The proof gets the raw name here, so a change to one
    copy and not to the other fails this test."""
    tok = _token()
    with _Server(tok, None) as server:
        assert box.run(tok + "\n", "--url", server.url).returncode == 0
        for name in _drift_names():
            server.name = {"untrusted_text": name}
            run = _proof(server, box)
            assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
            shown = run.stdout.decode("utf-8").rstrip("\n").split("\t")[2]
            want = agent_oauth.box_name_shown(name, tools.AGENT_PLACE_MAX) or ""
            assert shown == want, repr(name)

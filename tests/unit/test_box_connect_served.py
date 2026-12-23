"""The one command that connects a fresh box (BOX-ON-0, task 4779).

The app serves ``/connect-box.sh``, and a member runs it with one line:

    bash <(curl -fsSL https://app.metorite.com/connect-box.sh)

The build makes that text from ``scripts/box_connect.sh`` and the header
helper (``workbench/control_plane/src/lib/connectBoxBuild.mjs``). This file
builds the text with node, serves it on 127.0.0.1, and runs the line for real
on a pseudo terminal. ``claude`` is the fake of
``test_box_token_secret_rules.py``. Each sample token is made at run time, so
the repo holds no token literal. The secret rules of the repo script are in
that file. The vitest ``connectBoxScripts.test.ts`` fences the route.

Mutations that turn this file red (R7):

1. A served script that reads the token from stdin: ``test_no_pipe_can_give_the_token``.
2. A served script that prints the token, or puts it in an argument or in the
   environment: ``test_the_one_command_connects_a_fresh_box`` and
   ``test_xtrace_prints_no_token``.
3. A last line with no braces: ``test_a_cut_download_runs_nothing``.
4. A build that leaves the name of our brand in another brand's script, or an
   output that prints it: the ``*_another_brand_*`` cases.
9. A claude call that gets the terminal as its input:
   ``test_no_claude_call_of_a_replace_gets_the_terminal``. The real client
   case is in ``test_box_token_claude_client.py``.
5. A build with no second helper name for our brand:
   ``test_our_boxes_keep_the_old_helper_name``.
6. A build that keeps the temp copy of the helper:
   ``test_the_one_command_connects_a_fresh_box``.
7. No ``~/.local/bin`` fallback for claude:
   ``test_a_claude_that_is_not_on_the_path_yet_is_found``.
8. A close-route command that does not close the route:
   ``test_the_printed_command_closes_the_project_route``.
"""
from __future__ import annotations

import fcntl
import json
import os
import pty
import re
import select
import shlex
import shutil
import stat
import subprocess
import sys
import termios
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tests.unit.test_box_token_secret_rules import _FAKE_CLAUDE, _assert_no_token, _token

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("curl") is None or shutil.which("node") is None,
    reason="needs a POSIX pty, curl and node",
)

_ROOT = Path(__file__).resolve().parents[2]
_BUILD = _ROOT / "workbench" / "control_plane" / "src" / "lib" / "connectBoxBuild.mjs"
_CONNECT = _ROOT / "scripts" / "box_connect.sh"
_HELPER = _ROOT / "scripts" / "metorite_box_headers.sh"
_PROMPT = "does not show): "
_INSTALL_PROMPT = "Nothing shows while you type: "

_OURS = {"product": "Metorite", "key": "metorite", "appHost": "app.metorite.com",
         "mcpUrl": "https://mcp.metorite.com/mcp"}
_AROH = {"product": "Aroh", "key": "aroh", "appHost": "app.aroh.example",
         "mcpUrl": "https://mcp.aroh.example/mcp"}

_NODE = """
import { readFileSync } from "node:fs";
const [build, connect, helper, target] = process.argv.slice(1);
const { buildConnectScript } = await import(build);
process.stdout.write(buildConnectScript({
  connectSource: readFileSync(connect, "utf8"),
  helperSource: readFileSync(helper, "utf8"),
  target: JSON.parse(target),
}));
"""


def _build(target: dict[str, str]) -> str:
    """The served text, made by the same module as the app route."""
    run = subprocess.run(
        [shutil.which("node") or "node", "--input-type=module", "-e", _NODE, "--",
         _BUILD.as_uri(), str(_CONNECT), str(_HELPER), json.dumps(target)],
        capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert run.returncode == 0, run.stderr
    return run.stdout


@pytest.fixture(scope="module")
def ours() -> str:
    return _build(_OURS)


@pytest.fixture(scope="module")
def aroh() -> str:
    return _build(_AROH)


# ── The local app and the fresh box ────────────────────────────────────────

class _App:
    """Serves the script at ``/connect-box.sh``, and records each request."""

    def __init__(self) -> None:
        self.script = ""
        self.requests: list[tuple[str, str | None]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a: object) -> None:
                return

            def do_GET(self) -> None:
                outer.requests.append((self.path, self.headers.get("Authorization")))
                found = self.path == "/connect-box.sh"
                body = outer.script.encode() if found else b"no"
                self.send_response(200 if found else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


@pytest.fixture
def app(ours: str) -> Iterator[_App]:
    served = _App()
    served.script = ours
    yield served
    served.close()


class _Fresh:
    """A temp HOME with no checkout, and a PATH that the test controls."""

    def __init__(self, tmp: Path, app: _App) -> None:
        self.app = app
        self.home = tmp / "home"
        self.home.mkdir()
        self.tmp = tmp / "t"
        self.tmp.mkdir()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.log = tmp / "claude_calls.jsonl"
        self.token = _token()
        self.fake_claude(self.bin / "claude")

    @staticmethod
    def fake_claude(path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_FAKE_CLAUDE, encoding="utf-8")
        path.chmod(0o755)

    def env(self, **extra: str) -> dict[str, str]:
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.home), "LANG": "C.UTF-8",
               "TMPDIR": str(self.tmp), "FAKE_CLAUDE_LOG": str(self.log), "TERM": "dumb"}
        env.update(extra)
        return env

    @property
    def url(self) -> str:
        return f"{self.app.origin}/mcp"

    def line(self, *args: str, shell: str = "bash") -> str:
        """The one command of the dialog, with a local MCP address."""
        tail = " ".join(shlex.quote(a) for a in ("--url", self.url, *args))
        return f"{shell} <(curl -fsSL {self.app.origin}/connect-box.sh) {tail}"

    def run(self, *args: str, reply: str | None = None, shell: str = "bash",
            line: str | None = None, install_reply: str | None = "n",
            **extra: str) -> tuple[int, str]:
        return _on_tty(["bash", "-c", line or self.line(*args, shell=shell)], self.env(**extra),
                       self.home, self.token if reply is None else reply, install_reply)

    def calls(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(ln) for ln in self.log.read_text(encoding="utf-8").splitlines()]

    def env_file(self, key: str = "metorite") -> Path:
        return self.home / ".config" / key / "box.env"

    def helper(self, name: str = "mcp-box-headers") -> Path:
        return self.home / ".local" / "bin" / name

    def entries(self) -> dict:
        path = self.home / ".claude.json"
        return json.loads(path.read_text(encoding="utf-8"))["mcpServers"] if path.exists() else {}

    def nothing_written(self) -> None:
        assert not (self.home / ".config").exists()
        assert not (self.home / ".local" / "bin" / "mcp-box-headers").exists()
        assert self.calls() == []


def _on_tty(cmd: list[str], env: dict[str, str], cwd: Path, reply: str,
            install_reply: str | None = "n") -> tuple[int, str]:
    """Run *cmd* with a pseudo terminal as its controlling terminal. Type
    *reply* after the hidden prompt, and only when the echo is off. Type
    *install_reply* once after the install question of the script ("[y/N] ").
    ``None`` types nothing there, so the test can see a script that waits."""
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        cmd, stdin=slave, stdout=slave, stderr=slave, env=env, cwd=cwd, close_fds=True,
        start_new_session=True,
        preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
    )
    os.close(slave)
    seen = b""
    typed = False
    asked = install_reply is None
    asked_at = 0.0
    deadline = time.monotonic() + 60
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master], [], [], 0.05)
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                seen += chunk
                continue
            if not asked and _INSTALL_PROMPT.encode() in seen:
                # Type when the echo is off, as for the token. A script that never
                # turns it off gets the reply after 3 s, so its leak shows.
                asked_at = asked_at or time.monotonic()
                if not (termios.tcgetattr(master)[3] & termios.ECHO) \
                        or time.monotonic() - asked_at > 3:
                    os.write(master, (install_reply or "").encode() + b"\n")
                    asked = True
                continue
            if not typed and _PROMPT.encode() in seen \
                    and not (termios.tcgetattr(master)[3] & termios.ECHO):
                os.write(master, reply.encode() + b"\n")
                typed = True
                continue
            if proc.poll() is not None:
                break
        rc = proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
        os.close(master)
    return rc, seen.decode("utf-8", "replace").replace("\r\n", "\n")


@pytest.fixture
def fresh(tmp_path: Path, app: _App) -> _Fresh:
    return _Fresh(tmp_path, app)


def _last(out: str) -> str:
    return out.rstrip("\n").split("\n")[-1]


_DONE = ("box-connect: Connected. The Agents map shows this box under its name when its "
         "first agent starts work.")


# ── 1. The whole path ──────────────────────────────────────────────────────

def test_the_one_command_connects_a_fresh_box(fresh: _Fresh, app: _App, ours: str) -> None:
    rc, out = fresh.run()
    assert rc == 0, out
    assert _last(out) == _DONE
    _assert_no_token(out, fresh.token)
    env_file = fresh.env_file()
    assert env_file.read_text(encoding="utf-8") == f"METORITE_BOX_TOKEN={fresh.token}\n"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    helper = fresh.helper()
    assert stat.S_IMODE(helper.stat().st_mode) == 0o700
    inline = ours.split("cat <<'BOX_HEADERS_EOF'\n", 1)[1].split("\nBOX_HEADERS_EOF\n", 1)[0]
    assert helper.read_text(encoding="utf-8") == inline + "\n"
    assert fresh.entries()["metorite"] == {
        "type": "http", "url": fresh.url, "headersHelper": f"{helper} {env_file}"}
    # No child got the token in argv or in its environment.
    calls = fresh.calls()
    assert [c["argv"][:2] for c in calls] == [["mcp", "add-json"], ["mcp", "get"], ["mcp", "list"]]
    for call in calls:
        _assert_no_token(json.dumps(call), fresh.token)
        assert call["env_token_sha"] is None
        # The real client stops under `timeout` when it gets the terminal.
        assert call["stdin_tty"] is False, call["argv"]
    _assert_no_token((fresh.home / ".claude.json").read_text(encoding="utf-8"), fresh.token)
    # One download, with no header. The temp copy of the helper is gone.
    assert app.requests == [("/connect-box.sh", None)]
    assert list(fresh.tmp.iterdir()) == []


def test_no_claude_call_of_a_replace_gets_the_terminal(fresh: _Fresh) -> None:
    """Both remove calls too. Mutation: one claude call with no ``</dev/null``."""
    old = {"type": "http", "url": "https://old.example/mcp"}
    (fresh.home / ".claude.json").write_text(json.dumps({
        "mcpServers": {"metorite": old},
        "projects": {str(fresh.home): {"mcpServers": {"metorite": old}}}}), encoding="utf-8")
    rc, out = fresh.run("--replace")
    assert rc == 0, out
    calls = fresh.calls()
    assert [c["argv"][:2] for c in calls] == [
        ["mcp", "remove"], ["mcp", "remove"], ["mcp", "add-json"], ["mcp", "get"],
        ["mcp", "list"]]
    assert [c["stdin_tty"] for c in calls] == [False] * 5


def test_our_boxes_keep_the_old_helper_name(fresh: _Fresh) -> None:
    """The session hook runs the old name with NO argument, and the answer
    watcher runs it with the path of box.env."""
    rc, out = fresh.run()
    assert rc == 0, out
    old = fresh.helper("metorite-box-headers")
    assert old.read_bytes() == fresh.helper().read_bytes()
    assert stat.S_IMODE(old.stat().st_mode) == 0o700 and not old.is_symlink()
    for args in ([], [str(fresh.env_file())]):
        run = subprocess.run([str(old), *args], env=fresh.env(), capture_output=True, text=True,
                             encoding="utf-8", timeout=30, check=False)
        assert json.loads(run.stdout) == {"Authorization": f"Bearer {fresh.token}"}


def test_a_replace_after_the_command_reaches_the_script(fresh: _Fresh) -> None:
    (fresh.home / ".claude.json").write_text(json.dumps({"mcpServers": {"metorite": {
        "type": "http", "url": "https://old.example/mcp"}}}), encoding="utf-8")
    rc, out = fresh.run()
    assert rc == 5, out
    assert "Run again with --replace" in out
    assert fresh.entries()["metorite"]["url"] == "https://old.example/mcp"
    rc, out = fresh.run("--replace")
    assert rc == 0, out
    assert _last(out) == _DONE
    assert fresh.entries()["metorite"]["url"] == fresh.url


def test_xtrace_prints_no_token(fresh: _Fresh) -> None:
    rc, out = fresh.run(shell="bash -x")
    assert rc == 0, out
    _assert_no_token(out, fresh.token)


def test_a_token_as_an_argument_is_not_printed(fresh: _Fresh, app: _App) -> None:
    rc, out = fresh.run(fresh.token)
    assert rc == 2, out
    _assert_no_token(out, fresh.token)
    fresh.nothing_written()


@pytest.mark.parametrize("option", ["--project", "--home", "--config-dir", "--url"])
def test_a_token_as_an_option_value_is_not_printed(fresh: _Fresh, option: str) -> None:
    """Task 4832. The served script is the repo script, so its messages pass
    through the same ``redact``. The token is the value of one option."""
    token = _token()
    rc, out = fresh.run(option, token)
    assert rc != 0, out
    _assert_no_token(out, token)
    _assert_no_token(out, fresh.token)


@pytest.mark.parametrize("shell", ["bash -x", "env SHELLOPTS=xtrace bash"])
def test_xtrace_with_a_token_argument_prints_no_token(fresh: _Fresh, shell: str) -> None:
    """Two mistakes at once: a traced shell, and the token as an argument.
    The script refuses the argument, and the trace shows no token.

    Mutation: drop the ``set +x`` line before the last line of the served
    script, and bash prints the call with the token."""
    rc, out = fresh.run(fresh.token, shell=shell)
    assert rc == 2, out
    _assert_no_token(out, fresh.token)
    fresh.nothing_written()


def test_the_help_needs_no_file(fresh: _Fresh) -> None:
    rc, out = fresh.run("--help")
    assert rc == 0, out
    assert "--replace" in out and "never an argument" in out
    fresh.nothing_written()


# ── 2. The token comes from the terminal only ──────────────────────────────

def test_a_pipe_into_bash_still_asks_at_the_terminal(fresh: _Fresh, app: _App) -> None:
    line = (f"curl -fsSL {app.origin}/connect-box.sh "
            f"| bash -s -- --url {shlex.quote(fresh.url)}")
    rc, out = fresh.run(line=line)
    assert rc == 0, out
    _assert_no_token(out, fresh.token)


def test_no_pipe_can_give_the_token(fresh: _Fresh, ours: str, tmp_path: Path) -> None:
    script = tmp_path / "connect.sh"
    script.write_text(ours, encoding="utf-8")
    run = subprocess.run(
        ["bash", str(script), "--url", fresh.url], input=fresh.token + "\n", env=fresh.env(),
        cwd=fresh.home, capture_output=True, text=True, encoding="utf-8", timeout=60,
        check=False, start_new_session=True)
    assert run.returncode == 2, run.stdout + run.stderr
    assert "there is no terminal" in run.stderr
    _assert_no_token(run.stdout + run.stderr, fresh.token)
    fresh.nothing_written()


def test_a_bad_token_writes_nothing(fresh: _Fresh) -> None:
    bad = _token()[:-1]
    rc, out = fresh.run(reply=bad)
    assert rc == 3, out
    _assert_no_token(out, bad)
    fresh.nothing_written()


def test_the_address_rule_of_the_repo_script_stays(fresh: _Fresh, app: _App) -> None:
    line = fresh.line().replace(shlex.quote(fresh.url), "http://evil.example/mcp")
    rc, out = fresh.run(line=line)
    assert rc == 2, out
    assert "--url must be https://" in out
    fresh.nothing_written()


# ── 3. A cut download ──────────────────────────────────────────────────────

def test_a_cut_download_runs_nothing(ours: str, tmp_path: Path) -> None:
    text = ours.encode()
    log = tmp_path / "ran.log"
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    # Each external command that the script can call only records its name.
    for name in ("bash", "cat", "chmod", "claude", "env", "grep", "head", "id", "mkdir",
                 "mktemp", "mv", "python3", "rm", "sed", "stat", "timeout"):
        stub = stubs / name
        stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 1\n', encoding="utf-8")
        stub.chmod(0o755)
    bash = shutil.which("bash")
    assert bash
    last = text.rstrip(b"\n").rfind(b"\n") + 1
    # Each line end, and each byte of the last line.
    cuts = {i + 1 for i, byte in enumerate(text[:last]) if byte == 0x0A}
    cuts |= set(range(last, len(text.rstrip(b"\n"))))
    assert len(cuts) > 250
    script = tmp_path / "cut.sh"

    def run(body: bytes) -> None:
        script.write_bytes(body)
        subprocess.run([bash, str(script), "--no-verify"], stdin=subprocess.DEVNULL,
                       env={"PATH": str(stubs), "HOME": str(tmp_path), "TMPDIR": str(tmp_path)},
                       capture_output=True, timeout=30, check=False, start_new_session=True)

    for cut in sorted(cuts):
        run(text[:cut])
        assert not log.exists(), (cut, text[max(0, cut - 80):cut], log.read_text(encoding="utf-8"))
    # The control: the whole script does act, so a stub can see an act.
    run(text)
    assert log.exists()


# ── 4. Another brand ───────────────────────────────────────────────────────

def test_the_script_of_another_brand_names_no_other_brand(aroh: str) -> None:
    assert [ln for ln in aroh.split("\n") if re.search("metorite|hathi|fracktal", ln, re.I)] == []
    assert "BOX_NAME='aroh'" in aroh and "BOX_MCP_URL='https://mcp.aroh.example/mcp'" in aroh


@pytest.mark.parametrize("mode", ["ok", "reject"])
def test_a_run_of_another_brand_says_no_other_brand(
        fresh: _Fresh, app: _App, aroh: str, mode: str) -> None:
    app.script = aroh
    rc, out = fresh.run(FAKE_CLAUDE_MODE=mode)
    assert rc == (0 if mode == "ok" else 7), out
    assert not re.search("metorite", out, re.I), out
    env_file = fresh.env_file("aroh")
    assert env_file.read_text(encoding="utf-8") == f"AROH_BOX_TOKEN={fresh.token}\n"
    assert not (fresh.home / ".config" / "metorite").exists()
    assert sorted(p.name for p in fresh.helper().parent.iterdir()) == ["mcp-box-headers"]
    assert fresh.entries()["aroh"]["headersHelper"] == f"{fresh.helper()} {env_file}"
    assert "metorite" not in fresh.entries()
    run = subprocess.run([str(fresh.helper())], env=fresh.env(), capture_output=True,
                         text=True, encoding="utf-8", timeout=30, check=False)
    assert json.loads(run.stdout) == {"Authorization": f"Bearer {fresh.token}"}


# ── 5. A missing tool ──────────────────────────────────────────────────────

def test_a_claude_that_is_not_on_the_path_yet_is_found(fresh: _Fresh) -> None:
    """The installer of step 2 writes ``~/.local/bin/claude``. The shell that
    ran it does not have that folder on its PATH."""
    (fresh.bin / "claude").unlink()
    fresh.fake_claude(fresh.home / ".local" / "bin" / "claude")
    rc, out = fresh.run()
    assert rc == 0, out
    assert "put ~/.local/bin on your PATH" in out
    assert _last(out) == _DONE


def test_a_missing_claude_says_how_to_install_it(fresh: _Fresh) -> None:
    (fresh.bin / "claude").unlink()
    if shutil.which("claude", path="/usr/bin:/bin"):
        pytest.skip("this machine has claude in /usr/bin")
    rc, out = fresh.run()
    assert rc == 4, out
    assert "Install Claude Code first: curl -fsSL https://claude.ai/install.sh | bash" in out
    assert _PROMPT not in out
    fresh.nothing_written()


# ── 5b. The offer to install Claude Code (BOX-ON-1, task 4779) ─────────────

_REAL_CURL = shutil.which("curl", path="/usr/bin:/bin") or "/usr/bin/curl"

# A curl that passes every other address to the real curl. For the installer
# address it records its argv, its environment and its input, and it copies the
# file of FAKE_INSTALLER_FILE to the -o file. No network is used.
_FAKE_CURL = r"""#!/usr/bin/env python3
import json, os, shutil, sys
args = sys.argv[1:]
url = next((a for a in args if a.startswith("http")), "")
if url != "https://claude.ai/install.sh":
    os.execv(os.environ["REAL_CURL"], [os.environ["REAL_CURL"], *args])
rec = {"argv": args, "env": dict(os.environ), "stdin": os.readlink("/proc/self/fd/0")}
with open(os.environ["FAKE_CURL_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(rec) + "\n")
mode = os.environ.get("FAKE_CURL_MODE", "ok")
if mode == "fail":
    print("curl: (22) The requested URL returned error: 404", file=sys.stderr)
    sys.exit(22)
if mode == "big" and "--max-filesize" in args:
    print("curl: (63) Maximum file size exceeded", file=sys.stderr)
    sys.exit(63)
out = args[args.index("-o") + 1] if "-o" in args else None
if out is None:
    sys.exit(2)
with open(out, "wb") as fh:
    if mode != "empty":
        with open(os.environ["FAKE_INSTALLER_FILE"], "rb") as src:
            shutil.copyfileobj(src, fh)
"""

# The fake installer. It records what it can see, then puts the fake claude in
# ~/.local/bin as the real installer does.
_FAKE_INSTALLER = r"""#!/usr/bin/env bash
{ echo "ARGV: $*"; echo "STDIN: $(readlink /proc/$$/fd/0)"; tr '\0' ' ' </proc/$$/cmdline; echo; env; } >"$FAKE_INSTALLER_LOG"
case "${FAKE_INSTALLER_MODE:-ok}" in
  fail) echo "installer: no space left" >&2; exit 3 ;;
  nothing) exit 0 ;;
esac
mkdir -p "$HOME/.local/bin"
cp "$FAKE_CLAUDE_SRC" "$HOME/.local/bin/claude"
chmod 755 "$HOME/.local/bin/claude"
"""


class _Offer:
    """A fresh box with no claude, a fake curl and a fake installer."""

    def __init__(self, fresh: _Fresh, tmp_path: Path) -> None:
        self.fresh = fresh
        (fresh.bin / "claude").unlink()
        fake_claude = tmp_path / "fake_claude_src"
        fake_claude.write_text(_FAKE_CLAUDE, encoding="utf-8")
        installer = tmp_path / "fake_installer_src"
        installer.write_text(_FAKE_INSTALLER, encoding="utf-8")
        curl = fresh.bin / "curl"
        curl.write_text(_FAKE_CURL, encoding="utf-8")
        curl.chmod(0o755)
        self.curl_log = tmp_path / "curl_calls.jsonl"
        self.installer_log = tmp_path / "installer_seen.txt"
        self.env = {
            "REAL_CURL": _REAL_CURL, "FAKE_CURL_LOG": str(self.curl_log),
            "FAKE_INSTALLER_FILE": str(installer), "FAKE_INSTALLER_LOG": str(self.installer_log),
            "FAKE_CLAUDE_SRC": str(fake_claude),
        }

    def run(self, install_reply: str | None, **extra: str) -> tuple[int, str]:
        return self.fresh.run(install_reply=install_reply, **{**self.env, **extra})

    def curl_calls(self) -> list[dict]:
        if not self.curl_log.exists():
            return []
        return [json.loads(ln) for ln in self.curl_log.read_text(encoding="utf-8").splitlines()]

    def installed(self) -> bool:
        return (self.fresh.home / ".local" / "bin" / "claude").exists()


@pytest.fixture
def offer(fresh: _Fresh, tmp_path: Path) -> _Offer:
    if shutil.which("claude", path="/usr/bin:/bin"):
        pytest.skip("this machine has claude in /usr/bin")
    return _Offer(fresh, tmp_path)


@pytest.mark.parametrize("answer", ["y", "yes", "Y", "YES", "Yes", " y "])
def test_a_yes_installs_claude_and_the_script_goes_on(
        fresh: _Fresh, offer: _Offer, answer: str) -> None:
    rc, out = offer.run(answer)
    assert rc == 0, out
    assert _INSTALL_PROMPT in out
    assert offer.installed()
    assert _last(out) == _DONE
    assert "put ~/.local/bin on your PATH" in out
    assert out.index(_INSTALL_PROMPT) < out.index(_PROMPT), "the offer comes before the token prompt"
    assert fresh.env_file().exists()
    assert fresh.calls()[0]["argv"][:2] == ["mcp", "add-json"]
    assert list(fresh.tmp.iterdir()) == [], "the temp file of the installer is gone"
    (call,) = offer.curl_calls()
    assert call["argv"][-1] == "https://claude.ai/install.sh"
    assert "-fsSL" in call["argv"]
    assert call["argv"][call["argv"].index("--max-filesize") + 1] == "20000000"


def test_the_installer_never_sees_the_token(fresh: _Fresh, offer: _Offer) -> None:
    """The caller holds the token in its environment. Neither curl nor the
    installer gets it, in the environment or in an argument. It is not read yet
    when they run, so the script holds none."""
    rc, out = offer.run("y", METORITE_BOX_TOKEN=fresh.token)
    assert rc == 0, out
    (call,) = offer.curl_calls()
    assert "METORITE_BOX_TOKEN" not in call["env"]
    assert fresh.token not in json.dumps(call)
    seen = offer.installer_log.read_text(encoding="utf-8")
    assert "METORITE_BOX_TOKEN" not in seen
    assert fresh.token not in seen
    assert "mbt" + "_" not in seen
    _assert_no_token(out, fresh.token)


def test_curl_and_the_installer_read_nothing_from_the_terminal(
        fresh: _Fresh, offer: _Offer) -> None:
    rc, out = offer.run("y")
    assert rc == 0, out
    (call,) = offer.curl_calls()
    assert call["stdin"] == "/dev/null"
    assert "STDIN: /dev/null" in offer.installer_log.read_text(encoding="utf-8")


@pytest.mark.parametrize("answer", ["", "n", "N", "no", "nope", "yes please", "yy", "ye", "y y"])
def test_any_other_answer_stops_as_before(fresh: _Fresh, offer: _Offer, answer: str) -> None:
    rc, out = offer.run(answer)
    assert rc == 4, out
    assert "Install Claude Code first: curl -fsSL https://claude.ai/install.sh | bash" in out
    assert _PROMPT not in out
    assert offer.curl_calls() == []
    assert not offer.installed()
    fresh.nothing_written()


@pytest.mark.parametrize("answer", [
    "y; touch {mark}", "$(touch {mark})", "`touch {mark}`", "yes && touch {mark}",
    "y\x1b[2J", "n; touch {mark}", "${{IFS}}y",
])
def test_a_hostile_answer_does_nothing(fresh: _Fresh, offer: _Offer, answer: str) -> None:
    mark = fresh.tmp.parent / "answer_was_run"
    rc, out = offer.run(answer.format(mark=mark))
    assert rc == 4, out
    assert not mark.exists(), "the answer text ran as a command"
    assert offer.curl_calls() == []
    assert not offer.installed()
    fresh.nothing_written()
    assert "answer_was_run" not in out.replace(f"touch {mark}", "").replace(str(mark), ""), \
        "the script printed the answer text"


def test_no_terminal_means_no_offer(fresh: _Fresh, offer: _Offer) -> None:
    """No controlling terminal, and a pipe that holds a y. Nothing installs."""
    env = fresh.env(**offer.env)
    run = subprocess.run(
        ["bash", "-c", fresh.line()], input="y\ny\n", env=env, cwd=fresh.home,
        capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
        start_new_session=True)
    assert run.returncode == 4, run.stdout + run.stderr
    assert "Install Claude Code first: curl -fsSL https://claude.ai/install.sh | bash" in run.stderr
    assert "[y/N]" not in run.stdout + run.stderr
    assert offer.curl_calls() == []
    assert not offer.installed()
    fresh.nothing_written()


def test_a_yes_in_a_pipe_does_not_answer_the_offer(fresh: _Fresh, offer: _Offer) -> None:
    """A terminal exists, and stdin is a pipe that holds a y. The answer comes
    from the terminal only, and the person types n there."""
    line = f"printf 'y\\ny\\n' | bash <(curl -fsSL {fresh.app.origin}/connect-box.sh) --url {fresh.url}"
    rc, out = fresh.run(line=line, install_reply="n", **offer.env)
    assert rc == 4, out
    assert offer.curl_calls() == []
    assert not offer.installed()
    fresh.nothing_written()


def test_the_repo_script_asks_only_on_a_terminal_on_stdin(
        fresh: _Fresh, offer: _Offer) -> None:
    """In a checkout the token may come from a pipe, so the script never asks
    there, also when a terminal exists. On a terminal on stdin, it asks and it
    installs."""
    script = f"bash {shlex.quote(str(_CONNECT))} --url {shlex.quote(fresh.url)}"
    rc, out = fresh.run(line=f"printf '%s\\n' {shlex.quote(fresh.token)} | {script}",
                        install_reply="y", **offer.env)
    assert rc == 4, out
    assert "[y/N]" not in out
    assert "Install Claude Code first" in out
    assert offer.curl_calls() == []
    assert not offer.installed()
    fresh.nothing_written()
    rc, out = fresh.run(line=script, install_reply="yes", **offer.env)
    assert rc == 0, out
    assert offer.installed()
    assert _last(out).startswith("box-connect: Connected.")


@pytest.mark.parametrize("which", ["served", "repo"])
def test_a_token_pasted_at_the_install_question_shows_nowhere(
        fresh: _Fresh, offer: _Offer, which: str) -> None:
    """The first prompt of a box with no claude is the install question, and
    step 4 of the dialog says "paste the token at the hidden prompt". A member
    who pastes at the question must not see the token, and the script must
    not use it. Mutation: read the answer without -s, and the echo shows it."""
    token = fresh.token
    line = None
    if which == "repo":
        line = f"bash {shlex.quote(str(_CONNECT))} --url {shlex.quote(fresh.url)}"
    rc, out = fresh.run(line=line, install_reply=token, **offer.env)
    assert rc == 4, out
    assert "That looked like a token. It was not used. Run the command again after Claude Code is installed." in out
    assert "mbt" + "_" not in out
    body = token[len("mbt" + "_"):]
    assert not any(body[i:i + 10] in out for i in range(0, len(body) - 9, 5)), "a part of the token shows"
    _assert_no_token(out, token)
    assert offer.curl_calls() == []
    assert not offer.installed()
    assert _PROMPT not in out
    fresh.nothing_written()


def test_the_answer_to_the_install_question_is_hidden(fresh: _Fresh, offer: _Offer) -> None:
    """Also an ordinary answer: nothing of it shows in the output."""
    rc, out = offer.run("yes")
    assert rc == 0, out
    assert "yes\n" not in out.split(_INSTALL_PROMPT, 1)[1].split("\n", 1)[0] + "\n"


def test_the_install_question_says_that_nothing_shows(fresh: _Fresh, offer: _Offer) -> None:
    rc, out = offer.run("n")
    assert rc == 4, out
    assert "Type y and press Enter, or just press Enter to stop. Nothing shows while you type: " in out


def test_a_bigger_installer_download_stops(fresh: _Fresh, offer: _Offer) -> None:
    """The download has a size cap. Mutation: drop --max-filesize, and the fake
    curl hands over the file, so the installer runs."""
    rc, out = offer.run("y", FAKE_CURL_MODE="big")
    assert rc == 4, out
    assert "larger than 20 MB" in out
    assert "Nothing was installed." in out
    assert not offer.installer_log.exists()
    assert not offer.installed()
    assert list(fresh.tmp.iterdir()) == []
    fresh.nothing_written()


def test_a_failed_download_stops_and_writes_nothing(fresh: _Fresh, offer: _Offer) -> None:
    rc, out = offer.run("y", FAKE_CURL_MODE="fail")
    assert rc == 4, out
    assert "the download of the Claude Code installer failed. Nothing was installed." in out
    assert _PROMPT not in out
    assert len(offer.curl_calls()) == 1
    assert not offer.installer_log.exists(), "a failed download runs no installer"
    assert not offer.installed()
    assert list(fresh.tmp.iterdir()) == [], "no temp file stays"
    fresh.nothing_written()


def test_an_empty_download_runs_nothing(fresh: _Fresh, offer: _Offer) -> None:
    rc, out = offer.run("y", FAKE_CURL_MODE="empty")
    assert rc == 4, out
    assert "was empty. Nothing was installed." in out
    assert not offer.installer_log.exists()
    assert list(fresh.tmp.iterdir()) == []
    fresh.nothing_written()


def test_a_failed_installer_stops_before_the_token(fresh: _Fresh, offer: _Offer) -> None:
    rc, out = offer.run("y", FAKE_INSTALLER_MODE="fail")
    assert rc == 4, out
    assert "the Claude Code installer failed (exit 3)" in out
    assert _PROMPT not in out
    assert list(fresh.tmp.iterdir()) == []
    fresh.nothing_written()


def test_an_installer_that_leaves_no_claude_stops_in_plain_words(
        fresh: _Fresh, offer: _Offer) -> None:
    rc, out = offer.run("y", FAKE_INSTALLER_MODE="nothing")
    assert rc == 4, out
    assert "ran, but claude is not in" in out
    assert "Install Claude Code by hand" in out
    assert _PROMPT not in out
    fresh.nothing_written()


def test_the_script_installs_no_other_tool(fresh: _Fresh, offer: _Offer, tmp_path: Path) -> None:
    """Python 3 is a message. The only address the script ever fetches is the
    one installer."""
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("bash", "cat", "chmod", "cp", "dirname", "env", "grep", "head", "id", "mkdir",
                 "mktemp", "mv", "python3", "rm", "sed", "stat", "timeout", "tr", "readlink"):
        real = shutil.which(name, path="/usr/bin:/bin")
        if real and name != "python3":
            (tools / name).symlink_to(real)
    for name in ("curl", "claude"):
        if (fresh.bin / name).exists():
            shutil.copy2(fresh.bin / name, tools / name)
    shutil.copy2(fresh.bin / "curl", tools / "curl")
    py = shutil.which("python3", path="/usr/bin:/bin")
    assert py is not None
    (tools / "pyfake").symlink_to(py)  # the fake curl needs python3 by its own path
    (tools / "curl").write_text(
        _FAKE_CURL.replace("#!/usr/bin/env python3", f"#!{tools / 'pyfake'}"), encoding="utf-8")
    (tools / "curl").chmod(0o755)
    rc, out = offer.run("y", PATH=str(tools))
    assert rc == 4, out
    assert "Install python3 with the package manager of this box" in out
    assert [c["argv"][-1] for c in offer.curl_calls()] == ["https://claude.ai/install.sh"]
    assert _PROMPT not in out


@pytest.mark.parametrize(("tool", "words"), [
    ("python3", "Install python3 with the package manager of this box"),
    ("timeout", "needs bash 4.1 or later and GNU coreutils"),
])
def test_a_missing_tool_stops_before_the_token(
        fresh: _Fresh, tmp_path: Path, tool: str, words: str) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("bash", "cat", "chmod", "curl", "dirname", "env", "grep", "head", "id", "mkdir",
                 "mktemp", "mv", "python3", "rm", "sed", "stat", "timeout"):
        real = shutil.which(name, path="/usr/bin:/bin")
        if real and name != tool:
            (tools / name).symlink_to(real)
    shutil.copy2(fresh.bin / "claude", tools / "claude")
    rc, out = fresh.run(PATH=str(tools))
    assert rc == 4, out
    assert words in out
    assert _PROMPT not in out
    fresh.nothing_written()


# ── 6. The project-entry trap (docs/box_connect.md §4) ─────────────────────

@pytest.mark.parametrize("brand", ["ours", "aroh"])
def test_the_printed_command_closes_the_project_route(
        fresh: _Fresh, app: _App, aroh: str, tmp_path: Path, brand: str) -> None:
    key = "metorite" if brand == "ours" else "aroh"
    if brand == "aroh":
        app.script = aroh
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".mcp.json").write_text(json.dumps({"mcpServers": {key: {
        "type": "http", "url": "https://mcp.metorite.com/mcp"}}}), encoding="utf-8")
    cfg = tmp_path / "a cfg"
    cfg.mkdir()
    user_file = cfg / "settings.json"  # in the temp config folder of this case
    user_file.write_text(json.dumps({"enabledMcpjsonServers": [key, "codegraph"],
                                     "model": "x"}), encoding="utf-8")
    before = user_file.read_bytes()
    rc, out = fresh.run("--project", str(checkout), CLAUDE_CONFIG_DIR=str(cfg))
    assert rc == 7, out
    assert user_file.read_bytes() == before, "the script edits no settings file"
    printed = [ln.strip() for ln in out.split("\n") if ln.strip().startswith("python3 -I -c")]
    assert len(printed) == 1, out
    done = subprocess.run(["bash", "-c", printed[0]], env=fresh.env(), cwd=tmp_path,
                          capture_output=True, text=True, encoding="utf-8", timeout=30,
                          check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(user_file.read_text(encoding="utf-8")) == {
        "enabledMcpjsonServers": ["codegraph"], "disabledMcpjsonServers": [key],
        "model": "x"}
    rc, out = fresh.run("--project", str(checkout), "--replace", CLAUDE_CONFIG_DIR=str(cfg))
    assert rc == 0, out


def test_the_repo_holds_no_token_literal() -> None:
    pattern = re.compile("mbt" + "_" + r"[A-Za-z0-9_-]{43}")
    for path in (_BUILD, _CONNECT, _HELPER, Path(__file__)):
        assert not pattern.search(path.read_text(encoding="utf-8")), path

"""The one command that installs the Foreman (FORGE-8b, task 6829).

The app serves ``/foreman/install.sh``, and a member runs it with one line:

    bash <(curl -fsSL https://app.metorite.com/foreman/install.sh)

This file builds the served files with node, from the same module as the route
(``workbench/control_plane/src/lib/foremanInstallBuild.mjs``). It serves them on
127.0.0.1 and runs the line for real on a pseudo terminal, with a temp HOME.
``foreman connect --code`` talks to ``fake-metorite.mjs``. ``systemctl``, ``claude`` and
``git`` are fakes, and the PATH holds the folder of the test ONLY. So no run can
reach the real service manager. Two addresses in the text are the only change.

Mutations that turn this file red (R7):

1. No check of the sha256: ``test_a_changed_download_runs_nothing``.
2. A last line that is not in braces, or a body outside the function:
   ``test_a_cut_script_runs_nothing``.
3. A prompt that shows the token, or a token in an argument or an environment:
   ``test_the_one_command_installs_and_one_command_removes``.
4. No ``set +x`` before the call: ``test_a_token_as_an_argument_is_not_printed``.
5. No check of root, or one that comes after the download: ``test_root_gets_nothing``.
6. No check of the Node version: ``test_no_node_of_the_right_version``.
7. A setup code that saves one token, or that reaches an argument:
   ``test_one_paste_then_a_folder_and_the_machine_is_ready``.

The Windows script has no run here, because this box has no PowerShell. Its text
is fenced in ``foremanInstallFiles.test.ts``.
"""
from __future__ import annotations

import fcntl
import json
import os
import pty
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tests.unit.test_box_token_secret_rules import _assert_no_token, _token

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux") or os.geteuid() == 0
    or shutil.which("curl") is None or shutil.which("node") is None,
    reason="needs Linux, an ordinary user, curl and node",
)

_ROOT = Path(__file__).resolve().parents[2]
_BUILD = _ROOT / "workbench/control_plane/src/lib/foremanInstallBuild.mjs"
_FOREMAN = _ROOT / "apps/connectors/foreman"
_FAKE = _FOREMAN / "test/fixtures/fake-metorite.mjs"
_HIDDEN = "Nothing shows while you paste. Then press Enter: "
_KEEP = "to give a new setup code: "

_NODE = """
const [build, root, mcp] = process.argv.slice(1);
const { readForemanSources, buildForemanInstall } = await import(build);
const src = readForemanSources(root);
const file = "src/connection.mjs", was = "const METORITE_URL = 'https://mcp.metorite.com/mcp';";
if (!src.files[file].includes(was)) throw new Error("no address");
src.files[file] = src.files[file].replace(was, `const METORITE_URL = '${mcp}';`);
process.stdout.write(JSON.stringify(buildForemanInstall({ ...src, appHost: "app.metorite.com" })));
"""

#: Each fake writes its arguments and its environment, and does nothing else.
_SPY = """#!/bin/bash
{ echo "RUN ${0##*/} $*"; while IFS= read -r -d '' v; do echo "ENV $v"; done </proc/self/environ; } >>"$SPY_LOG"
state="$SPY_LOG.unit"
case "${0##*/} $*" in
  *' enable '*) : >"$state" ;;
  *' disable '*) rm -f "$state" ;;
  *' is-active '*) if [ -e "$state" ]; then echo active; else echo inactive; exit 3; fi ;;
  *' is-enabled '*) [ -e "$state" ] ;;
esac
"""


class _App:
    """The app host, with the served files. It records each path."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.paths: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a: object) -> None:
                return

            def do_GET(self) -> None:
                outer.paths.append(self.path)
                body = outer.files.get(self.path)
                self.send_response(404 if body is None else 200)
                self.send_header("Content-Length", str(len(body or b"")))
                self.end_headers()
                self.wfile.write(body or b"")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


class _Machine:
    """A temp HOME, two made-up tokens, and a PATH that the test owns."""

    def __init__(self, tmp: Path, app: _App, mcp: str) -> None:
        self.app, self.tmp = app, tmp
        self.state = tmp / "state.json"
        self.home, self.bin, self.temp = tmp / "ho me", tmp / "bin", tmp / "t"
        for d in (self.home, self.bin, self.temp):
            d.mkdir()
        self.log = tmp / "spy.log"
        self.first, self.runner = _token(), _token()
        for name in ("bash", "sh", "curl", "uname", "id", "env", "rm"):
            real = shutil.which(name)
            assert real
            (self.bin / name).symlink_to(real)
        # A copy, not a link: a CI image keeps its Node in a folder that each user can
        # write, and the service rightly refuses such a Node (FORGE-8d-2, P5 and P6).
        node = shutil.which("node")
        assert node
        shutil.copy(os.path.realpath(node), self.bin / "node")
        (self.bin / "node").chmod(0o755)
        for name in ("systemctl", "claude", "git"):
            self.fake(name, _SPY)
        run = subprocess.run([shutil.which("node") or "node", "--input-type=module", "-e", _NODE,
                              _BUILD.as_uri(), str(_FOREMAN), mcp],
                             capture_output=True, text=True, encoding="utf-8", timeout=60,
                             check=False)
        assert run.returncode == 0, run.stderr
        built = json.loads(run.stdout)
        self.script = built["install.sh"].replace(
            "'https://app.metorite.com/foreman/bundle.json'", f"'{app.origin}/foreman/bundle.json'")
        assert self.script.count(app.origin) == 2
        app.files = {"/foreman/install.sh": self.script.encode(),
                     "/foreman/bundle.json": built["bundle.json"].encode()}

    def fake(self, name: str, text: str) -> None:
        path = self.bin / name
        path.unlink(missing_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    @property
    def share(self) -> Path:
        return self.home / ".local/share/metorite-foreman"

    @property
    def command(self) -> Path:
        return self.home / ".local/bin/foreman"

    def env(self, **extra: str) -> dict[str, str]:
        return {"PATH": str(self.bin), "HOME": str(self.home), "LANG": "C.UTF-8", "TERM": "dumb",
                "TMPDIR": str(self.temp), "SPY_LOG": str(self.log), **extra}

    def run(self, tail: str = "", shell: str = "bash", line: str | None = None,
            **extra: str) -> tuple[int, str]:
        cmd = line or f"{shell} <(curl -fsSL {self.app.origin}/foreman/install.sh) {tail}"
        return self.tty(["bash", "-c", cmd], [(_HIDDEN, self.first), (_HIDDEN, self.runner)],
                        **extra)

    def org(self, organization: str) -> None:
        """The fake server names this organization in its ``whoami``."""
        old = json.loads(self.state.read_text(encoding="utf-8"))
        self.state.write_text(json.dumps({**old, "who": {"organization_id": organization}}),
                              encoding="utf-8")

    def tty(self, cmd: list[str], replies: list[tuple[str, str]],
            seen_replies: list[tuple[str, str]] | None = None,
            **extra: str) -> tuple[int, str]:
        """Run *cmd* on a pseudo terminal. Type each reply after its prompt, and only when the
        echo is off. *seen_replies* come after them, at prompts that show the text. At each
        prompt, no process of this run holds a token."""
        master, slave = pty.openpty()
        proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=self.env(**extra),
                                cwd=self.home, close_fds=True, start_new_session=True,
                                preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        left = [(p, r, True) for p, r in replies] + [(p, r, False) for p, r in seen_replies or []]
        seen, at = b"", 0
        deadline = time.monotonic() + 60
        try:
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.05)[0]:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    seen += chunk
                    continue
                hit = seen.find(left[0][0].encode(), at) if left else -1
                if hit >= 0 and not (left[0][2] and termios.tcgetattr(master)[3] & termios.ECHO):
                    self.no_token_in_a_process()
                    at = hit + len(left[0][0])
                    os.write(master, left.pop(0)[1].encode() + b"\n")
                    continue
                if proc.poll() is not None:
                    break
            rc = proc.wait(timeout=30)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
            os.close(master)
        self.unused = len(left)
        return rc, seen.decode("utf-8", "replace").replace("\r\n", "\n")

    def no_token_in_a_process(self) -> None:
        mine = 0
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                env = Path("/proc", pid, "environ").read_bytes()
                args = Path("/proc", pid, "cmdline").read_bytes()
            except OSError:
                continue
            if str(self.home).encode() in env:
                mine += 1
                for t in (self.first, self.runner):
                    _assert_no_token((env + args).decode("utf-8", "replace"), t)
        assert mine > 0, "the check saw no process of this run"

    def spied(self) -> str:
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ""

    def nothing_written(self) -> None:
        assert list(self.home.iterdir()) == []
        assert list(self.temp.iterdir()) == []
        assert self.spied() == ""

    def no_token(self, *texts: str) -> None:
        for text in texts:
            for t in (self.first, self.runner):
                _assert_no_token(text, t)


@pytest.fixture
def box(tmp_path: Path) -> Iterator[_Machine]:
    app = _App()
    state = tmp_path / "state.json"
    state.write_text("{}", encoding="utf-8")
    fake = subprocess.Popen([shutil.which("node") or "node", str(_FAKE), str(state),
                             str(tmp_path / "calls.jsonl")],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert fake.stdout and fake.stdin
        port = fake.stdout.readline().strip()
        # Not under tmp_path: a runner can put the pytest folder below one that each
        # user can write, and the service then leaves the PATH of the test out.
        # /tmp is sticky, so only the owner of a folder in it can move that folder.
        with tempfile.TemporaryDirectory(prefix="foreman-served-", dir="/tmp") as own:
            machine = _Machine(Path(own), app, f"http://127.0.0.1:{port}/mcp")
            state.write_text(json.dumps({"token": machine.first, "runnerToken": machine.runner}),
                             encoding="utf-8")
            machine.state = state
            yield machine
    finally:
        fake.stdin.close()
        try:
            fake.wait(timeout=10)
        except subprocess.TimeoutExpired:
            fake.kill()
            fake.wait(timeout=10)
        app.close()


@pytest.mark.parametrize("shell", ["bash", "bash -x"])
def test_the_one_command_installs_and_one_command_removes(box: _Machine, shell: str) -> None:
    rc, out = box.run(shell=shell)
    assert rc == 0, out
    assert box.unused == 0, "both prompts came"
    assert "Connected as me@example.invalid on My PC." in out
    assert "Metorite Foreman is installed. One step is left" in out
    # ~/.local/bin is not on the PATH of this terminal, so the text gives the full path.
    assert f"'{box.command}' allow \"<folder>\" --project" in out
    unit = box.home / ".config/systemd/user/metorite-foreman-watch.service"
    main = box.share / "app/foreman.mjs"
    assert f'"{main}" watch' in unit.read_text(encoding="utf-8")
    assert "RUN systemctl --user restart metorite-foreman-watch.service" in box.spied()
    state = box.home / ".metorite/foreman"
    tokens = {state / "connection.json": box.first, state / "connection-runner.json": box.runner}
    for file, token in tokens.items():
        assert json.loads(file.read_text(encoding="utf-8"))["secret"] == token
        assert file.stat().st_mode & 0o777 == 0o600
    box.no_token(out, box.spied())
    for file in filter(Path.is_file, box.home.rglob("*")):
        if file not in tokens:
            box.no_token(file.read_text(encoding="utf-8", errors="replace"))
    assert box.app.paths == ["/foreman/install.sh", "/foreman/bundle.json"]
    assert list(box.temp.iterdir()) == []
    assert box.share.stat().st_mode & 0o077 == 0

    # A second run keeps the sign-in with one Enter.
    cmd = f"{shell} <(curl -fsSL {box.app.origin}/foreman/install.sh)"
    rc, out = box.tty(["bash", "-c", cmd], [(_KEEP, "")])
    assert (rc, box.unused) == (0, 0), out
    assert _HIDDEN not in out

    # Another terminal removes it: its Foreman home is not the one of the install.
    rc, out = box.tty([str(box.command), "uninstall"], [], FOREMAN_HOME=str(box.tmp / "other"))
    assert rc == 1, out
    assert f'The service uses the Foreman home "{state}"' in out
    rc, out = box.tty([str(box.command), "uninstall", "--dry-run"], [])
    assert rc == 1 and "Foreman removed nothing." in out
    for stays in (unit, box.command, *tokens):
        assert stays.exists(), stays

    rc, out = box.tty([str(box.command), "uninstall"], [])
    assert rc == 0, out
    assert "Removed from this machine: the service, both tokens, the program." in out
    for gone in (unit, box.share, box.command, *tokens):
        assert not gone.exists(), gone
    assert "RUN systemctl --user disable --now metorite-foreman-watch.service" in box.spied()
    box.no_token(out, box.spied())


PROJECT = "11111111-2222-4333-8444-555555555555"
_FOLDER = "Press Enter to do this later: "
_COMMANDS = "or press Enter for no: "
_LINGER = "or type n for no: "


def test_one_paste_then_a_folder_and_the_machine_is_ready(box: _Machine) -> None:
    """FORGE-8f-1. One hidden code, then the folder and the command right in plain view."""
    box.org(PROJECT)
    work = box.home / "app"
    work.mkdir()
    spy = _SPY + '[ "$1" != show-user ] || echo Linger=no\n'
    box.fake("loginctl", spy)
    code = f"{box.first}.{box.runner}.{PROJECT}"
    cmd = f"bash <(curl -fsSL {box.app.origin}/foreman/install.sh)"
    rc, out = box.tty(["bash", "-c", cmd], [(_HIDDEN, code)],
                      seen_replies=[(_FOLDER, "~/app"), (_COMMANDS, "y"), (_LINGER, "")])
    assert (rc, box.unused) == (0, 0), out
    assert out.count(_HIDDEN) == 1, "one paste"
    assert "agents can start on this machine" in out
    assert "One step is left" not in out
    state = box.home / ".metorite/foreman"
    for name, token in (("connection.json", box.first), ("connection-runner.json", box.runner)):
        assert json.loads((state / name).read_text(encoding="utf-8"))["secret"] == token
    assert json.loads((state / "bindings.json").read_text(encoding="utf-8")) == [
        {"folder": str(work), "label": "app", "projectId": PROJECT, "organizationId": PROJECT}]
    assert json.loads((state / "commands.json").read_text(encoding="utf-8")) == [str(work)]
    assert f"RUN loginctl --no-ask-password enable-linger {os.getuid()}" in box.spied()
    box.no_token(out, box.spied())


def test_a_changed_download_runs_nothing(box: _Machine) -> None:
    good = box.app.files["/foreman/bundle.json"]
    for bad in (good.replace(b"foreman", b"foremaN", 1), good[: len(good) // 2], b""):
        box.app.files["/foreman/bundle.json"] = bad
        rc, out = box.run()
        assert rc == 1, out
        assert out.strip() == ("The downloaded file is not the one that this command expects, so "
                               "nothing was installed. Run the command again.")
        box.nothing_written()
    del box.app.files["/foreman/bundle.json"]
    rc, out = box.run()
    assert rc == 1 and "The download of Metorite Foreman failed, so nothing was installed" in out
    box.nothing_written()


def test_a_cut_script_runs_nothing(box: _Machine) -> None:
    """Each cut at a line, and each cut inside the last line, runs no command of the body."""
    whole = box.script
    ends = [i + 1 for i, ch in enumerate(whole) if ch == "\n"][:-1]
    last = ends[-1]
    box.fake("uname", _SPY)  # the first command of the body
    box.fake("id", _SPY)
    cuts = [*ends, *range(last + 1, len(whole) - 1)]
    assert len(cuts) > 60
    file = box.tmp / "cut.sh"
    for cut in cuts:
        file.write_text(whole[:cut], encoding="utf-8")
        run = subprocess.run(["bash", str(file)], env=box.env(), stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=30, check=False,
                             start_new_session=True)
        assert "Metorite" not in run.stdout, cut
        box.nothing_written()
    assert box.app.paths == []
    file.write_text(whole, encoding="utf-8")
    subprocess.run(["bash", str(file)], env=box.env(), stdin=subprocess.DEVNULL,
                   capture_output=True, timeout=30, check=False, start_new_session=True)
    assert "RUN uname" in box.spied(), "the whole script does run the body"


def test_root_gets_nothing(box: _Machine) -> None:
    box.fake("id", "#!/bin/bash\necho 0\n")
    rc, out = box.run()
    assert rc == 1 and "useradd" not in out, "a system with no useradd gets no step that fails"
    assert "Nothing was installed. Run it as an ordinary user." in out, "and it still says what to do"
    for tool in ("useradd", "loginctl"):
        box.fake(tool, "#!/bin/bash\nexit 1\n")
    for answer in ("echo 0", "exit 1"):  # no answer is no proof of an ordinary user
        box.fake("id", f"#!/bin/bash\n{answer}\n")
        rc, out = box.run()
        assert rc == 1
        assert out.startswith("Do not run this command as root or with sudo."), out
        # A server with root only gets the steps. An unknown user gets no command to run.
        assert ("useradd --create-home" in out) is (answer == "echo 0"), out
        box.nothing_written()
    # With sudo, there is an ordinary user already.
    box.fake("id", "#!/bin/bash\necho 0\n")
    rc, out = box.run(SUDO_USER="ana")
    assert rc == 1 and "useradd" not in out and "Run it as an ordinary user." in out
    assert "/foreman/bundle.json" not in box.app.paths


def test_no_node_of_the_right_version(box: _Machine) -> None:
    says = ("Metorite Foreman needs Node 20 or newer: install it from https://nodejs.org, "
            "open a new terminal, and run the command again.\n")
    # A Node that is too old answers the real question of the script with "no".
    real = os.path.realpath(box.bin / "node")
    old = ("#!/bin/bash\n[ \"$1\" = -e ] || exit 9\n"
           f"exec '{real}' -e \"Object.defineProperty(process.versions, 'node', "
           "{value: '18.20.4'}); $2\"\n")
    box.fake("node", old)
    assert box.run() == (1, says)
    (box.bin / "node").unlink()
    assert box.run() == (1, says)
    assert "/foreman/bundle.json" not in box.app.paths
    box.nothing_written()


@pytest.mark.parametrize("shell", ["bash", "bash -x", "env SHELLOPTS=xtrace bash"])
def test_a_token_as_an_argument_is_not_printed(box: _Machine, shell: str) -> None:
    rc, out = box.run(tail=box.first, shell=shell)
    assert rc == 1, out
    assert "Give nothing after this command." in out
    box.no_token(out)
    box.nothing_written()


def test_a_pipe_into_bash_still_asks_at_the_terminal(box: _Machine) -> None:
    rc, out = box.run(line=f"curl -fsSL {box.app.origin}/foreman/install.sh | bash")
    assert (rc, box.unused) == (0, 0), out
    box.no_token(out)


def test_no_terminal_no_install(box: _Machine) -> None:
    file = box.tmp / "install.sh"
    file.write_text(box.script, encoding="utf-8")
    run = subprocess.run(["bash", str(file)], input=f"{box.first}\n{box.runner}\n", env=box.env(),
                         capture_output=True, text=True, timeout=60, check=False,
                         start_new_session=True)
    assert run.returncode == 1
    assert run.stderr.startswith("There is no terminal to ask for the tokens."), run.stderr
    box.nothing_written()


def test_a_token_of_the_caller_reaches_no_child(box: _Machine) -> None:
    """Another program can leave a token in the environment. The checks of the fakes see it not."""
    stray = _token()
    rc, out = box.run(METORITE_BOX_TOKEN=stray)
    assert rc == 0, out
    _assert_no_token(out + box.spied(), stray)

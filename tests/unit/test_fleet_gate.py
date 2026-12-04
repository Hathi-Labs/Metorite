"""FLEET-2 (task 5081): scripts/home_server/fleet_gate.sh, the forced command of the fleet key.

Each case runs the script with a temporary HOME. A fake hub and a fake
wake_box.sh write their argv to a file, so a case can show which fake ran.
A refused case exits non-zero, adds exactly one log line, and runs no fake.
"""

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "home_server" / "fleet_gate.sh"
BASH = shutil.which("bash")

FAKE_HUB = """#!/bin/bash
printf '%s\\n' "$@" > "$HOME/hub.argv"
exit "${FAKE_RC:-0}"
"""

FAKE_WAKE = """#!/bin/bash
printf '%s\\n' "$@" > "$HOME/wake.argv"
stat -c %a "$2" > "$HOME/wake.mode"
cat "$2" > "$HOME/wake.msg"
exit 5
"""


@pytest.fixture
def home(tmp_path):
    (tmp_path / "lanes").mkdir()
    (tmp_path / ".local" / "bin").mkdir(parents=True)
    hub = tmp_path / ".local" / "bin" / "hub"
    hub.write_text(FAKE_HUB, encoding="utf-8")
    hub.chmod(0o755)
    (tmp_path / "lanes" / "wake_box.sh").write_text(FAKE_WAKE, encoding="utf-8")
    return tmp_path


def _log(home):
    p = home / "lanes" / "fleet-gate.log"
    return p.read_bytes().split(b"\n")[:-1] if p.exists() else []


def run(home, cmd, stdin=b"", extra=None):
    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "SSH_CONNECTION": "100.64.0.7 5000 100.64.0.8 22",
    }
    if cmd is not None:
        env["SSH_ORIGINAL_COMMAND"] = cmd
    env.update(extra or {})
    before = len(_log(home))
    p = subprocess.run([BASH, str(SCRIPT)], env=env, input=stdin, capture_output=True, timeout=60)
    after = _log(home)
    assert len(after) == before + 1, after
    return p, after[-1]


def _no_fake_ran(home):
    return not (home / "hub.argv").exists() and not (home / "wake.argv").exists()


REFUSED = [
    None,
    "",
    "bash",
    "sh -i",
    "cat ~/.claude/.credentials.json",
    "hub status --json; id",
    "hub status --json && id",
    "hub status --json | sh",
    "hub verify || bash",
    "$(id)",
    "`id`",
    "hub switch `id`",
    "${HOME}",
    "hub switch *",
    "hub status --json\nid",
    "hub status\t--json",
    "hub status --json\r",
    "hub verify\n",
    "hub status",
    "hub status --json --x",
    "hub status --yaml",
    "hub switch",
    "hub switch abcdef12 abcdef12",
    "hub switch --help",
    "hub switch -x",
    "hub switch ../x",
    "hub switch vj@x.io",
    "hub switch ABCDEF12",
    "hub switch abcdef1",
    "hub switch " + "a" * 65,
    "hub verify now",
    "hub frob",
    "hub",
    "wake_box.sh abcdef1",
    "wake_box.sh abcdef123",
    "wake_box.sh abcdefgh",
    "wake_box.sh abcdef12 /tmp/msg",
    "wake_box.sh abcdef12 msg.txt",
    "wake_box.sh",
    "internal-sftp",
    "/usr/lib/openssh/sftp-server",
    "scp -t .",
    "rsync --server -e.LsfxC . .",
    "git-upload-pack 'repo'",
    "git-upload-pack repo",
    "lanes state extra",
    "lanes",
    "lanes keeper",
    # The one rule for spaces: one space between tokens, none at either end.
    " hub verify",
    "hub verify ",
    "hub  verify",
    "lanes  state",
]


@pytest.mark.parametrize("cmd", REFUSED)
def test_a_refused_command_exits_2_logs_one_line_and_runs_nothing(home, cmd):
    p, line = run(home, cmd)
    assert p.returncode == 2
    assert b" refuse " in line
    assert _no_fake_ran(home)


WAKE_REFUSED = [
    b"!rm -rf ~",
    b"   !id",
    b"/clear",
    b"-t other pane",
    b"  --help",
    b" /model opus",
    b"# remember this",
    b"read @/home/vj/.ssh/id_ed25519 now",
    b"@notes.md",
    b"mail vj@x.io",
    b"hi \x1b[2J there",
    b"hi\x00there",
    b"tab\there",
    b"cr\rhere",
    b"del\x7fhere",
    b"c1 \xc2\x85 here",
    b"bidi \xe2\x80\xae here",
    "café".encode(),
    b"x" * 4001,
    b"",
    b"\n\n  \n",
]


@pytest.mark.parametrize("msg", WAKE_REFUSED)
def test_a_refused_wake_message_exits_2_and_runs_nothing(home, msg):
    p, line = run(home, "wake_box.sh abcdef12", stdin=msg)
    assert p.returncode == 2
    assert b" refuse " in line
    assert _no_fake_ran(home)
    assert not list((home / "lanes").glob(".fleet-wake*"))


def test_hub_status_runs_the_exact_argv_and_passes_the_exit_code(home):
    p, line = run(home, "hub status --json", extra={"FAKE_RC": "7"})
    assert p.returncode == 7
    assert (home / "hub.argv").read_text(encoding="utf-8") == "status\n--json\n"
    assert b" allow " in line


@pytest.mark.parametrize("h", ["abcdef12", "0123456789abcdef" * 4])
def test_hub_switch_takes_a_hash_of_8_to_64_hex(home, h):
    p, _ = run(home, f"hub switch {h}")
    assert p.returncode == 0
    assert (home / "hub.argv").read_text(encoding="utf-8") == f"switch\n{h}\n"


def test_hub_verify_runs_the_exact_argv(home):
    p, _ = run(home, "hub verify")
    assert p.returncode == 0
    assert (home / "hub.argv").read_text(encoding="utf-8") == "verify\n"


def test_an_absent_hub_fails_cleanly(home):
    (home / ".local" / "bin" / "hub").unlink()
    p, line = run(home, "hub verify")
    assert p.returncode == 127
    assert b" missing " in line
    assert b"not installed" in p.stderr


def test_wake_writes_a_0600_file_with_spaces_for_newlines_and_removes_it(home):
    p, line = run(home, "wake_box.sh abcdef12", stdin=b"look at PR 12\nthen merge it\n")
    assert p.returncode == 5
    argv = (home / "wake.argv").read_text(encoding="utf-8").splitlines()
    assert argv[0] == "abcdef12" and len(argv) == 2
    assert (home / "wake.mode").read_text(encoding="utf-8").strip() == "600"
    assert (home / "wake.msg").read_bytes() == b"look at PR 12 then merge it "
    assert not Path(argv[1]).exists()
    assert not list((home / "lanes").glob(".fleet-wake*"))
    assert b" allow " in line and b"bytes=28 " in line
    assert b"look at" not in b"\n".join(_log(home))


def test_wake_takes_exactly_4000_bytes_and_a_lone_at(home):
    p, _ = run(home, "wake_box.sh abcdef12", stdin=b"a @ b " + b"x" * 3994)
    assert p.returncode == 5
    assert len((home / "wake.msg").read_bytes()) == 4000


def test_lanes_state_prints_a_valid_file_unchanged(home):
    body = b'{"version": 1, "limits": {"a": 2}}\n'
    (home / "lanes" / "limit-state.json").write_bytes(body)
    p, _ = run(home, "lanes state")
    assert p.returncode == 0
    assert p.stdout == body


UNREADABLE = {"version": 1, "limits": None, "error": "unreadable"}


@pytest.mark.parametrize(
    "body",
    [
        None,
        b"{not json",
        b'{"version": 1}',
        b"[1, 2]",
        b'{"version":1,"limits":"' + b"x" * 70000 + b'"}',
    ],
)
def test_lanes_state_prints_unreadable_for_a_missing_damaged_or_large_file(home, body):
    if body is not None:
        (home / "lanes" / "limit-state.json").write_bytes(body)
    p, _ = run(home, "lanes state")
    assert p.returncode == 0
    assert json.loads(p.stdout) == UNREADABLE


def test_lanes_state_does_not_follow_a_symlink_and_never_reads_keeper_state(home):
    (home / "lanes" / "keeper-state.json").write_text('{"version":1,"limits":{}}', encoding="utf-8")
    (home / "lanes" / "limit-state.json").symlink_to(home / "lanes" / "keeper-state.json")
    p, _ = run(home, "lanes state")
    assert json.loads(p.stdout) == UNREADABLE
    assert "keeper-state" not in SCRIPT.read_text(encoding="utf-8").split("Fence:")[1]


def test_a_log_line_escapes_control_bytes_and_names_the_ip(home):
    p, line = run(home, "hub verify\nFAKE allow line " + "y" * 300)
    assert p.returncode == 2
    assert b"\\x0A" in line and b"ip=100.64.0.7 " in line
    assert line.split(b" cmd=")[1].count(b"y") <= 200


def test_an_unwritable_log_refuses_an_allowed_verb(home):
    (home / "lanes").chmod(0o500)
    try:
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "SSH_ORIGINAL_COMMAND": "hub verify"}
        p = subprocess.run([BASH, str(SCRIPT)], env=env, capture_output=True, timeout=60)
    finally:
        (home / "lanes").chmod(0o700)
    if os.geteuid() == 0:
        pytest.skip("root writes through the mode")
    assert p.returncode == 2
    assert not (home / "hub.argv").exists()


def test_the_script_is_executable_and_has_no_eval_or_bash_c():
    assert SCRIPT.stat().st_mode & stat.S_IXUSR
    code = "\n".join(
        ln
        for ln in SCRIPT.read_text(encoding="utf-8").splitlines()
        if not ln.lstrip().startswith("#")
    )
    assert "eval" not in code
    assert "bash -c" not in code
    assert "export LC_ALL=C" in code
    assert 'export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"' in code
    assert "LC_" not in code.replace("LC_ALL=C", "")
    assert "scripts/home_server/fleet_gate.sh" in Path(__file__).read_text(encoding="utf-8")


def test_wake_can_find_a_binary_in_home_local_bin(home):
    probe = home / ".local" / "bin" / "fleet-probe"
    probe.write_text('#!/bin/bash\necho found > "$HOME/probe.out"\n', encoding="utf-8")
    probe.chmod(0o755)
    (home / "lanes" / "wake_box.sh").write_text(
        FAKE_WAKE.replace("exit 5", "fleet-probe\nexit 5"), encoding="utf-8"
    )
    p, _ = run(home, "wake_box.sh abcdef12", stdin=b"go on")
    assert p.returncode == 5
    assert (home / "probe.out").read_text(encoding="utf-8") == "found\n"


def test_a_log_line_without_ssh_connection_says_ip_dash(home):
    p, line = run(home, "hub verify", extra={"SSH_CONNECTION": ""})
    assert p.returncode == 0
    assert b" ip=- " in line
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "SSH_ORIGINAL_COMMAND": "hub verify"}
    subprocess.run([BASH, str(SCRIPT)], env=env, capture_output=True, timeout=60)
    assert b" ip=- " in _log(home)[-1]

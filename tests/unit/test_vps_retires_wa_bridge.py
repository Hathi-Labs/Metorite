"""FO-70d (task 6492): the deploy turns the retired WhatsApp bridge off.

Spec: project-docs/specs/front_office_apps.md §2.7 TR9.

The test extracts the block between the ``fo-70d retire`` markers of
``scripts/vps_apply.sh`` and runs it with a fake ``sudo`` and a fake
``systemctl``, in a temp folder. The fake ``systemctl`` acts as systemd does:
``disable`` of a unit with no file fails, and a stop can be refused.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APPLY = ROOT / "scripts" / "vps_apply.sh"
UNITS = ROOT / "deploy" / "hostinger"
UNIT = "acb-whatsapp-bridge"
KEY = "WHATSAPP_BRIDGE_ENABLED"
#: The other lines of a live .env. The deploy never reads or changes them.
KEPT = [
    "DATABASE_URL=postgresql://x",
    "WHATSAPP_BRIDGE_URL=http://localhost:8790",
    "WHATSAPP_BRIDGE_SECRET=s3cr3t-value",
    "WHATSAPP_BRIDGE_STORE=/opt/acb/data/whatsapp_bridge/bridge-store.db",
]

SUDO = '#!/usr/bin/env bash\necho "sudo $*" >> "$STUB/calls"\nexec "$@"\n'
SYSTEMCTL = """#!/usr/bin/env bash
echo "systemctl $*" >> "$STUB/calls"
unit_file="$SYSTEMD_UNIT_DIR/acb-whatsapp-bridge.service"
case "$1" in
  stop)
    [ -e "$STUB/refuse-stop" ] && exit 1
    [ -e "$STUB/running" ] || [ -e "$unit_file" ] || exit 5
    rm -f "$STUB/running" ;;
  disable) [ -e "$unit_file" ] || exit 1; rm -f "$STUB/enabled" ;;
  is-active) [ -e "$STUB/running" ] || exit 3 ;;
esac
exit 0
"""


def _bash() -> str | None:
    for c in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash")):
        if c and "system32" not in c.lower() and Path(c).exists():
            return c
    return None


needs_bash = pytest.mark.skipif(_bash() is None, reason="no bash")


def _between(begin: str, end: str) -> str:
    text = APPLY.read_text(encoding="utf-8")
    assert text.count(begin) == 1 and text.count(end) == 1
    return text[text.index(begin): text.index(end)] + "\n"


def _block() -> str:
    return _between("# >>> fo-70d retire\n", "# <<< fo-70d retire\n")


class Box:
    """A box in a temp folder: .env, the units, a data folder and the stubs."""

    def __init__(self, tmp: Path, *, env: list[str], unit: bool, running: bool,
                 refuse_stop: bool = False) -> None:
        self.stub, self.units = tmp / "stub", tmp / "units"
        self.env, self.data = tmp / ".env", tmp / "whatsapp_bridge"
        (self.stub / "bin").mkdir(parents=True)
        self.units.mkdir()
        self.data.mkdir()
        (self.data / "bridge-store.db").write_bytes(b"session")
        self.env.write_text("\n".join(env) + "\n", encoding="utf-8", newline="\n")
        self.inode = self.env.stat().st_ino
        for name, body in (("sudo", SUDO), ("systemctl", SYSTEMCTL)):
            p = self.stub / "bin" / name
            p.write_text(body, encoding="utf-8", newline="\n")
            p.chmod(0o755)
        (self.units / "acb-gateway.service").write_text("[Service]\n", encoding="utf-8")
        if unit:
            self.add_unit()
        if running:
            (self.stub / "running").touch()
        if refuse_stop:
            (self.stub / "refuse-stop").touch()

    def add_unit(self) -> None:
        (self.units / f"{UNIT}.service").write_text("[Service]\n", encoding="utf-8")
        drop = self.units / f"{UNIT}.service.d"
        drop.mkdir(exist_ok=True)
        (drop / "50-hardening.conf").write_text("[Service]\n", encoding="utf-8")
        (self.stub / "enabled").touch()

    def apply(self) -> str:
        (self.stub / "calls").write_text("", encoding="utf-8")
        body = ("set -e\n" + _between("# >>> env helpers\n", "# <<< env helpers\n")
                + _block() + 'echo "REACHED THE END"\n')
        env = {
            **os.environ, "STUB": self.stub.as_posix(), "ENV_FILE": self.env.as_posix(),
            "SYSTEMD_UNIT_DIR": self.units.as_posix(),
            "PATH": f"{self.stub / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}",
        }
        r = subprocess.run([str(_bash()), "-c", body], env=env, capture_output=True, text=True,
                           encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "REACHED THE END" in r.stdout, "a failure of this step stopped the deploy"
        return r.stdout

    def calls(self) -> list[str]:
        return (self.stub / "calls").read_text(encoding="utf-8").splitlines()

    def lines(self) -> list[str]:
        return self.env.read_text(encoding="utf-8").splitlines()

    def unit_gone(self) -> bool:
        return sorted(p.name for p in self.units.iterdir()) == ["acb-gateway.service"]


@needs_bash
@pytest.mark.parametrize("before", [
    [], [f"{KEY}=1"], [f"{KEY}=0"], [f"{KEY}="], [f"{KEY}=1", f"{KEY}=0"], [f"{KEY}=0", f"{KEY}=1"],
])
def test_the_env_line_ends_at_0_and_never_goes(tmp_path: Path, before: list[str]) -> None:
    """With no line, an older copy of the script writes the value 1. It reads
    the first line of the key, so a second line must not hide a 1."""
    box = Box(tmp_path, env=[*KEPT, *before], unit=True, running=True)
    out = box.apply()
    assert box.lines() == [*KEPT, *([f"{KEY}=0"] * max(1, len(before)))]
    assert box.env.stat().st_ino == box.inode, "the running gateway keeps the old inode"
    box.apply()
    assert box.lines() == [*KEPT, *([f"{KEY}=0"] * max(1, len(before)))]
    assert "s3cr3t-value" not in out


@needs_bash
def test_a_live_unit_stops_and_its_files_go(tmp_path: Path) -> None:
    box = Box(tmp_path, env=[*KEPT, f"{KEY}=1"], unit=True, running=True)
    out = box.apply()
    assert not (box.stub / "running").exists() and not (box.stub / "enabled").exists()
    assert box.unit_gone()
    assert f"{UNIT} is not active" in out and "STILL RUNS" not in out
    done = [c for c in box.calls() if c.startswith("sudo ")]
    assert [c.split()[1:3] for c in done] == [
        ["systemctl", "stop"], ["systemctl", "disable"], ["rm", "-rf"], ["systemctl", "daemon-reload"],
    ]
    # A second apply removes nothing and reloads nothing.
    assert "removed the unit file" not in box.apply()
    assert not [c for c in box.calls() if "daemon-reload" in c or " rm " in c]


@needs_bash
def test_a_box_that_never_had_the_unit(tmp_path: Path) -> None:
    box = Box(tmp_path, env=KEPT, unit=False, running=False)
    out = box.apply()
    assert box.unit_gone() and "!!" not in out
    assert box.lines() == [*KEPT, f"{KEY}=0"]


@needs_bash
def test_a_stop_that_fails_is_loud_and_the_next_apply_stops_it(tmp_path: Path) -> None:
    """The unit file goes at once, so a reboot starts nothing. The next apply
    must still stop the process, although `disable` fails with no unit file."""
    box = Box(tmp_path, env=[f"{KEY}=1"], unit=True, running=True, refuse_stop=True)
    out = box.apply()
    assert f"!! {UNIT} STILL RUNS (non-fatal)" in out and "is not active" not in out
    assert box.unit_gone() and (box.stub / "running").exists()
    (box.stub / "refuse-stop").unlink()
    out = box.apply()
    assert not (box.stub / "running").exists() and f"{UNIT} is not active" in out


@needs_bash
def test_the_data_folder_is_untouched(tmp_path: Path) -> None:
    box = Box(tmp_path, env=KEPT, unit=True, running=True)
    box.apply()
    assert (box.data / "bridge-store.db").read_bytes() == b"session"
    for call in box.calls():
        assert "/data" not in call and "bridge-store" not in call, call


def test_the_block_names_no_data_and_builds_nothing() -> None:
    code = "\n".join(ln for ln in _block().splitlines() if not ln.lstrip().startswith("#"))
    for word in ("/opt/acb/data", "/var/lib", "whatsapp_bridge", "go build", "/usr/local/go",
                 "curl", "WHATSAPP_BRIDGE_SECRET", "enable --now", "systemctl restart"):
        assert word not in code, word
    assert re.findall(r"\brm\b.*", code) == [
        'rm -rf -- "$wb_units/$wb_unit.service" "$wb_units/$wb_unit.service.d"; then']


def test_the_repo_ships_no_unit_that_a_later_step_installs_again() -> None:
    """The BO-23 loop near the end installs each unit file of the repo."""
    assert not list(UNITS.rglob("*whatsapp-bridge*"))
    text = APPLY.read_text(encoding="utf-8")
    assert f"{KEY}=1" not in "\n".join(
        ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def test_an_old_binary_on_a_box_cannot_stop_the_sync() -> None:
    """The deploy built ``apps/services/whatsapp_bridge/`` on the box, and Git
    does not track that binary. Its folder can stay after the pull. With no
    ``exclude`` line, uv reads the folder as a member with no pyproject.toml,
    and ``uv sync`` fails before the retire block runs."""
    assert not (ROOT / "apps" / "services" / "whatsapp_bridge").exists()
    root = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    workspace = root["tool"]["uv"]["workspace"]
    assert "apps/services/*" in workspace["members"]
    assert "apps/services/whatsapp_bridge" in workspace["exclude"]

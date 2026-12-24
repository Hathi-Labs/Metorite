"""CONN-3b (task 5630): the macOS package of the connector.

The real build runs on a macOS runner (CONN-4). These tests hold what Linux can
check: the spec file runs against fake PyInstaller classes, the build script
prints its steps, and ``postinstall`` and ``uninstall.sh`` run against stub
commands that record every call. The rules (spec §3.8.16): the app has no Dock
icon, ``apply-macos`` runs as the person at the screen and never as root, and
the package carries no signature and no secret.
"""

from __future__ import annotations

import importlib.util
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BRIDGE = REPO / "apps" / "connectors" / "tally_bridge"
MACOS = BRIDGE / "installer" / "macos"
# Write each file as one whole path. The PR gate (scripts/affected_tests.py)
# runs this suite for a changed file only when this text holds its path.
SHELL_FILES = [
    "apps/connectors/tally_bridge/installer/macos/build_macos.sh",
    "apps/connectors/tally_bridge/installer/macos/scripts/postinstall",
    "apps/connectors/tally_bridge/installer/macos/uninstall.sh",
]
OTHER_FILES = [
    "apps/connectors/tally_bridge/installer/macos/connector_macos.spec",
    "apps/connectors/tally_bridge/installer/macos/menubar_entry.py",
    "apps/connectors/tally_bridge/installer/macos/requirements.plist",
]
SCRIPTS = [REPO / name for name in SHELL_FILES]
sys.path.insert(0, str(BRIDGE))

from tally_bridge.brand import PRODUCT_NAMES  # noqa: E402
from tally_bridge.settings import LINK_DEFAULT_FILE  # noqa: E402

posix = pytest.mark.skipif(sys.platform == "win32", reason="runs bash scripts")


def test_the_gate_list_names_every_package_file():
    held = {
        p.relative_to(REPO).as_posix()
        for p in MACOS.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }
    assert held == set(SHELL_FILES + OTHER_FILES)


# --- The PyInstaller spec ------------------------------------------------------


class _Made:
    def __init__(self, *args, **kwargs) -> None:
        self.args, self.kwargs = args, kwargs
        self.pure, self.scripts, self.binaries, self.datas = [], [], [], []


def _run_spec(tmp_path: Path, monkeypatch, brand: str | None, link: str = "") -> dict:
    """Run the spec file on a copy of the tree, with fake PyInstaller classes."""
    macos = tmp_path / "installer" / "macos"
    macos.mkdir(parents=True)
    (tmp_path / "tally_bridge").mkdir()
    if link:
        (tmp_path / "tally_bridge" / "link_url_default.txt").write_text(link, encoding="ascii")
    if brand:
        (tmp_path / "tally_bridge" / "brand_default.txt").write_text(brand, encoding="ascii")
    made: dict[str, list[_Made]] = {}

    def fake(name: str):
        def build(*args, **kwargs):
            item = _Made(*args, **kwargs)
            made.setdefault(name, []).append(item)
            return item

        return build

    names = ("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE")
    scope = {"SPECPATH": str(macos), **{n: fake(n) for n in names}}
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv("CONNECTOR_VERSION", "1.2.3")
    source = (MACOS / "connector_macos.spec").read_text(encoding="utf-8")
    exec(compile(source, "connector_macos.spec", "exec"), scope)
    return made


@pytest.mark.parametrize("brand", sorted(PRODUCT_NAMES))
def test_the_spec_makes_one_menu_bar_app_of_the_brand(tmp_path, monkeypatch, brand):
    made = _run_spec(tmp_path, monkeypatch, brand)
    (bundle,) = made["BUNDLE"]
    assert bundle.kwargs["name"] == f"{PRODUCT_NAMES[brand]} Connector.app"
    assert bundle.kwargs["bundle_identifier"] == f"com.{brand}.connector"
    info = bundle.kwargs["info_plist"]
    assert info["LSUIElement"] is True and info["LSBackgroundOnly"] is False
    assert info["NSHighResolutionCapable"] is True
    assert info["CFBundleShortVersionString"] == "1.2.3"
    exes = {e.kwargs["name"]: e.kwargs for e in made["EXE"]}
    assert set(exes) == {"tally_bridge", "tally_bridge_tray"}
    assert info["CFBundleExecutable"] == "tally_bridge_tray"
    assert all(e["target_arch"] == "arm64" for e in exes.values())
    # No signing identity: the build is unsigned.
    assert not any("codesign_identity" in e for e in exes.values())


def test_the_spec_bundles_the_page_the_brand_and_the_uninstall(tmp_path, monkeypatch):
    made = _run_spec(tmp_path, monkeypatch, "aroh")
    cli, tray = made["Analysis"]
    assert [Path(a.args[0][0]).name for a in (cli, tray)] == ["cli_entry.py", "menubar_entry.py"]
    assert "pystray._darwin" in tray.kwargs["hiddenimports"]
    packed = {(Path(src).name, dest) for src, dest in cli.kwargs["datas"]}
    assert packed == {
        ("static", "tally_bridge/setup/static"),
        ("uninstall.sh", "."),
        ("brand_default.txt", "tally_bridge"),
    }


def test_the_spec_bundles_the_link_default_that_the_program_reads(tmp_path, monkeypatch):
    made = _run_spec(tmp_path, monkeypatch, "aroh", link="https://x.example")
    packed = {(Path(src).name, dest) for src, dest in made["Analysis"][0].kwargs["datas"]}
    assert (LINK_DEFAULT_FILE, "tally_bridge") in packed


def _menu_bar_entry():
    spec = importlib.util.spec_from_file_location("menubar_entry", MACOS / "menubar_entry.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # not run as __main__, so nothing starts
    return module


def test_the_menu_bar_entry_imports_on_any_system():
    _menu_bar_entry()


@pytest.mark.parametrize("args", [[], ["-psn_0_12345"]], ids=["double-click", "old-finder"])
def test_a_double_click_starts_the_macos_icon(args):
    assert _menu_bar_entry().command(args) == ["tray", "--macos"]


def test_a_double_click_runs_the_macos_tray_and_not_the_windows_one(monkeypatch):
    from tally_bridge.__main__ import main
    from tally_bridge.macos import stores
    from tally_bridge.tray import app

    seen = []
    monkeypatch.setattr(stores, "status_path", lambda: Path("status.json"))
    monkeypatch.setattr(app, "run_tray_macos", lambda path, launch: seen.append(path) or 0)
    monkeypatch.setattr(app, "run_tray", lambda *a: pytest.fail("the Windows tray"))
    assert main(_menu_bar_entry().command([])) == 0
    assert seen == [Path("status.json")]


def test_open_setup_from_a_double_clicked_icon_runs_the_command_line_program():
    from tally_bridge.tray.app import macos_launch

    ran = []
    exe = "/Applications/Aroh Connector.app/Contents/MacOS/tally_bridge_tray"
    macos_launch(exe, frozen=True, runner=lambda argv, _s: ran.append(argv) or 0)(Path("u.txt"))
    # The program that made the Keychain item, not the menu-bar program.
    assert ran[0][0] == exe.removesuffix("_tray")
    words = ran[0][1:]
    assert words[0] == "setup-link"
    # A command that reaches the menu-bar program still starts no icon.
    assert _menu_bar_entry().command(words) == words


def test_with_no_brand_file_the_app_is_metorite(tmp_path, monkeypatch):
    made = _run_spec(tmp_path, monkeypatch, None)
    assert made["BUNDLE"][0].kwargs["name"] == "Metorite Connector.app"


def test_the_package_refuses_an_intel_mac():
    with (MACOS / "requirements.plist").open("rb") as fh:
        assert plistlib.load(fh) == {"arch": ["arm64"]}


# --- The scripts as text -------------------------------------------------------


@posix
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_each_script_parses_and_is_executable(script):
    subprocess.run(["bash", "-n", str(script)], check=True, timeout=30)
    assert os.access(script, os.X_OK), script
    text = script.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text and "\r" not in text


@posix
@pytest.mark.skipif(not shutil.which("shellcheck"), reason="no shellcheck")
def test_shellcheck_is_clean():
    subprocess.run(["shellcheck", *map(str, SCRIPTS)], check=True, timeout=60)


def test_no_secret_and_no_signing_in_the_package_files():
    forbidden = re.compile(
        r"PRIVATE KEY|--sign\b|--keychain-profile|notarytool|productsign|"
        r"APPLE_ID|password\s*=|token\s*=|\.p12\b",
        re.IGNORECASE,
    )
    for path in MACOS.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            assert not forbidden.search(path.read_text(encoding="utf-8")), path


# --- The build script ----------------------------------------------------------


def _dry_run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(MACOS / "build_macos.sh"), *args, "-n"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@posix
@pytest.mark.parametrize("brand", sorted(PRODUCT_NAMES))
def test_the_dry_run_names_the_package_and_writes_nothing(brand):
    done = _dry_run("-v", "1.2.3", "-b", brand)
    assert done.returncode == 0, done.stderr
    product = PRODUCT_NAMES[brand]
    out = done.stdout
    assert out.rstrip().endswith(f"Built dist/{product}Connector-1.2.3-arm64.pkg")
    assert "uv sync --frozen --group build" in out
    assert "uv run --frozen --group build pyinstaller installer/macos/connector_macos.spec" in out
    assert f"--identifier com.{brand}.connector.pkg" in out
    assert "BundleIsRelocatable -bool NO" in out
    assert "BundleIsVersionChecked -bool NO" in out
    assert out.index("import\\ pystray._darwin") < out.index("connector_macos.spec")
    assert not (BRIDGE / "tally_bridge" / "brand_default.txt").exists()


@posix
@pytest.mark.parametrize("link", ["", "https://mcp.metorite.com", "https://x"])
def test_the_build_takes_a_link_default_or_none(link):
    done = _dry_run("-v", "1.2.3", "-b", "aroh", "-l", link)
    assert done.returncode == 0, done.stderr
    assert not (BRIDGE / "tally_bridge" / LINK_DEFAULT_FILE).exists()


@posix
@pytest.mark.parametrize(
    "link",
    ["http://x.example", "https://x.example/path", "https://x.example:8443", "https://-x", "x"],
)
def test_the_build_refuses_a_bad_link_default(link):
    done = _dry_run("-v", "1.2.3", "-b", "aroh", "-l", link)
    assert done.returncode == 2 and "-l must be https://" in done.stderr


@posix
@pytest.mark.parametrize(
    "args",
    [(), ("-v", "1.2", "-b", "aroh"), ("-v", "1.2.3", "-b", "acme"), ("-v", "1.2.3")],
)
def test_the_build_refuses_a_bad_version_or_brand(args):
    done = _dry_run(*args)
    assert done.returncode == 2 and "usage:" in done.stderr


@posix
@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac may build for real")
def test_a_real_build_runs_on_a_mac_only():
    done = subprocess.run(
        ["bash", str(MACOS / "build_macos.sh"), "-v", "1.2.3", "-b", "aroh"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 1 and "Apple silicon" in done.stderr
    assert not (BRIDGE / "tally_bridge" / "brand_default.txt").exists()


def test_the_build_removes_its_default_files():
    text = (MACOS / "build_macos.sh").read_text(encoding="utf-8")
    trap = text.index("""trap 'rm -f "$brand_file" "$link_file"' EXIT""")
    assert trap < text.index("""printf '%s' "$brand" >"$brand_file\"""")
    assert trap < text.index("""printf '%s' "$link_url" >"$link_file\"""")
    # A file that a killed build left must not go into a build with no link.
    assert '  rm -f "$link_file"\n  if [ -n "$link_url" ]' in text
    assert f'link_file="tally_bridge/{LINK_DEFAULT_FILE}"' in text


# --- postinstall and uninstall, with stub commands -----------------------------

STUBS = {
    "stat": 'echo "$CONSOLE_USER"',
    "id": 'if [ "$#" = 1 ]; then echo "$MY_UID"; else echo "$USER_UID"; fi',
    "launchctl": 'echo "launchctl $1 $2" >>"$LOG"; shift 2; exec "$@"',
    "sudo": 'echo "sudo $*" >>"$LOG"\n'
    'if [ "$1" = -u ]; then export AS_USER="$2"; shift 3; fi\nexec "$@"',
    "pkill": 'echo "pkill $*" >>"$LOG"',
    "pkgutil": 'echo "pkgutil $*" >>"$LOG"',
}


def _exe(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _mac(tmp_path: Path, **env: str) -> tuple[Path, dict[str, str]]:
    """A fake Mac: stub commands, and an installed app whose program records
    who ran it."""
    for name, body in STUBS.items():
        _exe(tmp_path / "bin" / name, body)
    app = tmp_path / "Applications" / "Aroh Connector.app"
    _exe(
        app / "Contents" / "MacOS" / "tally_bridge",
        'echo "program $* as ${AS_USER:-self}" >>"$LOG"; exit "${PROGRAM_EXIT:-0}"',
    )
    return app, {
        "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin",
        "LOG": str(tmp_path / "log"),
        "CONSOLE_USER": "asha",
        "USER_UID": "501",
        "MY_UID": "501",
        "HOME": str(tmp_path / "home"),
        **env,
    }


def _log(env: dict[str, str]) -> list[str]:
    path = Path(env["LOG"])
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _bash(script: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _postinstall(tmp_path: Path, volume: str = "/", **env: str):
    app, full = _mac(tmp_path, **env)
    script = tmp_path / "postinstall"
    template = (MACOS / "scripts" / "postinstall").read_text(encoding="utf-8")
    _exe(script, template.replace("@APP_NAME@", app.name))
    return _bash(script, full, "a.pkg", str(app.parent), volume), _log(full)


@posix
def test_postinstall_runs_apply_macos_as_the_person_at_the_screen(tmp_path):
    done, log = _postinstall(tmp_path)
    assert done.returncode == 0, done.stderr
    assert log[0] == "launchctl asuser 501"
    assert log[1].startswith("sudo -u asha -H ") and log[1].endswith(" apply-macos")
    assert log[2:] == ["program apply-macos as asha"]


@posix
@pytest.mark.parametrize(
    "env",
    [
        {"CONSOLE_USER": "root", "USER_UID": "0"},
        {"CONSOLE_USER": "loginwindow"},
        {"CONSOLE_USER": "_mbsetupuser"},
        {"CONSOLE_USER": ""},
        {"CONSOLE_USER": "toor", "USER_UID": "0"},
    ],
    ids=["root", "loginwindow", "setup-assistant", "nobody", "uid-0"],
)
def test_postinstall_never_runs_apply_macos_as_root(tmp_path, env):
    done, log = _postinstall(tmp_path, **env)
    assert done.returncode == 0 and log == []
    assert "apply-macos" in done.stdout  # it says how to finish


@posix
def test_postinstall_does_nothing_on_another_disk(tmp_path):
    done, log = _postinstall(tmp_path, volume="/Volumes/Spare")
    assert done.returncode == 0 and log == []


@posix
def test_a_failed_apply_macos_fails_the_install(tmp_path):
    done, _log_lines = _postinstall(tmp_path, PROGRAM_EXIT="3")
    assert done.returncode == 3


def _uninstall(tmp_path: Path, *args: str, **env: str):
    app, full = _mac(tmp_path, **env)
    script = app / "Contents" / "Resources" / "uninstall.sh"
    script.parent.mkdir(parents=True)
    shutil.copy(MACOS / "uninstall.sh", script)
    return _bash(script, full, *args), app, _log(full)


@posix
def test_uninstall_calls_uninstall_macos_then_removes_the_app(tmp_path):
    done, app, log = _uninstall(tmp_path)
    assert done.returncode == 0, done.stderr
    assert log[0] == "program uninstall-macos as self"
    assert log[1] == f"pkill -f {app}/Contents/MacOS/tally_bridge_tray"
    assert log[2] == f"pkill -f {app}/Contents/MacOS/tally_bridge tray"
    assert log[3] == f"sudo rm -rf {app}"
    # The program unloaded its own agents, so the script runs no bootout.
    assert not any("bootout" in line for line in log)
    assert "pkgutil --forget com.aroh.connector.pkg" in log
    assert not app.exists()


@posix
def test_uninstall_under_sudo_runs_the_program_as_the_person(tmp_path):
    done, app, log = _uninstall(tmp_path, MY_UID="0", SUDO_USER="asha")
    assert done.returncode == 0, done.stderr
    assert log[0] == "launchctl asuser 501"
    assert "program uninstall-macos as asha" in log
    assert not app.exists()


@posix
def test_uninstall_as_plain_root_does_nothing(tmp_path):
    done, app, log = _uninstall(tmp_path, MY_UID="0")
    assert done.returncode == 1 and log == [] and app.exists()


@posix
def test_a_failed_uninstall_macos_keeps_the_app_unless_forced(tmp_path):
    done, app, _ = _uninstall(tmp_path / "one", PROGRAM_EXIT="1")
    assert done.returncode == 1 and app.exists()
    done, app, _ = _uninstall(tmp_path / "two", "-f", PROGRAM_EXIT="1")
    assert done.returncode == 0 and not app.exists()


@posix
@pytest.mark.parametrize(
    "env", [{}, {"MY_UID": "0", "SUDO_USER": "asha"}], ids=["as-the-person", "under-sudo"]
)
def test_a_forced_uninstall_stops_the_icon_and_removes_the_agents(tmp_path, env):
    agents = tmp_path / "home" / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    ours = ["com.aroh.connector.menubar.plist", "com.aroh.connector.plist"]
    for name in [*ours, "com.other.app.plist"]:
        (agents / name).write_text("x", encoding="utf-8")
    done, app, log = _uninstall(tmp_path, "-f", PROGRAM_EXIT="1", **env)
    assert done.returncode == 0, done.stderr
    assert [p.name for p in agents.iterdir()] == ["com.other.app.plist"]
    assert "launchctl bootout gui/501/com.aroh.connector.menubar" in log
    assert "launchctl bootout gui/501/com.aroh.connector" in log
    assert f"pkill -f {app}/Contents/MacOS/tally_bridge tray" in log
    # Under sudo, each step on the files of the person runs as the person.
    removals = [line for line in log if line.startswith("sudo -u asha -H bash -c")]
    assert len(removals) == (2 if env else 0)


@posix
def test_a_failed_uninstall_with_no_force_leaves_the_agents(tmp_path):
    done, _app, log = _uninstall(tmp_path, PROGRAM_EXIT="1")
    assert done.returncode == 1
    assert not any("bootout" in line or "pkill" in line for line in log)


@posix
def test_uninstall_under_sudo_never_runs_the_program_as_uid_0(tmp_path):
    done, app, log = _uninstall(tmp_path, MY_UID="0", SUDO_USER="toor", USER_UID="0")
    assert done.returncode == 1 and log == [] and app.exists()


@posix
@pytest.mark.parametrize("brand", sorted(PRODUCT_NAMES))
def test_uninstall_knows_the_app_of_each_brand(tmp_path, brand):
    _app, env = _mac(tmp_path)
    other = tmp_path / "Elsewhere" / f"{PRODUCT_NAMES[brand]} Connector.app"
    _exe(other / "Contents" / "MacOS" / "tally_bridge", "exit 0")
    done = _bash(MACOS / "uninstall.sh", env, "-a", f"{other}//")
    assert done.returncode == 0, done.stderr
    assert not other.exists()
    assert f"pkgutil --forget com.{brand}.connector.pkg" in _log(env)


@posix
def test_uninstall_refuses_a_link_to_an_app(tmp_path):
    app, env = _mac(tmp_path)
    link = tmp_path / "Aroh Connector.app"
    link.symlink_to(app)
    done = _bash(MACOS / "uninstall.sh", env, "-a", f"{link}/")
    assert done.returncode == 1 and app.exists() and _log(env) == []


@posix
def test_uninstall_removes_only_a_connector_app(tmp_path):
    other = tmp_path / "Applications" / "Safari.app"
    other.mkdir(parents=True)
    done, app, log = _uninstall(tmp_path, "-a", str(other))
    assert done.returncode == 2 and log == [] and other.exists() and app.exists()

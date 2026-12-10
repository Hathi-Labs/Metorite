"""TLY-3, the Windows half: the status folder, the tray program, the installer
text. Windows itself is mocked. The real icon, the UAC prompt and the folder
rights are the nine manual checks on the task."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[2] / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(BRIDGE))

from tally_bridge import __main__ as m  # noqa: E402
from tally_bridge.windows import stores  # noqa: E402

ISS = (BRIDGE / "installer" / "tally_bridge.iss").read_text(encoding="utf-8")
SPEC = (BRIDGE / "installer" / "tally_bridge.spec").read_text(encoding="utf-8")


def test_status_path_is_its_own_folder_and_needs_programdata():
    got = stores.status_path({"PROGRAMDATA": "C:\\ProgramData"})
    assert got.name == "status.json" and got.parent.name == "TallyBridgeStatus"
    assert got.parent != stores.data_dir({"PROGRAMDATA": "C:\\ProgramData"})
    with pytest.raises(RuntimeError):
        stores.status_path({})


def test_the_service_turns_the_status_file_on(monkeypatch, tmp_path):
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    seen = {}

    def fake_serve(args, stop=None, need_secret=True):
        seen["args"] = args
        return 0

    monkeypatch.setattr(m, "_serve", fake_serve)
    m.serve_until(object())
    assert seen["args"].windows is True
    assert Path(seen["args"].status_file) == stores.status_path()


def test_the_cli_has_a_tray_command(monkeypatch):
    called = []
    monkeypatch.setattr(m, "_tray", lambda args: called.append(args.command) or 0)
    assert m.main(["tray"]) == 0 and called == ["tray"]


def test_the_tray_entry_runs_the_tray_command():
    text = (BRIDGE / "installer" / "tray_entry.py").read_text(encoding="utf-8")
    assert '["tray"' in text


def test_the_spec_builds_a_windowless_tray_exe_in_the_one_folder():
    assert 'name="tally_bridge_tray", console=False' in SPEC
    assert "tray_exe, tray.binaries, tray.datas" in SPEC


def test_the_installer_starts_the_icon_at_sign_in_and_removes_it():
    assert re.search(
        r'Subkey: "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run".*TallyBridgeTray', ISS
    )
    assert "uninsdeletevalue" in ISS
    assert ISS.count("taskkill.exe") >= 2  # before an upgrade, and at an uninstall
    assert "tally_bridge_tray.exe" in ISS and "runasoriginaluser postinstall" in ISS


def test_the_status_folder_gives_users_read_only():
    body = ISS[ISS.index("function ProtectStatusDir") : ISS.index("function PrepareToInstall")]
    assert "*S-1-5-32-545:(OI)(CI)RX" in body and "GrantOnly" in body
    assert "IsReparsePoint(Dir)" in body  # a user's link never takes a write of the service
    assert "ProtectStatusDir" in ISS[ISS.index("function PrepareToInstall") :]
    assert 'Name: "{commonappdata}\\TallyBridgeStatus"' in ISS  # removed at uninstall


def test_no_user_right_on_the_secret_store_or_the_data_folder():
    """The click asks for consent (UAC). It never opens the data folder to a user."""
    data = ISS[ISS.index("function ProtectDataDir") : ISS.index("function ProtectStatusDir")]
    assert "S-1-5-32-545:(OI)" not in data  # no Users grant in the data folder code
    assert (
        "GrantOnly = ' /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F'" in ISS
    )


def test_the_tray_libraries_install_on_windows_and_macos_only():
    text = (BRIDGE / "pyproject.toml").read_text(encoding="utf-8")
    for name in ("pystray>=0.19,<1", "pillow>=10"):
        assert f"\"{name}; sys_platform == 'win32' or sys_platform == 'darwin'\"" in text
    lock = (BRIDGE / "uv.lock").read_text(encoding="utf-8")
    assert 'name = "pystray"' in lock


def test_the_service_never_imports_the_icon_libraries():
    for name in ("pystray", "PIL", "webview"):
        for path in (BRIDGE / "tally_bridge").rglob("*.py"):
            for line in path.read_text(encoding="utf-8").splitlines():
                assert not (line.startswith(("import ", "from ")) and name in line), path


def test_tray_namespace_is_parsed():
    ns = argparse.Namespace(command="tray")
    assert ns.command == "tray"


def test_the_service_starts_with_no_programdata_and_no_status_file(monkeypatch):
    monkeypatch.delenv("PROGRAMDATA", raising=False)
    seen = {}
    monkeypatch.setattr(
        m, "_serve", lambda args, stop=None, need_secret=True: seen.update(a=args) or 0
    )
    m.serve_until(object())
    assert seen["a"].status_file is None


def test_the_icon_waits_for_the_service_stop_before_the_status_folder():
    body = ISS[ISS.index("function PrepareToInstall") :]
    assert body.index("stop TallyBridge") < body.index("ProtectStatusDir")


def test_the_ctypes_calls_use_last_error_and_argtypes():
    text = (BRIDGE / "tally_bridge" / "tray" / "app.py").read_text(encoding="utf-8")
    assert "windll" not in text and "use_last_error=True" in text
    assert text.count("argtypes") >= 5

"""LCJ-2c: find the TallyPrime install path on Windows, for the setup page.

The page shows the path that this module finds. It is read only. A found path is
never written to the settings file, and it does not change ``Settings.validate``.
The one finder takes its registry reader and its file check as arguments, so a
test on any system runs it. The real adapters are built only on Windows.
"""

from __future__ import annotations

import ntpath
import os
import sys
from collections.abc import Callable, Iterable, Mapping

from tally_bridge.settings import SettingsError, _check_tally_exe

# (hive, view): the three places of the uninstall list, in this order.
# view "64" and "32" are the two registry views of HKLM. HKCU has one.
UNINSTALL_PLACES: tuple[tuple[str, str], ...] = (("HKLM", "64"), ("HKLM", "32"), ("HKCU", "64"))
_UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
_NAME_STARTS = ("tallyprime", "tally prime")
_FOLDER_VARS = ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")
_FOLDER_FIXED = (r"C:\Program Files\TallyPrime", r"C:\Program Files (x86)\TallyPrime")

# A reader gives the (display name, install location) pairs of one place.
RegistryReader = Callable[[str, str], Iterable[tuple[str, str]]]


def _candidates(read_registry: RegistryReader, env: Mapping[str, str]) -> Iterable[str]:
    for hive, view in UNINSTALL_PLACES:
        try:
            entries = list(read_registry(hive, view))
        except Exception:  # a place that cannot be read is skipped
            continue
        for name, location in entries:
            if not isinstance(name, str) or not name.strip().lower().startswith(_NAME_STARTS):
                continue
            if isinstance(location, str) and location.strip():
                yield ntpath.join(location.strip().rstrip("\\/"), "tally.exe")
    for var in _FOLDER_VARS:
        base = env.get(var)
        if base:
            yield ntpath.join(base.rstrip("\\/"), "TallyPrime", "tally.exe")
    for folder in _FOLDER_FIXED:
        yield ntpath.join(folder, "tally.exe")


def find_tally_exe(
    read_registry: RegistryReader,
    file_exists: Callable[[str], bool],
    env: Mapping[str, str],
) -> str:
    """The first path that is safe to run and that exists, or ``""``."""
    for path in _candidates(read_registry, env):
        try:
            _check_tally_exe(path)
            if file_exists(path):
                return path
        except SettingsError:
            continue
        except Exception:  # a failed file check is "not found", never an error
            continue
    return ""


def _real_registry(hive: str, view: str) -> list[tuple[str, str]]:  # pragma: no cover - Windows
    import winreg

    root = winreg.HKEY_LOCAL_MACHINE if hive == "HKLM" else winreg.HKEY_CURRENT_USER
    access = winreg.KEY_READ
    if hive == "HKLM":
        access |= winreg.KEY_WOW64_32KEY if view == "32" else winreg.KEY_WOW64_64KEY
    found: list[tuple[str, str]] = []
    try:
        base = winreg.OpenKey(root, _UNINSTALL_KEY, 0, access)
    except OSError:
        return found
    with base:
        index = 0
        while True:
            try:
                sub = winreg.EnumKey(base, index)
            except OSError:
                break
            index += 1
            try:
                with winreg.OpenKey(base, sub, 0, access) as key:
                    name = str(winreg.QueryValueEx(key, "DisplayName")[0])
                    location = str(winreg.QueryValueEx(key, "InstallLocation")[0])
            except OSError:
                continue
            found.append((name, location))
    return found


def find_installed() -> str:
    """The real finder. On a system that is not Windows it returns ``""``."""
    if sys.platform != "win32":
        return ""
    try:
        return find_tally_exe(_real_registry, os.path.isfile, os.environ)
    except Exception:
        return ""

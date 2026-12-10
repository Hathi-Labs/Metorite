"""The LaunchAgent that starts the program at login, as the person (CONN-D6).

A LaunchAgent runs in the session of the person who installed the program,
so the program needs no root right. ``launchd`` starts it at login
(``RunAtLoad``) and starts it again after a crash (``KeepAlive`` with
``SuccessfulExit`` false). A clean stop stays stopped.

Each command is a fixed list of words, run by the ``Runner`` seam with no
shell, like ``windows/system.py``. A test on Linux checks each command word
for word. The plist holds the program path and the data folder, and no
secret: the program reads its keys from the Keychain when it starts.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from tally_bridge.macos import macos_brand, stores
from tally_bridge.protected import ProtectError

Runner = Callable[[Sequence[str]], int]

#: The full path, so a changed PATH cannot put another program in its place.
LAUNCHCTL = "/bin/launchctl"
PLIST_MODE = 0o644
LOG_FILE = "connector.log"
MENUBAR_LOG_FILE = "menubar.log"
MENUBAR_SUFFIX = ".menubar"

#: The words of an uninstall that leaves the Keychain item, with the way to
#: remove it by hand. The command names the item, and it holds no secret.
KEYCHAIN_LEFT = (
    "The Keychain item {service} stays, because the Keychain refused the delete."
    " Open Keychain Access and delete it, or run:"
    " security delete-generic-password -s {service} -a store-key"
)

#: The variables that ``launchctl`` needs. A child gets only these, never the
#: whole environment of the program.
CHILD_ENV_NAMES = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR")

#: A reinstall waits until the old agent is gone before it bootstraps. The
#: wait is ``UNLOAD_POLLS`` checks, ``UNLOAD_POLL_S`` seconds apart.
UNLOAD_POLL_S = 0.25
UNLOAD_POLLS = 40

#: The pause. A test patches it, so no test really waits.
sleep = time.sleep


class KeyDeleter(Protocol):
    def delete_key(self) -> None: ...


def child_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of a child command: :data:`CHILD_ENV_NAMES` only."""
    source = os.environ if env is None else env
    return {name: source[name] for name in CHILD_ENV_NAMES if name in source}


def run(argv: Sequence[str]) -> int:  # pragma: no cover - macOS
    """Run one command with no shell. Returns the exit code."""
    return subprocess.run(list(argv), check=False, capture_output=True, env=child_env()).returncode


def run_timed(argv: Sequence[str], timeout_s: float) -> int:
    """Run one command with no shell and a limited environment, and wait at
    most *timeout_s* seconds. Returns the exit code. It raises ``TimeoutError``
    when the command does not finish, and ``OSError`` when it does not start.

    The menu-bar click uses it, so a spawn of the program stays in this module."""
    try:
        done = subprocess.run(
            list(argv), check=False, capture_output=True, env=child_env(), timeout=timeout_s
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("the command did not finish") from exc
    return done.returncode


def label(brand: str | None = None) -> str:
    """The launchd label of the build brand: ``com.<brand>.connector``."""
    return f"com.{macos_brand(brand)}.connector"


def plist_path(home: str | os.PathLike[str] | None = None, brand: str | None = None) -> Path:
    """``~/Library/LaunchAgents/<label>.plist``."""
    base = Path(home) if home is not None else Path.home()
    return base / "Library" / "LaunchAgents" / f"{label(brand)}.plist"


def menubar_label(brand: str | None = None) -> str:
    """The launchd label of the menu-bar icon: ``com.<brand>.connector.menubar``."""
    return label(brand) + MENUBAR_SUFFIX


def menubar_plist_path(
    home: str | os.PathLike[str] | None = None, brand: str | None = None
) -> Path:
    """``~/Library/LaunchAgents/<menubar label>.plist``."""
    return plist_path(home, brand).with_name(f"{menubar_label(brand)}.plist")


def program_arguments(executable: str, frozen: bool) -> list[str]:
    """The command that ``launchd`` runs.

    A packed app (``frozen``) is its own program. A dev run starts the
    package through the Python that runs it. The path comes from the caller,
    so this module names no install folder."""
    if frozen:
        return [executable, "serve", "--macos"]
    return [executable, "-m", "tally_bridge", "serve", "--macos"]


def menubar_arguments(executable: str, frozen: bool) -> list[str]:
    """The command of the menu-bar agent: ``tray --macos``, in the forms of
    :func:`program_arguments`."""
    if frozen:
        return [executable, "tray", "--macos"]
    return [executable, "-m", "tally_bridge", "tray", "--macos"]


def current_program_arguments() -> list[str]:
    """:func:`program_arguments` for the program that runs now."""
    return program_arguments(sys.executable, bool(getattr(sys, "frozen", False)))


def plist_dict(
    arguments: Sequence[str], home: str | os.PathLike[str] | None = None, brand: str | None = None
) -> dict[str, Any]:
    """The content of the plist. The two logs go to the data folder."""
    folder = stores.data_dir(home, brand)
    log = str(folder / LOG_FILE)
    return {
        "Label": label(brand),
        "ProgramArguments": list(arguments),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ProcessType": "Background",
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }


def menubar_plist_dict(
    arguments: Sequence[str], home: str | os.PathLike[str] | None = None, brand: str | None = None
) -> dict[str, Any]:
    """The plist of the menu-bar icon. It runs in the Aqua session only,
    because a menu bar needs a screen. It holds no secret."""
    log = str(stores.data_dir(home, brand) / MENUBAR_LOG_FILE)
    return {
        "Label": menubar_label(brand),
        "ProgramArguments": list(arguments),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Interactive",
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }


def plist_bytes(
    arguments: Sequence[str], home: str | os.PathLike[str] | None = None, brand: str | None = None
) -> bytes:
    data = plist_dict(arguments, home, brand)
    return plistlib.dumps(data, fmt=plistlib.FMT_XML, sort_keys=True)


def write_plist(
    arguments: Sequence[str], home: str | os.PathLike[str] | None = None, brand: str | None = None
) -> Path:
    """Write the plist atomically, with mode 644: a new file, then a replace."""
    return _write_plist_file(plist_path(home, brand), plist_bytes(arguments, home, brand))


def write_menubar_plist(
    arguments: Sequence[str], home: str | os.PathLike[str] | None = None, brand: str | None = None
) -> Path:
    """Write the plist of the menu-bar agent, like :func:`write_plist`."""
    data = plistlib.dumps(
        menubar_plist_dict(arguments, home, brand), fmt=plistlib.FMT_XML, sort_keys=True
    )
    return _write_plist_file(menubar_plist_path(home, brand), data)


def _write_plist_file(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PLIST_MODE)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.chmod(tmp, PLIST_MODE)
    os.replace(tmp, path)
    return path


def bootstrap(uid: int, path: str | os.PathLike[str]) -> list[str]:
    return [LAUNCHCTL, "bootstrap", f"gui/{uid}", str(path)]


def bootout(uid: int, brand: str | None = None) -> list[str]:
    return [LAUNCHCTL, "bootout", f"gui/{uid}/{label(brand)}"]


def print_agent(uid: int, brand: str | None = None) -> list[str]:
    """``launchctl print`` of the label. It exits non-zero when none is loaded."""
    return [LAUNCHCTL, "print", f"gui/{uid}/{label(brand)}"]


def bootout_menubar(uid: int, brand: str | None = None) -> list[str]:
    return [LAUNCHCTL, "bootout", f"gui/{uid}/{menubar_label(brand)}"]


def install_menubar(
    runner: Runner = run,
    uid: int | None = None,
    home: str | os.PathLike[str] | None = None,
    arguments: Sequence[str] | None = None,
    brand: str | None = None,
) -> int:
    """Write the plist of the menu-bar agent and load it. Returns the exit
    code of ``bootstrap``. The caller keeps the main install whole when this
    fails (CONN-3c)."""
    who = os.getuid() if uid is None else uid
    args = (
        arguments
        if arguments is not None
        else menubar_arguments(sys.executable, bool(getattr(sys, "frozen", False)))
    )
    path = write_menubar_plist(args, home, brand)
    runner(bootout_menubar(who, brand))
    return runner(bootstrap(who, path))


def install(
    runner: Runner = run,
    uid: int | None = None,
    home: str | os.PathLike[str] | None = None,
    arguments: Sequence[str] | None = None,
    brand: str | None = None,
) -> int:
    """Write the plist and load it. Returns the exit code of ``bootstrap``.

    An agent that an earlier install loaded is unloaded first, so a second
    install loads the new plist. That ``bootout`` fails when no agent is
    loaded, and the install ignores its code. It then waits until the old
    agent is gone. A failed bootstrap gets one retry after the same wait."""
    who = os.getuid() if uid is None else uid
    args = arguments if arguments is not None else current_program_arguments()
    path = write_plist(args, home, brand)
    runner(bootout(who, brand))
    _wait_unloaded(runner, who, brand)
    code = runner(bootstrap(who, path))
    if code != 0:
        # macOS can refuse the bootstrap while the old agent still stops.
        _wait_unloaded(runner, who, brand)
        code = runner(bootstrap(who, path))
    return code


def _wait_unloaded(runner: Runner, uid: int, brand: str | None = None) -> bool:
    """Poll until ``launchctl print`` no longer finds the agent. False on timeout."""
    for _ in range(UNLOAD_POLLS):
        if runner(print_agent(uid, brand)) != 0:
            return True
        sleep(UNLOAD_POLL_S)
    return False


def uninstall(
    runner: Runner = run,
    uid: int | None = None,
    home: str | os.PathLike[str] | None = None,
    protector: KeyDeleter | None = None,
    brand: str | None = None,
) -> str | None:
    """Undo each change: unload the menu-bar agent and the agent, then remove the plist, the
    Keychain item and the data folder. An agent that is not loaded, or a
    part that is already gone, is not an error.

    A locked Keychain can refuse the delete. The uninstall then still
    removes the data folder, and it returns the sentence for the person
    (:data:`KEYCHAIN_LEFT`). It returns None when each part is gone."""
    from tally_bridge.macos.keychain import KeychainProtector, service_name

    who = os.getuid() if uid is None else uid
    runner(bootout_menubar(who, brand))
    menubar_plist_path(home, brand).unlink(missing_ok=True)
    runner(bootout(who, brand))
    plist_path(home, brand).unlink(missing_ok=True)
    left = None
    try:
        (protector or KeychainProtector(brand=brand)).delete_key()
    except ProtectError:
        left = KEYCHAIN_LEFT.format(service=service_name(brand))
    folder = stores.data_path(home, brand)
    if folder.exists():
        shutil.rmtree(folder)
    return left

"""The tray icon itself (TLY-3). It reads ``status.json`` and shows a state.

``Tray`` holds the logic and takes its parts as arguments, so a test on Linux
runs it with a fake icon. ``run_tray`` is the Windows entry: it imports
``pystray`` and ``Pillow`` there and nowhere else, so the service and the
tests never need them.

**The click.** The setup page refuses a request with no setup key, and the
guard stays as it is. CONN-7h: on Windows, a click first asks the setup pipe
of the service (``request_setup_key``). The service gives the setup address
with a new key that lives 15 minutes, with no consent prompt
(``windows/setup_pipe.py``). It gives it to the person who installed the
program, and to an administrator whose token is elevated or has UAC off. An
administrator with a filtered token gets the consent prompt.

When the pipe fails (no service, a refusal, a timeout), the click falls back
to the command that the installer uses (``setup-link --url-file``). That
command replaces the setup secret in ``secrets.bin``, and only SYSTEM and the
administrators may write that file. So the click starts the command with a
Windows consent prompt (``runas``, UAC), and it opens the address that the
command wrote. A person who is not an administrator sees the prompt and
cannot go on, which is the rule: no user right on the secret store changes.
The installer opens ``status.json`` for read only, in its own folder.
"""

from __future__ import annotations

import logging
import re
import tempfile
import webbrowser
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any
from urllib.parse import urlsplit

from tally_bridge.brand import product_name
from tally_bridge.tray.status import (
    CONNECTED,
    NOT_CONNECTED,
    STATES,
    TALLY_CLOSED,
    closed_words,
    read_status,
    state_of,
)
from tally_bridge.windows import setup_pipe

log = logging.getLogger("tally_bridge.tray")

POLL_S = 2.0
LABELS = {
    CONNECTED: "Connected",
    TALLY_CLOSED: "TallyPrime is closed",
    NOT_CONNECTED: "Not connected",
}
#: Green, amber, grey. A state never rests on colour alone: the title names it.
COLOURS = {CONNECTED: (46, 160, 67), TALLY_CLOSED: (219, 160, 0), NOT_CONNECTED: (130, 130, 130)}
SETUP_TIMEOUT_S = 60

OpenSetup = Callable[[], str | None]


def title(state: str, closed: str | None = None) -> str:
    """The title of *state*. CONN-2: *closed* is the words of the plug-in for
    ``TALLY_CLOSED`` (``status.closed_words``). None keeps "TallyPrime is closed"."""
    label = closed if state == TALLY_CLOSED and closed else LABELS[state]
    return f"{product_name()}: {label}"


SETUP_FAILED = "The setup page did not start. Ask your administrator for help."
SETUP_RETRY = "The setup page did not start. Try again in a minute."

#: ``launch(url_file)`` starts ``setup-link`` with a consent prompt, waits for
#: it, and returns its exit code. It may raise ``OSError`` or ``TimeoutError``.
Launch = Callable[[Path], int]


def setup_link_params(url_file: Path) -> str:
    """The arguments of ``tally_bridge.exe`` for one setup address. Every value
    is quoted, so a path with a space stays one argument."""
    return f'setup-link --windows --url-file "{url_file}"'


#: CONN-7h: ``exchange(pipe_path, request, timeout_s)`` sends one request on
#: the setup pipe and returns the answer bytes. It may raise any error.
Exchange = Callable[[str, bytes, float], bytes]
#: Seconds that the click waits for the setup pipe before the consent prompt.
PIPE_TIMEOUT_S = 3.0
_PIPE_QUERY = re.compile(r"\Ak=[A-Za-z0-9_-]{43}\Z")


def request_setup_key(
    pipe_name: str = setup_pipe.PIPE_PATH,
    timeout_s: float = PIPE_TIMEOUT_S,
    opener: Exchange | None = None,
) -> str | None:
    """CONN-7h: the setup address from the setup pipe of the service, or None
    when the pipe fails. The answer must be ``http://127.0.0.1:<port>/setup``
    with one key of 43 characters and nothing more. Nothing of the answer
    goes to the log."""
    exchange = opener or setup_pipe.exchange
    try:
        raw = exchange(pipe_name, setup_pipe.REQUEST, timeout_s)
    except Exception as exc:  # pywintypes.error is not an OSError
        log.info("The setup pipe did not answer (%s).", type(exc).__name__)
        return None
    if not isinstance(raw, bytes) or not raw or len(raw) > setup_pipe.MAX_ANSWER:
        return None
    try:
        url = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        return None
    if not _is_local(url):
        return None
    parts = urlsplit(url)
    if parts.path != "/setup" or parts.fragment or not _PIPE_QUERY.match(parts.query):
        return None
    return url


def open_setup_page(
    launch: Launch,
    open_url: Callable[[str], object] = webbrowser.open,
    folder: str | None = None,
    pipe: Callable[[], str | None] | None = None,
) -> str | None:
    """Make a new setup address and open it. Returns None, or one plain
    sentence when it failed. CONN-7h: *pipe* (``request_setup_key``) goes
    first. When it gives no address, *launch* runs as before."""
    if pipe is not None:
        try:
            url = pipe()
        except Exception:
            url = None
        if url is not None and _is_local(url):
            open_url(url)
            return None
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        url_file = Path(tmp) / "setup-url.txt"
        try:
            code = launch(url_file)
        except (OSError, TimeoutError):
            return SETUP_RETRY
        if code != 0:
            return SETUP_FAILED
        try:
            url = url_file.read_text(encoding="utf-8").strip()
        except OSError:
            return SETUP_RETRY
    if not _is_local(url):
        return SETUP_FAILED
    open_url(url)
    return None


def elevated_launch(
    exe: Path, wait_s: float = SETUP_TIMEOUT_S
) -> Launch:  # pragma: no cover - Windows only
    """A ``Launch`` that runs *exe* with the ``runas`` verb, hidden, and waits.
    A refused prompt gives ``OSError`` (the person said no)."""
    import ctypes
    from ctypes import wintypes

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    class Info(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(Info)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL

    def launch(url_file: Path) -> int:
        info = Info()
        info.cbSize = ctypes.sizeof(Info)
        info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
        info.lpVerb = "runas"
        info.lpFile = str(exe)
        info.lpParameters = setup_link_params(url_file)
        info.nShow = 0  # SW_HIDE
        if not shell32.ShellExecuteExW(ctypes.byref(info)):
            raise OSError("The consent prompt was refused or did not open.")
        try:
            if kernel.WaitForSingleObject(info.hProcess, int(wait_s * 1000)) != 0:
                raise TimeoutError("setup-link did not finish")
            code = wintypes.DWORD()
            kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
            return int(code.value)
        finally:
            kernel.CloseHandle(info.hProcess)

    return launch


def macos_launch(
    executable: str | None = None,
    frozen: bool | None = None,
    runner: Callable[[list[str], float], int] | None = None,
    wait_s: float = SETUP_TIMEOUT_S,
) -> Launch:
    """CONN-3c: a ``Launch`` for macOS. It runs ``setup-link --macos
    --url-file`` as the same person, with no consent prompt, because that
    person owns the data folder. The spawn goes through ``macos.launchagent``
    (no shell, a limited environment). It raises ``TimeoutError`` or
    ``OSError`` like :func:`elevated_launch`."""
    import sys

    from tally_bridge.macos import launchagent

    exe = sys.executable if executable is None else executable
    packed = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if packed and Path(exe).name == "tally_bridge_tray":
        # CONN-3d: a double-clicked icon is the menu-bar program. Setup runs as
        # ``tally_bridge`` beside it, which made the Keychain item, so macOS
        # does not see a second program that asks for the key.
        exe = str(Path(exe).with_name("tally_bridge"))
    run = runner or launchagent.run_timed
    prefix = [exe] if packed else [exe, "-m", "tally_bridge"]

    def launch(url_file: Path) -> int:
        return run([*prefix, "setup-link", "--macos", "--url-file", str(url_file)], wait_s)

    return launch


def refresh_icon(tray: Tray, icon: Any, make_image: Callable[[str], Any]) -> bool:
    """One poll: read the file, and show the new state on *icon* (image and
    title). Returns True when the state changed."""
    state = tray.tick()
    if state is None:
        return False
    icon.icon = make_image(state)
    icon.title = title(state, tray.closed)
    return True


def click_icon(tray: Tray, icon: Any) -> str | None:
    """A click: open the setup page. A failure shows its plain sentence in
    a notification. When ``icon.notify`` fails, the person sees nothing, and
    the sentence goes to the log only. Returns the sentence, or None."""
    note = tray.click()
    if note:
        try:
            icon.notify(note, title(tray.state, tray.closed))
        except Exception:
            log.warning("%s", note)
    return note


def background_click(
    tray: Tray, icon: Any, starter: Callable[..., Any] | None = None
) -> Callable[[], bool]:
    """The menu callback of "Open setup". The macOS back end runs a menu
    callback on the main thread, and ``setup-link`` can take 60 seconds. So
    the callback starts :func:`click_icon` on a daemon thread and returns at
    once. One click runs at a time: a click while one runs does nothing.
    The callback returns True when it started a click. A worker error goes
    to the log, and the icon stays alive."""
    import threading

    make = starter or threading.Thread
    busy = threading.Lock()

    def work() -> None:
        try:
            click_icon(tray, icon)
        except Exception:
            log.exception("the setup click failed")
        finally:
            busy.release()

    def handler() -> bool:
        if not busy.acquire(blocking=False):
            return False
        try:
            make(target=work, daemon=True).start()
        except BaseException:
            busy.release()
            raise
        return True

    return handler


#: The lock file of the menu-bar icon, beside the status file.
MENUBAR_LOCK = "menubar.lock"


def hold_single_copy(lock_file: Path) -> IO[str] | None:
    """CONN-3d: the lock of the one menu-bar icon. A double click can start a
    second copy beside the one of ``launchd``. Returns the open file, which
    holds the lock until the program ends, or None when another copy holds it."""
    import fcntl

    handle = lock_file.open("a", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def run_tray_macos(status_path: Path, launch: Launch) -> int:  # pragma: no cover - macOS only
    """CONN-3c: the menu-bar icon. It uses the macOS back end of ``pystray``,
    with a file lock in place of the Windows mutex. It runs until Quit. A
    second copy ends at once with code 0, so ``launchd`` does not restart it."""
    import threading

    lock = hold_single_copy(status_path.with_name(MENUBAR_LOCK))
    if lock is None:
        return 0

    import pystray

    tray = Tray(status_path, lambda: open_setup_page(launch))
    stop = threading.Event()
    on_click = None
    icon = pystray.Icon(
        "tally_bridge",
        _image(tray.state),
        title(tray.state, tray.closed),
        menu=pystray.Menu(
            pystray.MenuItem("Open setup", lambda *_: on_click(), default=True),
            pystray.MenuItem("Quit", lambda *_: (stop.set(), icon.stop())),
        ),
    )

    on_click = background_click(tray, icon)

    def poll() -> None:
        while not stop.wait(POLL_S):
            refresh_icon(tray, icon, _image)

    threading.Thread(target=poll, daemon=True).start()
    with lock:
        icon.run()
    return 0


def _is_local(url: str) -> bool:
    """Only ``http://127.0.0.1:<port>/...``, with no user name or password."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "http"
        and parts.hostname == "127.0.0.1"
        and port is not None
        and parts.username is None
        and parts.password is None
    )


class Tray:
    """The state of the icon. ``tick`` reads the file, and returns the state
    when it changed since the last tick, else None."""

    def __init__(
        self,
        status_path: Path,
        open_setup: OpenSetup,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._path = status_path
        self._open_setup = open_setup
        self._now = now
        self.state = NOT_CONNECTED
        self.note: str | None = None
        #: CONN-2: the words of TALLY_CLOSED for the kind of the last file.
        self.closed = LABELS[TALLY_CLOSED]
        self._first = True

    def tick(self) -> str | None:
        status = read_status(self._path)
        state = state_of(status, self._now())
        assert state in STATES
        self.closed = closed_words(status)
        changed = self._first or state != self.state
        self._first = False
        self.state = state
        return state if changed else None

    def click(self) -> str | None:
        """A click opens the setup page. Returns the sentence of a failure."""
        self.note = self._open_setup()
        return self.note


def _image(state: str) -> Any:  # pragma: no cover - Windows only
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((6, 6, 58, 58), fill=COLOURS[state] + (255,))
    return img


def run_tray(
    status_path: Path, launch: Launch, open_url: str | None = None
) -> int:  # pragma: no cover - Windows only
    """The tray program. It runs until the person picks Quit. A second copy
    exits at once (one named mutex for each sign-in session)."""
    import threading

    import pystray

    mutex = take_mutex()
    if mutex is None:
        if open_url is not None and _is_local(open_url):
            webbrowser.open(open_url)
        return 0
    if open_url is not None and _is_local(open_url):
        # CONN-7g: the installer's address, on a PC with no WebView2.
        webbrowser.open(open_url)
    # CONN-7h: the setup pipe first, then the consent prompt.
    tray = Tray(status_path, lambda: open_setup_page(launch, pipe=request_setup_key))
    stop = threading.Event()
    icon = pystray.Icon(
        "tally_bridge",
        _image(tray.state),
        title(tray.state, tray.closed),
        menu=pystray.Menu(
            pystray.MenuItem("Open setup", lambda *_: tray.click(), default=True),
            pystray.MenuItem("Quit", lambda *_: (stop.set(), icon.stop())),
        ),
    )

    def poll() -> None:
        while not stop.wait(POLL_S):
            state = tray.tick()
            if state is not None:
                icon.icon = _image(state)
                icon.title = title(state, tray.closed)

    threading.Thread(target=poll, daemon=True).start()
    icon.run()
    release_mutex(mutex)
    return 0


def take_mutex() -> Any:  # pragma: no cover - Windows only
    """The one-instance mutex of this sign-in session, or None when another
    copy of the program holds it."""
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, "Local\\TallyBridgeTray")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        release_mutex(mutex)
        return None
    return mutex


def release_mutex(mutex: Any) -> None:  # pragma: no cover - Windows only
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    if mutex:
        kernel.CloseHandle(mutex)


__all__ = [
    "Tray",
    "background_click",
    "click_icon",
    "elevated_launch",
    "macos_launch",
    "open_setup_page",
    "refresh_icon",
    "release_mutex",
    "request_setup_key",
    "run_tray",
    "run_tray_macos",
    "setup_link_params",
    "take_mutex",
    "title",
]

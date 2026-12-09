"""The window of the connector (CONN-7g, task 5757). It hosts the existing
setup page (``setup.html`` and ``setup.js``) in a desktop window, so the
person never sees a browser or a command. There is no second UI.

``SetupWindow`` holds the logic and takes the window as an argument, so a test
on Linux runs it with a fake. ``run_window_tray`` is the Windows entry. It
imports ``webview`` (pywebview, WebView2 back end) and ``pystray`` there and
nowhere else.

**Safety.** The window loads only a local setup address (``_is_local`` in
``tray.app``). It gets no Python bridge (no ``js_api``), so the page can do
nothing that it cannot do in a browser. The setup guard stays as it is:
WebView2 is Chromium, so it sends the same ``Origin`` and ``Sec-Fetch-Site``
headers as a browser.

**The address (CONN-7h).** Open asks the setup pipe of the service first
(``tray.app.request_setup_key``), with no consent prompt. When the pipe
fails, Open makes the address with the consent prompt, as before
(``PipeFirstUrl``). A key of the pipe lives 15 minutes, so a later Open makes
a new address in place of a page whose key has ended. A key can also end
sooner (a restart of the service, or a new key for another session). So Open
asks the connector once whether the key of the page still works
(``probe_status``), and makes a new address when the answer is 403.

**Close and Quit.** Close hides the window, and the tray icon stays. Quit in
the tray menu ends the program. When WebView2 is not on the PC, the program
keeps the old way: Open starts the browser (``tray.app.run_tray``).
"""

from __future__ import annotations

import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit

from tally_bridge.brand import connector_name
from tally_bridge.windows.setup_pipe import KEY_LIFE_S

log = logging.getLogger("tally_bridge.tray")

WIDTH = 560
#: The wished height. ``place`` makes it shorter on a small screen.
HEIGHT = 720
MIN_SIZE = (440, 560)
#: The registry key of the WebView2 runtime (Evergreen). The value ``pv`` is
#: its version, and "0.0.0.0" or an empty value means that it is not there.
WEBVIEW2_CLIENT = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WEBVIEW2_KEYS = (
    ("HKLM", rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT}"),
    ("HKLM", rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT}"),
    ("HKCU", rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT}"),
)


#: The gap kept free above and below the window, in pixels.
MARGIN = 16


def place(
    work: tuple[int, int, int, int] | None,
) -> tuple[int | None, int | None, int, int]:
    """The x, y, width and height of the window inside *work*, the work area
    (left, top, right, bottom) of the main screen, which leaves out the
    taskbar. The window keeps its size when it fits, and gets shorter (never
    under the minimum) when it does not. None for *work* lets Windows place it."""
    if work is None:
        return None, None, WIDTH, HEIGHT
    left, top, right, bottom = work
    free_w, free_h = right - left, bottom - top
    width = max(MIN_SIZE[0], min(WIDTH, free_w - 2 * MARGIN))
    height = max(MIN_SIZE[1], min(HEIGHT, free_h - 2 * MARGIN))
    x = left + max(0, (free_w - width) // 2)
    y = top + max(0, (free_h - height) // 2)
    return x, y, width, height


def work_area() -> tuple[int, int, int, int] | None:  # pragma: no cover - Windows only
    """The work area of the main screen, or None when Windows does not say."""
    import ctypes
    from ctypes import wintypes

    rect = wintypes.RECT()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        wintypes.UINT,
    ]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
        return None
    return rect.left, rect.top, rect.right, rect.bottom


class Window(Protocol):
    """The part of a pywebview window that ``SetupWindow`` uses."""

    def load_url(self, url: str) -> None: ...
    def show(self) -> None: ...
    def hide(self) -> None: ...
    def restore(self) -> None: ...
    def destroy(self) -> None: ...


class SetupWindow:
    """The state of the one window.

    ``open`` shows the window. It makes a new setup address (``make_url``,
    which may show a consent prompt) only when the window holds no page yet,
    so a second Open shows the page that is there. ``closing`` is the handler
    of the close button: it hides the window and keeps the program, unless
    Quit started the close."""

    def __init__(
        self,
        window: Window,
        make_url: Callable[[], tuple[str | None, str | None]],
        fresh: Callable[[], bool] | None = None,
    ):
        self._window = window
        self._make_url = make_url
        #: CONN-7h: False when the key of the page has ended (a pipe key).
        self._fresh = fresh
        self.url: str | None = None
        self.quitting = False
        self.note: str | None = None

    def show_url(self, url: str) -> None:
        """Load *url* (a checked local address) and show the window."""
        self.url = url
        self._window.load_url(url)
        self.show()

    def show(self) -> None:
        self._window.show()
        self._window.restore()

    def open(self) -> str | None:
        """The Open item of the tray. Returns the sentence of a failure."""
        if self.url is None or (self._fresh is not None and not self._fresh()):
            url, note = self._make_url()
            self.note = note
            if url is None:
                return note
            self.show_url(url)
            return None
        self.note = None
        self.show()
        return None

    def closing(self) -> bool:
        """True lets the window close. False keeps it, hidden."""
        if self.quitting:
            return True
        self._window.hide()
        return False

    def quit(self) -> None:
        self.quitting = True
        self._window.destroy()


#: Seconds before the end of a pipe key when Open makes a new address, so a
#: page never opens with a key that ends at once.
KEY_MARGIN_S = 60.0
#: Seconds that the probe of a page key waits for the connector.
PROBE_TIMEOUT_S = 2.0
#: The route of the probe: the guarded link state that ``setup.js`` polls. It
#: passes the same guard as the page, and it asks nothing of TallyPrime.
PROBE_PATH = "/setup/api/link/state"
#: The header that carries the key, as ``setup.js`` sends it.
PROBE_KEY_HEADER = "X-Setup-Key"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The probe follows no redirect. A 3xx comes back as an answer."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def probe_status(page_url: str, timeout_s: float = PROBE_TIMEOUT_S) -> int | None:
    """CONN-7h: the HTTP status that the connector gives the key of
    *page_url*, or None when it does not answer. 403 means the key has ended.

    It sends one GET to ``http://127.0.0.1:<port>`` of the page, with no
    proxy and no redirect. The key goes only in the ``X-Setup-Key`` header,
    never in the address of the request. The log names the class of an error
    only."""
    from tally_bridge.tray.app import _is_local

    if not _is_local(page_url):
        return None
    parts = urlsplit(page_url)
    keys = parse_qs(parts.query).get("k", [])
    if len(keys) != 1 or not keys[0]:
        return None
    host = f"127.0.0.1:{parts.port}"
    request = urllib.request.Request(
        f"http://{host}{PROBE_PATH}",
        headers={PROBE_KEY_HEADER: keys[0], "Host": host, "Cache-Control": "no-store"},
        method="GET",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=timeout_s) as answer:
            return int(answer.status)
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        exc.close()
        return code
    except Exception as exc:
        log.info("The probe of the setup page did not answer (%s).", type(exc).__name__)
        return None


class PipeFirstUrl:
    """CONN-7h: the address maker of the window. It asks *pipe* first, and
    falls back to *launch* (the consent prompt), through the one rule of
    ``tray.app.open_setup_page``. A foreign address is refused there
    (``_is_local``). Nothing of an address goes to the log.

    ``fresh`` is False when the page holds a pipe key that ends soon, or
    that the connector refuses now (the probe answers 403). A page from the
    consent prompt or from the installer holds the stored secret, which does
    not end, so it stays fresh and is never probed."""

    def __init__(
        self,
        launch: Any,
        pipe: Callable[[], str | None] | None = None,
        open_page: Callable[..., str | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        life_s: float = KEY_LIFE_S,
        probe: Callable[[str], int | None] = probe_status,
    ) -> None:
        self._launch = launch
        self._probe = probe
        #: The address of a page with a pipe key, for the probe only.
        self._pipe_url: str | None = None
        self._pipe = pipe
        self._open_page = open_page
        self._clock = clock
        self._life_s = life_s
        #: When the page got a pipe key, or None for the stored secret.
        self.pipe_made_at: float | None = None

    def __call__(self) -> tuple[str | None, str | None]:
        from tally_bridge.tray.app import open_setup_page

        made: list[str] = []
        from_pipe: list[str] = []

        def ask_pipe() -> str | None:
            url = self._pipe() if self._pipe is not None else None
            if url is not None:
                from_pipe.append(url)
            return url

        note = (self._open_page or open_setup_page)(
            self._launch, open_url=made.append, pipe=ask_pipe if self._pipe else None
        )
        url = made[0] if made else None
        if url is not None:
            by_pipe = bool(from_pipe) and url == from_pipe[0]
            self.pipe_made_at = self._clock() if by_pipe else None
            self._pipe_url = url if by_pipe else None
        return url, note

    def fresh(self) -> bool:
        """Open asks this once. The time rule goes first, with no probe. A
        probe that fails (no answer, a timeout) keeps the page: a service
        that is down cannot make a new key either."""
        if self.pipe_made_at is None or self._pipe_url is None:
            return True
        if self._clock() - self.pipe_made_at >= self._life_s - KEY_MARGIN_S:
            return False
        try:
            status = self._probe(self._pipe_url)
        except Exception as exc:
            log.info("The probe of the setup page failed (%s).", type(exc).__name__)
            return True
        return status != 403


def webview2_version(read: Callable[[str, str], str | None] | None = None) -> str | None:
    """The version of the WebView2 runtime, or None when it is not there.
    *read* takes a hive name and a key path and returns the value ``pv``."""
    read = read or _read_pv
    for hive, key in WEBVIEW2_KEYS:
        try:
            value = read(hive, key)
        except OSError:
            continue
        if value and value.strip() and value.strip() != "0.0.0.0":
            return value.strip()
    return None


def _read_pv(hive: str, key: str) -> str | None:  # pragma: no cover - Windows only
    import winreg

    root = winreg.HKEY_LOCAL_MACHINE if hive == "HKLM" else winreg.HKEY_CURRENT_USER
    with winreg.OpenKey(root, key) as handle:
        value, _kind = winreg.QueryValueEx(handle, "pv")
    return str(value)


def run_window_tray(
    status_path: Path, launch: Any, open_url: str | None = None
) -> int:  # pragma: no cover - Windows only
    """The tray program with its window. It runs until the person picks Quit.
    A second copy exits at once (the mutex of ``tray.app``). *open_url* is the
    address that the installer made, shown at start."""
    import threading
    import webbrowser

    import pystray
    import webview

    from tally_bridge.tray.app import (
        Tray,
        _image,
        _is_local,
        release_mutex,
        request_setup_key,
        take_mutex,
        title,
    )

    first = open_url if open_url is not None and _is_local(open_url) else None
    mutex = take_mutex()
    if mutex is None:
        # Another copy runs in this sign-in session. The installer kills every
        # copy first, so this is rare. Its address must still open somewhere.
        if first is not None:
            webbrowser.open(first)
        return 0
    # CONN-7h: the setup pipe first, then the consent prompt.
    make_url = PipeFirstUrl(launch, pipe=request_setup_key)

    # A hidden window still fires "shown" once (pywebview shows and hides it at
    # start), so a later load_url or show from the tray thread does not wait.
    x, y, width, height = place(work_area())
    window = webview.create_window(
        connector_name(),
        url=first,
        html=None if first else "",
        x=x,
        y=y,
        width=width,
        height=height,
        min_size=MIN_SIZE,
        hidden=first is None,
        # The pairing code and the error text may need a copy.
        text_select=True,
    )
    setup = SetupWindow(window, make_url, fresh=make_url.fresh)
    setup.url = first
    window.events.closing += setup.closing
    tray = Tray(status_path, setup.open)
    stop = threading.Event()

    def quit_all(icon: Any) -> None:
        stop.set()
        icon.stop()
        setup.quit()

    icon = pystray.Icon(
        "tally_bridge",
        _image(tray.state),
        title(tray.state, tray.closed),
        menu=pystray.Menu(
            pystray.MenuItem("Open", lambda *_: tray.click(), default=True),
            pystray.MenuItem("Quit", lambda icon, *_: quit_all(icon)),
        ),
    )

    def poll() -> None:
        while not stop.wait(2.0):
            state = tray.tick()
            if state is not None:
                icon.icon = _image(state)
                icon.title = title(state, tray.closed)

    icon.run_detached()
    threading.Thread(target=poll, daemon=True).start()
    try:
        webview.start(gui="edgechromium", private_mode=True)
    finally:
        stop.set()
        icon.stop()
        release_mutex(mutex)
    return 0


__all__ = ["PipeFirstUrl", "SetupWindow", "probe_status", "run_window_tray", "webview2_version"]

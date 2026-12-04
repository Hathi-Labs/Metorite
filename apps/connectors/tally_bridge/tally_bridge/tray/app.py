"""The tray icon itself (TLY-3). It reads ``status.json`` and shows a state.

``Tray`` holds the logic and takes its parts as arguments, so a test on Linux
runs it with a fake icon. ``run_tray`` is the Windows entry: it imports
``pystray`` and ``Pillow`` there and nowhere else, so the service and the
tests never need them.

**The click.** The setup page refuses a request with no setup key, and the
guard stays as it is. So a click makes a new key through the command that the
installer uses (``setup-link --url-file``), and opens the address that it
wrote, as the person who signed in. Making a new key replaces the old one, and
that needs write access to the secret store: the installer gives it to the
signed-in user, which is a later, Windows-only step.
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import webbrowser
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from tally_bridge.brand import product_name
from tally_bridge.tray.status import (
    CONNECTED,
    NOT_CONNECTED,
    STATES,
    TALLY_CLOSED,
    read_status,
    state_of,
)

log = logging.getLogger("tally_bridge.tray")

POLL_S = 2.0
LABELS = {
    CONNECTED: "Connected",
    TALLY_CLOSED: "TallyPrime is closed",
    NOT_CONNECTED: "Not connected",
}
#: Green, amber, grey. A state never rests on colour alone: the title names it.
COLOURS = {CONNECTED: (46, 160, 67), TALLY_CLOSED: (219, 160, 0), NOT_CONNECTED: (130, 130, 130)}
SETUP_TIMEOUT_S = 30

OpenSetup = Callable[[], str | None]


#: The child gets these names only, never the whole environment. The program
#: imports nothing of the monorepo, so it keeps its own list (the rule of
#: ``test_child_env_seam.py``). ``PROGRAMDATA`` is where ``setup-link`` finds
#: its stores.
CHILD_ENV_NAMES = (
    "SYSTEMROOT",
    "WINDIR",
    "PATH",
    "PATHEXT",
    "COMSPEC",
    "TEMP",
    "TMP",
    "PROGRAMDATA",
)


def child_env() -> dict[str, str]:
    upper = {k.upper(): v for k, v in os.environ.items()}
    return {name: upper[name] for name in CHILD_ENV_NAMES if name in upper}


def title(state: str) -> str:
    return f"{product_name()}: {LABELS[state]}"


def open_setup_page(
    command: Sequence[str],
    run: Callable[..., Any] | None = None,
    open_url: Callable[[str], object] = webbrowser.open,
    folder: str | None = None,
) -> str | None:
    """Make a new setup address and open it. Returns None, or one plain
    sentence when it failed. *command* is the ``setup-link`` command up to
    ``--url-file``: this function adds the file name."""
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        url_file = Path(tmp) / "setup-url.txt"
        argv = [*command, str(url_file)]
        try:
            if run is not None:  # a test passes its own
                done = run(argv, capture_output=True, timeout=SETUP_TIMEOUT_S, check=False)
            else:
                done = subprocess.run(
                    argv,
                    capture_output=True,
                    timeout=SETUP_TIMEOUT_S,
                    check=False,
                    env=child_env(),
                )
        except (OSError, subprocess.TimeoutExpired):
            return "The setup page did not start. Try again in a minute."
        if done.returncode != 0:
            return "The setup page did not start. Ask your administrator for help."
        try:
            url = url_file.read_text(encoding="utf-8").strip()
        except OSError:
            return "The setup page did not start. Try again in a minute."
    if not _is_local(url):
        return "The setup page did not start. Ask your administrator for help."
    open_url(url)
    return None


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
        self._first = True

    def tick(self) -> str | None:
        state = state_of(read_status(self._path), self._now())
        assert state in STATES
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
    status_path: Path, setup_command: Sequence[str]
) -> int:  # pragma: no cover - Windows only
    """The tray program. It runs until the person picks Quit."""
    import threading

    import pystray

    tray = Tray(status_path, lambda: open_setup_page(setup_command))
    stop = threading.Event()
    icon = pystray.Icon(
        "tally_bridge",
        _image(tray.state),
        title(tray.state),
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
                icon.title = title(state)

    threading.Thread(target=poll, daemon=True).start()
    icon.run()
    return 0


def default_status_path() -> Path:  # pragma: no cover - Windows only
    from tally_bridge.tray.status import STATUS_FILE
    from tally_bridge.windows.stores import data_dir

    return data_dir() / STATUS_FILE


__all__ = ["Tray", "open_setup_page", "run_tray", "title"]

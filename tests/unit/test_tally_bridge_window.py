"""CONN-7g (task 5757): the window of the connector hosts the existing setup
page. These tests run the logic on Linux with a fake window. The Windows CI
job opens the real window."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[2] / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(BRIDGE))

from tally_bridge import __main__ as m  # noqa: E402
from tally_bridge.tray import window as w  # noqa: E402

URL = "http://127.0.0.1:8765/setup?k=abc"


class FakeWindow:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def load_url(self, url: str) -> None:
        self.calls.append(("load", url))

    def show(self) -> None:
        self.calls.append(("show",))

    def hide(self) -> None:
        self.calls.append(("hide",))

    def restore(self) -> None:
        self.calls.append(("restore",))

    def destroy(self) -> None:
        self.calls.append(("destroy",))


def test_the_first_open_makes_an_address_and_shows_it():
    fake, made = FakeWindow(), []
    setup = w.SetupWindow(fake, lambda: made.append(1) or (URL, None))
    assert setup.open() is None
    assert made == [1]
    assert fake.calls == [("load", URL), ("show",), ("restore",)]


def test_a_second_open_shows_the_page_and_asks_for_no_new_key():
    """A new key means a new consent prompt and a page reload. The page that
    is there still holds a good key, so Open only shows it."""
    fake, made = FakeWindow(), []
    setup = w.SetupWindow(fake, lambda: made.append(1) or (URL, None))
    setup.open()
    fake.calls.clear()
    assert setup.open() is None
    assert made == [1]
    assert fake.calls == [("show",), ("restore",)]


def test_a_failed_open_shows_nothing_and_returns_the_sentence():
    fake = FakeWindow()
    setup = w.SetupWindow(fake, lambda: (None, "The setup page did not start."))
    assert setup.open() == "The setup page did not start."
    assert fake.calls == [] and setup.url is None
    # The next Open tries again.
    setup._make_url = lambda: (URL, None)
    assert setup.open() is None and setup.url == URL


def test_the_installer_address_shows_at_start_with_no_new_key():
    fake, made = FakeWindow(), []
    setup = w.SetupWindow(fake, lambda: made.append(1) or (URL, None))
    setup.show_url(URL)
    setup.open()
    assert made == []


def test_close_hides_the_window_and_keeps_the_program():
    fake = FakeWindow()
    setup = w.SetupWindow(fake, lambda: (URL, None))
    assert setup.closing() is False
    assert fake.calls == [("hide",)]


def test_quit_closes_the_window_for_real():
    fake = FakeWindow()
    setup = w.SetupWindow(fake, lambda: (URL, None))
    setup.quit()
    assert fake.calls == [("destroy",)]
    assert setup.closing() is True


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({}, None),
        ({"HKLM": "0.0.0.0"}, None),
        ({"HKLM": " "}, None),
        ({"HKLM": "131.0.2903.70"}, "131.0.2903.70"),
        ({"HKCU": "130.0.1.0"}, "130.0.1.0"),
    ],
)
def test_webview2_version_reads_the_registry(values, expected):
    def read(hive: str, key: str) -> str | None:
        assert w.WEBVIEW2_CLIENT in key
        if hive not in values:
            raise OSError("no key")
        return values[hive]

    assert w.webview2_version(read) == expected


def test_the_tray_command_takes_the_installer_address(monkeypatch):
    seen = {}
    monkeypatch.setattr(m, "_tray", lambda args: seen.update(url=args.open_url) or 0)
    assert m.main(["tray", "--open-url", URL]) == 0
    assert seen["url"] == URL


def test_the_window_gets_no_python_bridge():
    """The page must do nothing in the window that it cannot do in a browser."""
    text = (BRIDGE / "tally_bridge" / "tray" / "window.py").read_text(encoding="utf-8")
    assert "js_api" not in text.split('"""', 2)[2]
    assert 'gui="edgechromium"' in text


def test_the_window_library_installs_on_windows_only_and_the_build_has_it():
    text = (BRIDGE / "pyproject.toml").read_text(encoding="utf-8")
    assert "pywebview>=" in text and "sys_platform == 'win32'\"" in text
    assert 'name = "pywebview"' in (BRIDGE / "uv.lock").read_text(encoding="utf-8")
    spec = (BRIDGE / "installer" / "tally_bridge.spec").read_text(encoding="utf-8")
    assert "webview.platforms.edgechromium" in spec


@pytest.mark.parametrize(
    ("work", "expected"),
    [
        # Full HD with a 40 px taskbar: the full size, centred.
        ((0, 0, 1920, 1040), (680, 160, 560, 720)),
        # The CI runner and a small laptop: shorter, and inside the screen.
        ((0, 0, 1024, 728), (232, 16, 560, 696)),
        ((0, 0, 1366, 728), (403, 16, 560, 696)),
        # A taskbar at the top moves the work area down.
        ((0, 40, 1366, 768), (403, 56, 560, 696)),
        # Never under the minimum size.
        ((0, 0, 400, 500), (0, 0, 440, 560)),
        # Windows did not say: it places the window itself.
        (None, (None, None, 560, 720)),
    ],
)
def test_the_window_fits_the_work_area(work, expected):
    assert w.place(work) == expected

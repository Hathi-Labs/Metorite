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


# --- CONN-7h: the setup pipe first, then the consent prompt ----------------------------

PIPE_URL = "http://127.0.0.1:8765/setup?k=" + "p" * 43
UAC_URL = "http://127.0.0.1:8765/setup?k=uac"


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _uac(calls: list, url: str = UAC_URL):
    """A fake consent-prompt launch: it writes the address file, as
    ``setup-link --url-file`` does."""

    def launch(url_file):
        calls.append(url_file)
        Path(url_file).write_text(url, encoding="utf-8")
        return 0

    return launch


def _pipe_bytes(raw: bytes):
    from tally_bridge.tray import app

    return lambda: app.request_setup_key(opener=lambda *_: raw)


def _pipe_fails(error: BaseException):
    from tally_bridge.tray import app

    def opener(*_):
        raise error

    return lambda: app.request_setup_key(opener=opener)


def test_a_pipe_key_opens_the_window_with_no_consent_prompt(caplog):
    fake, launches = FakeWindow(), []
    maker = w.PipeFirstUrl(_uac(launches), pipe=_pipe_bytes(PIPE_URL.encode() + b"\n"))
    setup = w.SetupWindow(fake, maker, fresh=maker.fresh)
    with caplog.at_level("DEBUG"):
        assert setup.open() is None
    assert launches == []
    assert fake.calls == [("load", PIPE_URL), ("show",), ("restore",)]
    assert "p" * 43 not in caplog.text


@pytest.mark.parametrize(
    "pipe",
    [
        _pipe_fails(FileNotFoundError(2, "no pipe")),  # no service
        _pipe_fails(PermissionError(5, "denied")),  # refused
        _pipe_fails(TimeoutError()),
        _pipe_bytes(b""),  # the server refused: no answer
    ],
)
def test_a_pipe_failure_falls_back_to_the_consent_prompt(pipe):
    fake, launches = FakeWindow(), []
    maker = w.PipeFirstUrl(_uac(launches), pipe=pipe)
    setup = w.SetupWindow(fake, maker, fresh=maker.fresh)
    assert setup.open() is None
    assert len(launches) == 1
    assert fake.calls == [("load", UAC_URL), ("show",), ("restore",)]


@pytest.mark.parametrize(
    "pipe",
    [
        _pipe_bytes(b"http://evil.example/setup?k=" + b"a" * 43),
        _pipe_bytes(b"http://127.0.0.1:8765/setup?k=" + b"a" * 43 + b"&next=http://evil.example"),
        lambda: "http://evil.example/setup?k=x",  # a pipe callable with no check of its own
        lambda: "javascript:alert(1)",
    ],
)
def test_a_foreign_address_from_the_pipe_is_never_loaded(pipe):
    fake, launches = FakeWindow(), []
    maker = w.PipeFirstUrl(_uac(launches), pipe=pipe)
    setup = w.SetupWindow(fake, maker, fresh=maker.fresh)
    assert setup.open() is None
    loaded = [c[1] for c in fake.calls if c[0] == "load"]
    assert loaded == [UAC_URL] and len(launches) == 1


def test_a_foreign_address_with_a_failed_prompt_loads_nothing():
    fake = FakeWindow()

    def refused(_url_file):
        raise OSError("the person said no")

    maker = w.PipeFirstUrl(refused, pipe=lambda: "http://evil.example/setup?k=x")
    setup = w.SetupWindow(fake, maker, fresh=maker.fresh)
    assert setup.open() is not None
    assert fake.calls == [] and setup.url is None


def test_open_makes_a_new_address_when_the_pipe_key_ends_soon():
    fake, launches, clock = FakeWindow(), [], Clock()
    second = "http://127.0.0.1:8765/setup?k=" + "q" * 43
    answers = iter([PIPE_URL, second])
    maker = w.PipeFirstUrl(_uac(launches), pipe=lambda: next(answers), clock=clock)
    setup = w.SetupWindow(fake, maker, fresh=maker.fresh)
    assert setup.open() is None and setup.url == PIPE_URL
    clock.now += 60
    fake.calls.clear()
    assert setup.open() is None
    assert fake.calls == [("show",), ("restore",)]  # still fresh: the same page
    clock.now += 900 - 60 - w.KEY_MARGIN_S
    assert setup.open() is None
    assert setup.url == second and launches == []


def test_a_page_from_the_consent_prompt_stays_and_asks_no_new_prompt():
    fake, launches, clock = FakeWindow(), [], Clock()
    maker = w.PipeFirstUrl(_uac(launches), pipe=lambda: None, clock=clock)
    setup = w.SetupWindow(fake, maker, fresh=maker.fresh)
    setup.open()
    clock.now += 10_000
    setup.open()
    assert len(launches) == 1  # the stored secret does not end


def test_the_window_tray_asks_the_pipe_first():
    text = (BRIDGE / "tally_bridge" / "tray" / "window.py").read_text(encoding="utf-8")
    body = text.split("def run_window_tray(", 1)[1]
    assert "PipeFirstUrl(launch, pipe=request_setup_key)" in body
    assert "SetupWindow(window, make_url, fresh=make_url.fresh)" in body

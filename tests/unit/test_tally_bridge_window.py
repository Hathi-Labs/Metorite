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


# --- CONN-7h: the probe of a pipe key on Open --------------------------------------------


class Probe:
    """A fake probe: it answers *status* and records each address."""

    def __init__(self, status=200) -> None:
        self.status = status
        self.asked: list[str] = []

    def __call__(self, url: str):
        self.asked.append(url)
        if isinstance(self.status, BaseException):
            raise self.status
        return self.status


def _pipe_window(probe: Probe, clock: Clock, launches: list):
    answers = iter(["http://127.0.0.1:8765/setup?k=" + c * 43 for c in "abcdef"])
    mints: list[str] = []

    def pipe():
        mints.append(next(answers))
        return mints[-1]

    maker = w.PipeFirstUrl(_uac(launches), pipe=pipe, clock=clock, probe=probe)
    fake = FakeWindow()
    return w.SetupWindow(fake, maker, fresh=maker.fresh), fake, mints


def test_a_key_that_died_early_gives_a_new_address_on_open(caplog):
    probe, clock, launches = Probe(403), Clock(), []
    setup, fake, mints = _pipe_window(probe, clock, launches)
    with caplog.at_level("DEBUG"):
        setup.open()
        clock.now += 30
        fake.calls.clear()
        assert setup.open() is None
    assert len(mints) == 2 and setup.url == mints[1] and launches == []
    assert fake.calls == [("load", mints[1]), ("show",), ("restore",)]
    assert probe.asked == [mints[0]]
    for url in mints:
        assert url.split("k=")[1] not in caplog.text


def test_a_live_key_shows_the_page_and_mints_nothing():
    probe, clock, launches = Probe(200), Clock(), []
    setup, fake, mints = _pipe_window(probe, clock, launches)
    setup.open()
    clock.now += 30
    fake.calls.clear()
    assert setup.open() is None
    assert len(mints) == 1 and fake.calls == [("show",), ("restore",)]


@pytest.mark.parametrize("answer", [None, 500, 302, TimeoutError(), OSError("no route")])
def test_a_probe_with_no_clear_answer_keeps_the_page(answer):
    probe, clock, launches = Probe(answer), Clock(), []
    setup, fake, mints = _pipe_window(probe, clock, launches)
    setup.open()
    clock.now += 30
    fake.calls.clear()
    assert setup.open() is None
    assert len(mints) == 1 and launches == [] and fake.calls == [("show",), ("restore",)]


def test_after_840_seconds_open_makes_a_new_address_with_no_probe():
    probe, clock, launches = Probe(200), Clock(), []
    setup, _fake, mints = _pipe_window(probe, clock, launches)
    setup.open()
    clock.now += 900 - w.KEY_MARGIN_S
    setup.open()
    assert len(mints) == 2 and probe.asked == []


def test_a_page_with_the_stored_secret_is_never_probed():
    probe, clock, launches = Probe(403), Clock(), []
    maker = w.PipeFirstUrl(_uac(launches), pipe=lambda: None, clock=clock, probe=probe)
    setup = w.SetupWindow(FakeWindow(), maker, fresh=maker.fresh)
    setup.open()  # the consent prompt: the stored secret
    clock.now += 30
    setup.open()
    assert probe.asked == [] and len(launches) == 1
    # The installer's address at start holds the stored secret too.
    setup2 = w.SetupWindow(FakeWindow(), maker, fresh=maker.fresh)
    maker.pipe_made_at = None
    setup2.show_url(UAC_URL)
    setup2.open()
    assert probe.asked == []


class _Recorder:
    """A local HTTP server that records each request and answers *status*."""

    def __init__(self, status: int, location: str = "") -> None:
        import http.server
        import threading

        seen = self.seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, dict(self.headers)))
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.mark.parametrize("status", [403, 200])
def test_the_probe_sends_the_key_only_in_the_header_to_127_0_0_1(status, monkeypatch, caplog):
    # A proxy in the environment must not take the probe.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    key = "z" * 43
    server = _Recorder(status)
    try:
        with caplog.at_level("DEBUG"):
            got = w.probe_status(f"http://127.0.0.1:{server.port}/setup?k={key}")
    finally:
        server.close()
    assert got == status
    ((path, headers),) = server.seen
    assert path == w.PROBE_PATH and key not in path
    assert headers["X-Setup-Key"] == key
    assert headers["Host"] == f"127.0.0.1:{server.port}"
    assert "Origin" not in headers
    assert key not in caplog.text


def test_the_probe_follows_no_redirect():
    server = _Recorder(302, location="http://127.0.0.1:9/elsewhere")
    try:
        assert w.probe_status(f"http://127.0.0.1:{server.port}/setup?k=" + "z" * 43) == 302
    finally:
        server.close()
    assert len(server.seen) == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://evil.example/setup?k=" + "z" * 43,
        "http://localhost:8765/setup?k=" + "z" * 43,
        "https://127.0.0.1:8765/setup?k=" + "z" * 43,
        "http://127.0.0.1:8765/setup",
        "http://127.0.0.1:8765/setup?k=a&k=b",
    ],
)
def test_the_probe_asks_nothing_for_a_foreign_or_keyless_address(url, monkeypatch):
    import urllib.request

    def no_network(*_a, **_k):  # pragma: no cover - the test fails if it runs
        raise AssertionError("the probe opened a connection")

    monkeypatch.setattr(urllib.request, "build_opener", no_network)
    assert w.probe_status(url) is None


def test_the_probe_of_a_closed_port_answers_none_and_logs_the_class_only(caplog):
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    key = "z" * 43
    with caplog.at_level("INFO"):
        assert w.probe_status(f"http://127.0.0.1:{port}/setup?k={key}", timeout_s=1.0) is None
    assert key not in caplog.text and "URLError" in caplog.text


def test_the_probe_route_answers_403_for_an_ended_pipe_key_and_200_for_a_live_one():
    from starlette.testclient import TestClient
    from tally_bridge.reader.client import TallyDown
    from tally_bridge.secret_store import MemorySecretStore
    from tally_bridge.settings import Settings
    from tally_bridge.transport import build_address_app
    from tally_bridge.windows.setup_pipe import KeyIssuer

    class Reader:
        async def is_up(self):
            return False

        async def post(self, envelope):  # pragma: no cover - the route never asks
            raise TallyDown("closed")

    clock = Clock()
    issuer = KeyIssuer(clock=clock)
    key = issuer.mint()
    app = build_address_app(
        Settings(), MemorySecretStore(None), Reader(), setup_key_check=issuer.matches
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        live = c.get(w.PROBE_PATH, headers={w.PROBE_KEY_HEADER: key})
        issuer.mint()  # another Open: this key is revoked
        dead = c.get(w.PROBE_PATH, headers={w.PROBE_KEY_HEADER: key})
    assert live.status_code == 200 and dead.status_code == 403

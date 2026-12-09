"""TLY-3: the tray icon. The state rule, the status file, the click, and the
service loop that writes the file. The icon window itself is Windows only."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parents[2] / "apps" / "connectors" / "tally_bridge")
)

from tally_bridge.tray import app as tray_app
from tally_bridge.tray import status as st

NOW = datetime(2026, 12, 4, 21, 30, tzinfo=UTC)


def snap(up=True, link="linked", age=0):
    return st.snapshot(up, link, NOW - timedelta(seconds=age))


@pytest.mark.parametrize(
    ("status", "want"),
    [
        (snap(True, "linked"), st.CONNECTED),
        (snap(True, "off"), st.CONNECTED),
        (snap(False, "linked"), st.TALLY_CLOSED),
        (snap(False, "off"), st.TALLY_CLOSED),
        (snap(True, "not_linked"), st.NOT_CONNECTED),
        (snap(True, "waiting_approval"), st.NOT_CONNECTED),
        (snap(True, "waiting_confirm"), st.NOT_CONNECTED),
        (snap(True, "disconnected"), st.NOT_CONNECTED),
        (snap(False, "not_linked"), st.NOT_CONNECTED),
        (snap(True, "linked", age=60), st.NOT_CONNECTED),
        (snap(True, "linked", age=-60), st.NOT_CONNECTED),
        (None, st.NOT_CONNECTED),
        ({}, st.NOT_CONNECTED),
        ({"v": 2}, st.NOT_CONNECTED),
        ({"v": 1, "at": "no", "tally_up": True, "link": "linked"}, st.NOT_CONNECTED),
        (
            {"v": 1, "at": "2026-12-04T21:30:00", "tally_up": True, "link": "linked"},
            st.NOT_CONNECTED,
        ),
        ({**snap(), "tally_up": "yes"}, st.TALLY_CLOSED),
    ],
)
def test_state_of(status, want):
    assert st.state_of(status, NOW) == want


def test_snapshot_holds_no_secret_or_name():
    assert set(snap()) == {"v", "at", "tally_up", "link"}


def test_write_and_read_roundtrip(tmp_path):
    path = tmp_path / "d" / st.STATUS_FILE
    st.write_status(path, snap())
    assert st.read_status(path) == snap()
    assert not list(path.parent.glob("*.tmp"))
    path.write_text("{broken", encoding="utf-8")
    assert st.read_status(path) is None
    path.write_text("[1]", encoding="utf-8")
    assert st.read_status(path) is None
    assert st.read_status(tmp_path / "none.json") is None


def test_status_loop_writes_and_deletes_at_stop(tmp_path):
    path = tmp_path / st.STATUS_FILE
    seen = []

    async def up():
        return True

    async def go():
        stop = asyncio.Event()
        task = asyncio.create_task(st.status_loop(path, up, lambda: "linked", stop, every_s=0.01))
        for _ in range(100):
            await asyncio.sleep(0.01)
            if path.exists():
                seen.append(json.loads(path.read_text(encoding="utf-8")))
                break
        stop.set()
        await task

    asyncio.run(go())
    assert seen and seen[0]["tally_up"] is True and seen[0]["link"] == "linked"
    assert not path.exists()  # a stopped service reads as Not connected


def test_status_loop_survives_a_failing_probe_and_write(tmp_path, monkeypatch):
    path = tmp_path / st.STATUS_FILE
    calls = {"n": 0}

    async def up():
        calls["n"] += 1
        raise RuntimeError("tally")

    async def go():
        stop = asyncio.Event()
        task = asyncio.create_task(st.status_loop(path, up, lambda: "off", stop, every_s=0.01))
        await asyncio.sleep(0.1)
        stop.set()
        await task

    asyncio.run(go())
    assert calls["n"] >= 2  # it kept going

    def boom(*_a):
        raise OSError("disk")

    monkeypatch.setattr(st, "write_status", boom)

    async def go2():
        stop = asyncio.Event()
        task = asyncio.create_task(
            st.status_loop(path, lambda: asyncio.sleep(0, True), lambda: "off", stop, every_s=0.01)
        )
        await asyncio.sleep(0.05)
        stop.set()
        await task

    asyncio.run(go2())


def test_tray_tick_reports_changes_only(tmp_path):
    path = tmp_path / st.STATUS_FILE
    clock = {"t": NOW}
    tray = tray_app.Tray(path, lambda: None, now=lambda: clock["t"])
    assert tray.tick() == st.NOT_CONNECTED  # the first tick always reports
    assert tray.tick() is None
    st.write_status(path, st.snapshot(True, "linked", NOW))
    assert tray.tick() == st.CONNECTED
    assert tray.tick() is None
    st.write_status(path, st.snapshot(False, "linked", NOW))
    assert tray.tick() == st.TALLY_CLOSED
    clock["t"] = NOW + timedelta(seconds=40)  # the service went quiet
    assert tray.tick() == st.NOT_CONNECTED


def test_titles_name_the_state():
    assert {tray_app.title(s).split(": ")[1] for s in st.STATES} == {
        "Connected",
        "TallyPrime is closed",
        "Not connected",
    }


def test_the_status_file_may_carry_the_kind_and_no_more(tmp_path):
    """CONN-2: ``kind`` joins the file only when the service names it. The
    state rule does not read it."""
    with_kind = st.snapshot(False, "linked", NOW, kind="tally")
    assert set(with_kind) == {"v", "at", "tally_up", "link", "kind"}
    assert st.state_of(with_kind, NOW) == st.TALLY_CLOSED

    async def go():
        stop = asyncio.Event()
        path = tmp_path / st.STATUS_FILE

        async def up():
            stop.set()
            return False

        await st.status_loop(path, up, lambda: "off", stop, every_s=0.01, kind="tally")
        return path

    path = asyncio.run(go())
    assert not path.exists()  # deleted at the stop, as before


@pytest.mark.parametrize(
    ("kind", "words"),
    [
        ("tally", "TallyPrime is closed"),
        ("business-central", "Business Central does not answer"),  # BC-OP-4b
        (None, "TallyPrime is closed"),
        ("no-such-kind", "TallyPrime is closed"),
        ("", "No connector kind is chosen"),  # UNSET: not chosen yet
    ],
)
def test_the_closed_title_follows_the_plugin(tmp_path, kind, words):
    path = tmp_path / st.STATUS_FILE
    tray = tray_app.Tray(path, lambda: None, now=lambda: NOW)
    st.write_status(path, st.snapshot(False, "linked", NOW, kind=kind))
    assert tray.tick() == st.TALLY_CLOSED
    assert tray.closed == words
    assert tray_app.title(tray.state, tray.closed).split(": ")[1] == words


def test_the_closed_title_takes_the_words_of_a_plugin(monkeypatch):
    from tally_bridge.plugins import catalog

    other = catalog.Plugin("other", "Other", frozenset({catalog.WINDOWS}), "Other does not answer")
    monkeypatch.setitem(catalog._BY_KIND, "other", other)
    assert st.closed_words({"kind": "other"}) == "Other does not answer"
    assert tray_app.title(st.TALLY_CLOSED, st.closed_words({"kind": "other"})).endswith(
        ": Other does not answer"
    )
    # The other states keep their words.
    assert tray_app.title(st.CONNECTED, "Other does not answer").endswith(": Connected")


def _launch_writing(url, code=0):
    def launch(url_file):
        Path(url_file).write_text(url, encoding="utf-8")
        return code

    return launch


def test_click_opens_the_new_setup_address(tmp_path):
    opened = []
    note = tray_app.open_setup_page(
        _launch_writing("http://127.0.0.1:8765/setup?k=abc\n"),
        open_url=opened.append,
        folder=str(tmp_path),
    )
    assert note is None and opened == ["http://127.0.0.1:8765/setup?k=abc"]
    assert not list(tmp_path.iterdir())  # the address file is gone


def test_click_refuses_a_foreign_address(tmp_path):
    opened = []
    note = tray_app.open_setup_page(
        _launch_writing("http://evil.example/setup?k=abc"),
        open_url=opened.append,
        folder=str(tmp_path),
    )
    assert note == tray_app.SETUP_FAILED and not opened


def test_click_failure_gives_a_plain_sentence(tmp_path):
    opened = []
    got = tray_app.open_setup_page(
        _launch_writing("x", code=1), open_url=opened.append, folder=str(tmp_path)
    )
    assert got == tray_app.SETUP_FAILED

    def refused(_f):
        raise OSError("the person said no")

    def slow(_f):
        raise TimeoutError

    for launch in (refused, slow):
        assert tray_app.open_setup_page(launch, open_url=opened.append, folder=str(tmp_path)) == (
            tray_app.SETUP_RETRY
        )
    assert not opened


def test_a_launch_that_writes_no_file_is_a_failure(tmp_path):
    opened = []
    got = tray_app.open_setup_page(lambda _f: 0, open_url=opened.append, folder=str(tmp_path))
    assert got == tray_app.SETUP_RETRY and not opened


def test_setup_link_params_quote_the_path():
    params = tray_app.setup_link_params(Path("C:/Users/A B/AppData/Local/Temp/x/setup-url.txt"))
    assert params.startswith("setup-link --windows --url-file ")
    assert params.count('"') == 2 and params.endswith('setup-url.txt"')


def test_tray_click_keeps_the_note(tmp_path):
    tray = tray_app.Tray(tmp_path / "s.json", lambda: "It failed.")
    assert tray.click() == "It failed." and tray.note == "It failed."


def test_service_does_not_import_the_icon_libraries():
    import tally_bridge.tray.app as a
    import tally_bridge.tray.status as s

    for mod in (a, s):
        for line in Path(mod.__file__).read_text(encoding="utf-8").splitlines():
            if line.startswith(("import ", "from ")):  # top level only
                assert "pystray" not in line and "PIL" not in line


def test_serve_loop_runs_the_status_task(tmp_path):
    from tally_bridge import __main__ as m

    ran = []

    class Server:
        async def serve(self):
            await asyncio.sleep(0.05)

    async def status(stop):
        ran.append("start")
        await stop.wait()
        ran.append("stop")

    asyncio.run(m._serve_with_copy(Server(), None, None, None, None, None, None, status))
    assert ran == ["start", "stop"]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:80@evil.com/",
        "http://127.0.0.1:8765.evil.com/setup",
        "https://127.0.0.1:8765/setup",
        "http://127.0.0.1/setup",
        "http://user:pw@127.0.0.1:8765/setup",
    ],
)
def test_click_refuses_tricky_addresses(tmp_path, url):
    opened = []
    note = tray_app.open_setup_page(
        _launch_writing(url), open_url=opened.append, folder=str(tmp_path)
    )
    assert note and not opened


def test_a_slow_probe_counts_as_closed_and_the_file_stays_fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "PROBE_S", 0.02)
    path = tmp_path / st.STATUS_FILE

    async def slow():
        await asyncio.sleep(5)
        return True

    async def go():
        stop = asyncio.Event()
        task = asyncio.create_task(st.status_loop(path, slow, lambda: "linked", stop, every_s=0.01))
        for _ in range(100):
            await asyncio.sleep(0.01)
            if path.exists():
                break
        got = st.read_status(path)
        stop.set()
        await task
        return got

    got = asyncio.run(go())
    assert got["tally_up"] is False


def test_the_ten_second_line():
    assert st.FRESH_S + tray_app.POLL_S <= 10
    assert st.WRITE_EVERY_S + st.PROBE_S + tray_app.POLL_S <= 10


# --- CONN-3c: the macOS menu-bar icon ------------------------------------------------


class FakeIcon:
    def __init__(self):
        self.icon = None
        self.title = None
        self.notices = []

    def notify(self, message, title=None):
        self.notices.append(message)


def _tray_on(tmp_path, status, opener=None):
    path = tmp_path / st.STATUS_FILE
    path.write_text(json.dumps(status), encoding="utf-8")
    return tray_app.Tray(path, opener or (lambda: None), now=lambda: NOW)


@pytest.mark.parametrize(
    ("status", "state"),
    [
        (snap(True, "linked"), st.CONNECTED),
        (snap(False, "linked"), st.TALLY_CLOSED),
        (snap(True, "not_linked"), st.NOT_CONNECTED),
    ],
)
def test_each_of_the_three_states_shows_on_the_icon(tmp_path, status, state):
    tray = _tray_on(tmp_path, status)
    icon = FakeIcon()
    assert tray_app.refresh_icon(tray, icon, lambda s: ("image", s)) is True
    assert icon.icon == ("image", state)
    assert icon.title == tray_app.title(state, tray.closed)
    assert tray_app.refresh_icon(tray, icon, lambda s: None) is False  # no change


def test_a_macos_click_runs_setup_link_with_no_elevation_and_opens_the_url(tmp_path):
    calls = []

    def runner(argv, wait):
        calls.append((list(argv), wait))
        Path(argv[-1]).write_text("http://127.0.0.1:8765/setup?k=abc\n", encoding="utf-8")
        return 0

    launch = tray_app.macos_launch("/Apps/c", True, runner)
    opened = []
    tray = _tray_on(
        tmp_path,
        snap(),
        lambda: tray_app.open_setup_page(launch, open_url=opened.append, folder=str(tmp_path)),
    )
    assert tray_app.click_icon(tray, FakeIcon()) is None
    [(argv, wait)] = calls
    assert argv[:4] == ["/Apps/c", "setup-link", "--macos", "--url-file"]
    assert wait == tray_app.SETUP_TIMEOUT_S
    text = " ".join(argv).lower()
    for word in ("runas", "sudo", "osascript", "administrator"):
        assert word not in text
    assert opened == ["http://127.0.0.1:8765/setup?k=abc"]


def test_a_dev_macos_launch_starts_the_package_through_python():
    seen = []
    launch = tray_app.macos_launch("/py", False, lambda argv, wait: seen.append(argv) or 0)
    launch(Path("/t/u.txt"))
    assert seen == [
        ["/py", "-m", "tally_bridge", "setup-link", "--macos", "--url-file", str(Path("/t/u.txt"))]
    ]


@pytest.mark.parametrize("fail", [3, TimeoutError("slow"), OSError("gone")])
def test_a_failed_macos_launch_shows_a_sentence_and_opens_nothing(tmp_path, fail):
    def runner(argv, wait):
        if isinstance(fail, BaseException):
            raise fail
        return fail

    launch = tray_app.macos_launch("/c", True, runner)
    opened = []
    tray = _tray_on(
        tmp_path,
        snap(),
        lambda: tray_app.open_setup_page(launch, open_url=opened.append, folder=str(tmp_path)),
    )
    icon = FakeIcon()
    note = tray_app.click_icon(tray, icon)
    assert note in (tray_app.SETUP_FAILED, tray_app.SETUP_RETRY)
    assert icon.notices == [note]
    assert opened == []


def test_the_macos_launch_passes_the_allowlist_env_only(monkeypatch):
    import subprocess

    seen = {}

    def fake(argv, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setenv("SECRET_TOKEN", "x")
    monkeypatch.setenv("HOME", "/Users/a")
    monkeypatch.setattr(subprocess, "run", fake)
    assert tray_app.macos_launch("/c", True)(Path("/t/u.txt")) == 0
    assert "SECRET_TOKEN" not in seen["env"] and seen["env"]["HOME"] == "/Users/a"
    assert seen.get("shell") in (None, False)


def test_the_background_click_returns_before_the_launch_ends(tmp_path):
    import threading

    gate, entered = threading.Event(), threading.Event()
    runs = []

    def opener():
        runs.append(1)
        entered.set()
        gate.wait(5)
        return None

    tray = _tray_on(tmp_path, snap(), opener)
    handler = tray_app.background_click(tray, FakeIcon())
    assert handler() is True  # returns while the launch still waits
    assert entered.wait(5)
    assert handler() is False  # one click at a time
    assert runs == [1]
    gate.set()
    for _ in range(200):
        if handler():
            break
        threading.Event().wait(0.01)
    else:
        raise AssertionError("a new click did not start after the first ended")
    gate.wait(5)


def test_a_second_click_does_not_start_a_second_thread(tmp_path):
    started = []

    class Starter:
        def __init__(self, target, daemon):
            self.target, self.daemon = target, daemon

        def start(self):
            started.append(self)

    handler = tray_app.background_click(_tray_on(tmp_path, snap()), FakeIcon(), Starter)
    assert handler() is True and handler() is False
    assert len(started) == 1 and started[0].daemon is True
    started[0].target()  # the worker ends and frees the slot
    assert handler() is True


def test_an_error_in_the_worker_is_logged_and_frees_the_slot(tmp_path, caplog):
    def boom():
        raise RuntimeError("broken")

    tray = _tray_on(tmp_path, snap(), boom)

    class Now:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()

    handler = tray_app.background_click(tray, FakeIcon(), Now)
    assert handler() is True
    assert "the setup click failed" in caplog.text
    assert handler() is True


def test_a_failed_notify_logs_the_sentence(tmp_path, caplog):
    class Mute(FakeIcon):
        def notify(self, message, title=None):
            raise RuntimeError("no notice")

    tray = _tray_on(tmp_path, snap(), lambda: tray_app.SETUP_FAILED)
    with caplog.at_level("WARNING", logger="tally_bridge.tray"):
        assert tray_app.click_icon(tray, Mute()) == tray_app.SETUP_FAILED
    assert tray_app.SETUP_FAILED in caplog.text


def test_only_one_menu_bar_icon_holds_the_lock(tmp_path):
    pytest.importorskip("fcntl")  # the Windows job has no fcntl
    from tally_bridge.tray.app import hold_single_copy

    first = hold_single_copy(tmp_path / "menubar.lock")
    assert first is not None
    assert hold_single_copy(tmp_path / "menubar.lock") is None
    first.close()  # the first program ended
    again = hold_single_copy(tmp_path / "menubar.lock")
    assert again is not None
    again.close()


def test_a_second_menu_bar_icon_ends_with_code_zero(tmp_path, monkeypatch):
    pytest.importorskip("fcntl")
    from tally_bridge.tray import app

    # A second copy must not reach pystray: no icon, and launchd sees success.
    monkeypatch.setitem(sys.modules, "pystray", None)
    with app.hold_single_copy(tmp_path / app.MENUBAR_LOCK):
        assert app.run_tray_macos(tmp_path / "status.json", lambda _f: 0) == 0

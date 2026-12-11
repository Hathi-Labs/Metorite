"""LCJ-2c: the setup page shows the TallyPrime path that the connector finds.

The finder takes an injected registry reader and file check, so this file runs on
Linux. One test uses the real adapter and runs on Windows only.
"""

from __future__ import annotations

import json
import ntpath
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402
from tally_bridge import tally_finder  # noqa: E402
from tally_bridge.secret_store import MemorySecretStore, new_token, token_sha256  # noqa: E402
from tally_bridge.settings import (  # noqa: E402
    FileSettingsStore,
    LiveSettings,
    Settings,
    SettingsError,
)
from tally_bridge.setup import routes  # noqa: E402
from tally_bridge.tally_finder import find_tally_exe  # noqa: E402
from tally_bridge.transport import build_address_app  # noqa: E402

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
KEY = new_token()
GOOD = r"C:\Program Files\TallyPrime\tally.exe"
ADMIN = r"D:\Apps\TallyPrime\tally.exe"


def _reader(
    place: tuple[str, str] | None, name="TallyPrime", location=r"C:\Program Files\TallyPrime"
):
    def read(hive, view):
        return [("Other App", r"C:\Other"), (name, location)] if (hive, view) == place else []

    return read


def _all_exist(path: str) -> bool:
    return True


@pytest.mark.parametrize("place", [("HKLM", "64"), ("HKLM", "32"), ("HKCU", "64")])
def test_registry_hit_in_each_hive_and_view(place):
    assert find_tally_exe(_reader(place), _all_exist, {}) == GOOD


@pytest.mark.parametrize(
    "location",
    ['C:\\Tally"X', "TallyPrime", "\\\\server\\share\\TallyPrime", "\\Program Files\\TallyPrime"],
)
def test_a_bad_path_is_skipped_never_raised(location):
    """A quote, a relative path and a network share fail the check of settings.py.
    The file check says yes for the bad path only, so the check alone rejects it."""
    bad = ntpath.join(location, "tally.exe")
    read = _reader(("HKLM", "64"), location=location)
    assert find_tally_exe(read, lambda p: p == bad, {}) == ""


def test_a_bad_registry_path_falls_through_to_the_next_candidate():
    env = {"ProgramFiles": r"E:\PF"}
    read = _reader(("HKLM", "64"), location='C:\\Tally"X')
    assert find_tally_exe(read, lambda p: p == r"E:\PF\TallyPrime\tally.exe", env) == (
        r"E:\PF\TallyPrime\tally.exe"
    )


def test_a_missing_file_is_skipped():
    assert find_tally_exe(_reader(("HKLM", "64")), lambda p: False, {}) == ""


def test_a_failing_reader_or_file_check_is_skipped():
    def boom(hive, view):
        raise OSError("no")

    def boom_file(path):
        raise PermissionError(path)

    assert find_tally_exe(boom, _all_exist, {}) == GOOD
    assert find_tally_exe(_reader(("HKLM", "64")), boom_file, {}) == ""


@pytest.mark.skipif(sys.platform == "win32", reason="the real finder reads the registry on Windows")
def test_not_windows_returns_empty():
    assert tally_finder.find_installed() == ""


@pytest.mark.skipif(sys.platform != "win32", reason="the real adapter needs Windows")
def test_real_adapter_on_windows_returns_a_string_and_does_not_raise():
    found = tally_finder.find_installed()
    assert isinstance(found, str)
    assert found == "" or found.lower().endswith("tally.exe")


class _Link:
    def state(self) -> dict:
        return {"mode": "not_linked"}


class _Reader:
    async def is_up(self) -> bool:
        return False

    async def post(self, envelope):  # pragma: no cover
        raise AssertionError


def _client(tmp_path, settings: Settings) -> TestClient:
    path = tmp_path / "settings.json"
    store = FileSettingsStore(path)
    if settings != Settings():
        store.save(settings)
    live = LiveSettings(store.load() if path.exists() else Settings())
    secrets = MemorySecretStore(None, token_sha256(KEY))
    app = build_address_app(live, secrets, _Reader(), store, link=_Link())
    return TestClient(app, base_url=BASE)


def _state(c) -> dict:
    return c.get("/setup/api/state", headers={"X-Setup-Key": KEY}).json()


def test_the_administrator_value_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: GOOD)
    with _client(tmp_path, Settings(tally_exe=ADMIN)) as c:
        assert _state(c)["machine"]["tally_exe"] == ADMIN


def test_the_found_path_shows_when_no_administrator_value(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: GOOD)
    with _client(tmp_path, Settings()) as c:
        assert _state(c)["machine"]["tally_exe"] == GOOD


def test_nothing_found_shows_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: "")
    with _client(tmp_path, Settings()) as c:
        assert _state(c)["machine"]["tally_exe"] == ""


def test_a_get_never_writes_the_found_path(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: GOOD)
    with _client(tmp_path, Settings()) as c:
        _state(c)
        _state(c)
    assert not (tmp_path / "settings.json").exists()
    assert FileSettingsStore(tmp_path / "settings.json").load().tally_exe == ""


def _save(c, start: bool):
    return c.post(
        "/setup/api/machine",
        json={"start_tally_at_signin": start, "keep_awake": False},
        headers={"X-Setup-Key": KEY, "Origin": BASE},
    )


def test_a_found_path_does_not_open_the_signin_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: GOOD)
    with _client(tmp_path, Settings()) as c:
        r = _save(c, True)
        assert r.status_code == 409 and r.json()["error"] == routes.FOUND_ADMIN_PATH
    assert "found on this computer" in routes.FOUND_ADMIN_PATH
    with pytest.raises(SettingsError):
        Settings(start_tally_at_signin=True).validate()


def test_nothing_found_keeps_the_old_refusal(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: "")
    with _client(tmp_path, Settings()) as c:
        r = _save(c, True)
        assert r.status_code == 409 and r.json()["error"] == routes.ADMIN_PATH


def test_the_save_answer_shows_the_found_path_and_writes_nothing_of_it(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: GOOD)
    with _client(tmp_path, Settings()) as c:
        r = _save(c, False)
        assert r.status_code == 200 and r.json()["machine"]["tally_exe"] == GOOD
        assert _state(c)["machine"]["tally_exe"] == r.json()["machine"]["tally_exe"]
    text = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert GOOD not in text and json.loads(text).get("TALLY_EXE", "") == ""
    assert FileSettingsStore(tmp_path / "settings.json").load().tally_exe == ""


def test_the_save_answer_keeps_the_administrator_value(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "find_installed", lambda: GOOD)
    with _client(tmp_path, Settings(tally_exe=ADMIN)) as c:
        assert _save(c, True).json()["machine"]["tally_exe"] == ADMIN

"""CONN-2 (task 5628): the plug-in seam of the connector (integrations_console.md §3.8.16).

``plugins/catalog.py`` is the pure table of the kinds. ``plugins/factories.py``
builds the local source and the MCP app of a kind. ``_serve`` and the address
app take both from the plug-in of ``settings.kind``. The tests run on Linux,
where ``catalog.this_system()`` is ``dev``. A test that needs Windows or macOS
patches ``this_system``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))

from starlette.testclient import TestClient  # noqa: E402
from tally_bridge.plugins import catalog, factories  # noqa: E402
from tally_bridge.reader import TallyClient  # noqa: E402
from tally_bridge.secret_store import MemorySecretStore  # noqa: E402
from tally_bridge.settings import LiveSettings, Settings, SettingsError  # noqa: E402

BC = {
    "kind": "business-central",
    "bc_enabled": True,
    "bc_url": "https://bc.example:7048",
    "bc_instance": "BC230",
}


def _on(monkeypatch, system: str) -> None:
    monkeypatch.setattr(catalog, "this_system", lambda platform=None: system)


def _one_sentence(text: str) -> bool:
    return text.count(". ") == 0 and text.endswith(".")


# --- The catalog ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("platform", "system"),
    [
        ("win32", catalog.WINDOWS),
        ("darwin", catalog.MACOS),
        ("linux", catalog.DEV),
        ("cygwin", catalog.DEV),
    ],
)
def test_this_system_reads_the_platform(platform, system):
    assert catalog.this_system(platform) == system


def test_the_catalog_holds_one_row_for_each_kind():
    """A second row of a kind would show it twice on the setup page."""
    kinds = [p.kind for p in catalog.PLUGINS]
    assert len(kinds) == len(set(kinds)), kinds


def test_each_system_offers_its_kinds_and_macos_has_no_tally():
    assert catalog.offered(catalog.WINDOWS) == ("tally", "business-central")
    assert catalog.offered(catalog.MACOS) == ("business-central",)
    assert catalog.offered(catalog.DEV) == tuple(p.kind for p in catalog.PLUGINS)
    assert "tally" not in catalog.offered(catalog.MACOS)


@pytest.mark.parametrize("system", [catalog.WINDOWS, catalog.DEV])
def test_get_returns_the_tally_record(system):
    record = catalog.get("tally", system)
    assert record.kind == "tally" and record.label == "TallyPrime"
    assert record.systems == frozenset({catalog.WINDOWS})
    assert record.closed_words == "TallyPrime is closed"


@pytest.mark.parametrize(
    ("kind", "system"),
    [
        ("tally", catalog.MACOS),
        ("no-such-kind", catalog.WINDOWS),
        ("no-such-kind", catalog.DEV),
        ("Tally", catalog.WINDOWS),
    ],
)
def test_get_refuses_an_unknown_or_unoffered_kind_in_one_sentence(kind, system):
    with pytest.raises(catalog.PluginError) as err:
        catalog.get(kind, system)
    assert _one_sentence(str(err.value)), str(err.value)


def test_the_closed_words_fall_back_to_tally():
    assert catalog.closed_words("tally") == "TallyPrime is closed"
    assert catalog.closed_words(None) == catalog.DEFAULT_CLOSED_WORDS
    assert catalog.closed_words(7) == catalog.DEFAULT_CLOSED_WORDS


# --- Settings.validate ------------------------------------------------------------


def test_macos_refuses_tally_in_one_sentence(monkeypatch):
    _on(monkeypatch, catalog.MACOS)
    with pytest.raises(SettingsError) as err:
        Settings(kind="tally").validate()
    assert "tally" in str(err.value) and _one_sentence(str(err.value))


def test_the_macos_default_is_unset_and_valid(monkeypatch):
    """Review P1: a fresh Mac starts. Its default kind is "not chosen yet"."""
    _on(monkeypatch, catalog.MACOS)
    assert Settings().validate().kind == catalog.UNSET


@pytest.mark.parametrize("system", [catalog.WINDOWS, catalog.MACOS, catalog.DEV])
def test_unset_is_valid_on_each_system_and_never_offered(monkeypatch, system):
    _on(monkeypatch, system)
    assert Settings(kind=catalog.UNSET).validate().kind == catalog.UNSET
    assert catalog.UNSET not in catalog.offered(system)
    assert catalog.get(catalog.UNSET, system) is catalog.UNSET_PLUGIN


@pytest.mark.parametrize(
    ("system", "kind"),
    [
        (catalog.WINDOWS, "tally"),
        (catalog.DEV, "tally"),
        (catalog.MACOS, catalog.UNSET),
    ],
)
def test_the_default_kind_comes_from_the_system(monkeypatch, system, kind):
    assert catalog.default_kind(system) == kind
    _on(monkeypatch, system)
    assert Settings().kind == kind


def test_an_old_windows_settings_file_with_no_kind_stays_tally(tmp_path, monkeypatch):
    """Review P1: each existing Windows install keeps working. Its settings
    file has no KIND key."""
    import json

    from tally_bridge.settings import FileSettingsStore

    monkeypatch.setattr(sys, "platform", "win32")
    assert catalog.this_system() == catalog.WINDOWS
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"ALLOWED_COMPANIES": "Alpha Co", "COPY_DIR": ""}), encoding="utf-8")
    assert FileSettingsStore(path).load().kind == "tally"
    assert FileSettingsStore(tmp_path / "none.json").load().kind == "tally"


def test_a_new_mac_loads_and_saves_the_unset_kind(tmp_path, monkeypatch):
    from tally_bridge.settings import FileSettingsStore

    monkeypatch.setattr(sys, "platform", "darwin")
    store = FileSettingsStore(tmp_path / "settings.json")
    settings = store.load()  # no file yet
    assert settings.kind == catalog.UNSET
    store.save(settings)
    assert store.load().kind == catalog.UNSET


@pytest.mark.parametrize("system", [catalog.WINDOWS, catalog.DEV])
def test_tally_is_valid_on_windows_and_dev(monkeypatch, system):
    _on(monkeypatch, system)
    assert Settings().validate().kind == "tally"


@pytest.mark.parametrize("system", [catalog.WINDOWS, catalog.MACOS, catalog.DEV])
def test_an_unknown_kind_is_refused(monkeypatch, system):
    _on(monkeypatch, system)
    with pytest.raises(SettingsError) as err:
        Settings(kind="sap").validate()
    assert _one_sentence(str(err.value)), str(err.value)


def test_dev_keeps_each_kind_of_the_settings(monkeypatch):
    """``dev`` keeps the BC settings valid, so the BC tests run on Linux."""
    _on(monkeypatch, catalog.DEV)
    assert Settings(**BC).validate().kind == "business-central"


@pytest.mark.parametrize("system", [catalog.WINDOWS, catalog.MACOS])
def test_windows_and_macos_keep_the_bc_settings_valid(monkeypatch, system):
    """BC-OP-2 merged BC settings that validate on Windows. The BC row keeps
    them valid there, and on macOS with the sign-in mode ``basic``."""
    _on(monkeypatch, system)
    assert Settings(**BC).validate().kind == "business-central"


def test_windows_refuses_a_kind_that_the_catalog_does_not_hold(monkeypatch):
    _on(monkeypatch, catalog.WINDOWS)
    with pytest.raises(SettingsError, match=r"not offered|must be"):
        Settings(kind="sap").validate()


def test_bc_auth_windows_is_refused_on_macos(monkeypatch):
    _on(monkeypatch, catalog.MACOS)
    # The default kind on macOS is UNSET, so only the rule of BC_AUTH can refuse.
    with pytest.raises(SettingsError) as err:
        Settings(bc_auth="windows").validate()
    assert "BC_AUTH" in str(err.value)
    assert Settings(bc_auth="basic").validate().bc_auth == "basic"


@pytest.mark.parametrize("system", [catalog.WINDOWS, catalog.DEV])
def test_bc_auth_windows_stays_valid_off_macos(monkeypatch, system):
    _on(monkeypatch, system)
    assert Settings(bc_auth="windows").validate().bc_auth == "windows"


# --- The factories ----------------------------------------------------------------


def test_the_tally_source_is_a_tally_client():
    settings = Settings(tally_url="http://127.0.0.1:9001", tally_timeout_s=7.0)
    source = factories.source(settings)
    assert isinstance(source, TallyClient)
    assert callable(source.is_up)


def test_the_tally_mcp_is_the_read_server():
    class Reader:
        async def is_up(self):
            return True

    from mcp.server.fastmcp import FastMCP
    from tally_bridge.tools import build_read_server

    live = LiveSettings(Settings())
    mcp = factories.for_kind("tally").build_mcp(Reader(), live, None)
    assert isinstance(mcp, FastMCP)
    assert type(mcp) is type(build_read_server(Reader(), live, None))


def test_the_factories_refuse_a_kind_with_no_plugin(monkeypatch):
    # BC-OP-4b (task 5609) adds the BC factories, so only an unknown kind fails.
    assert factories.for_kind("business-central").local_copy is False
    with pytest.raises(factories.PluginError):
        factories.for_kind("no-such-kind")
    monkeypatch.delitem(factories._FACTORIES, "business-central")
    with pytest.raises(factories.PluginError):
        factories.for_kind("business-central")
    _on(monkeypatch, catalog.MACOS)
    with pytest.raises(factories.PluginError):
        factories.source(Settings(kind="tally"))


# --- _serve and the address app take the plug-in ----------------------------------


class _Fake:
    """A plug-in that records its calls."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

        class Source:
            async def is_up(self_inner):
                return True

        self.the_source = Source()

    def source(self, settings, credentials=None):
        self.calls.append(("source", settings.kind))
        return self.the_source

    def build_mcp(self, source, live, copy):
        from mcp.server.fastmcp import FastMCP

        self.calls.append(("build_mcp", source, live, copy))
        return FastMCP("fake")


def test_the_address_app_uses_the_build_mcp_of_the_caller():
    from tally_bridge.transport import build_address_app

    fake = _Fake()
    app = build_address_app(
        Settings(), MemorySecretStore(None), fake.the_source, build_mcp=fake.build_mcp
    )
    ((_, source, live, copy),) = fake.calls
    assert source is fake.the_source and isinstance(live, LiveSettings) and copy is None
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.get("/health").json() == {"ok": True, "tally": "up"}


def test_serve_builds_the_source_and_the_mcp_of_the_plugin(tmp_path, monkeypatch):
    import uvicorn
    from tally_bridge import __main__ as cli

    fake = _Fake()
    plugin = factories.Factories("tally", fake.source, fake.build_mcp, local_copy=True)
    asked: list[str] = []

    def for_kind(kind, system=None):
        asked.append(kind)
        return plugin

    monkeypatch.setattr(factories, "for_kind", for_kind)
    seen: dict = {}

    class Config:
        def __init__(self, app, **kw):
            seen["app"] = app

    class Server:
        def __init__(self, config):
            pass

    monkeypatch.setattr(uvicorn, "Config", Config)
    monkeypatch.setattr(uvicorn, "Server", Server)
    monkeypatch.setattr(cli, "_awake_while", lambda keep, run, awake=None: seen.update(ran=True))
    args = argparse.Namespace(
        windows=False,
        settings_file=str(tmp_path / "settings.json"),
        dev_secret_file=str(tmp_path / "secrets.json"),
        dev_copy_key_file=None,
        status_file=None,
        dev_link_file=None,
    )
    assert cli._serve(args, need_secret=False) == 0
    assert asked == ["tally"] and seen["ran"]
    assert fake.calls[0] == ("source", "tally")
    assert fake.calls[1][0] == "build_mcp" and fake.calls[1][1] is fake.the_source


def test_serve_refuses_a_kind_with_no_plugin_in_one_sentence(tmp_path, monkeypatch, capsys):
    from tally_bridge import __main__ as cli

    def none(kind, system=None):
        raise factories.PluginError(f"This program has no reader for the connector kind {kind!r}.")

    monkeypatch.setattr(factories, "for_kind", none)
    args = argparse.Namespace(
        windows=False,
        settings_file=str(tmp_path / "settings.json"),
        dev_secret_file=str(tmp_path / "secrets.json"),
        dev_copy_key_file=None,
        status_file=None,
        dev_link_file=None,
    )
    assert cli._serve(args, need_secret=False) == 2
    assert "connector kind" in capsys.readouterr().err


def test_the_tally_plugin_keeps_the_local_copy_and_unset_does_not():
    assert factories.for_kind("tally").local_copy is True
    assert factories.for_kind(catalog.UNSET).local_copy is False


def _serve_args(tmp_path, **kw):
    return argparse.Namespace(
        **{
            "windows": False,
            "settings_file": str(tmp_path / "settings.json"),
            "dev_secret_file": str(tmp_path / "secrets.json"),
            "dev_copy_key_file": None,
            "status_file": None,
            "dev_link_file": None,
            **kw,
        }
    )


def _fake_uvicorn(monkeypatch, seen):
    import uvicorn
    from tally_bridge import __main__ as cli

    class Config:
        def __init__(self, app, **kw):
            seen["app"] = app

    class Server:
        def __init__(self, config):
            pass

    monkeypatch.setattr(uvicorn, "Config", Config)
    monkeypatch.setattr(uvicorn, "Server", Server)
    monkeypatch.setattr(cli, "_awake_while", lambda keep, run, awake=None: seen.update(ran=True))


def test_serve_with_the_unset_kind_serves_health_and_no_tools(tmp_path, monkeypatch):
    """Review P1: kind "" serves the setup page and /health, the source is
    down, and the MCP app has no tools. COPY_DIR with no key does not stop it,
    because UNSET has no local copy (review P2)."""
    import asyncio
    import json

    from tally_bridge import __main__ as cli

    _on(monkeypatch, catalog.MACOS)
    (tmp_path / "settings.json").write_text(
        json.dumps({"COPY_DIR": str(tmp_path / "copy")}), encoding="utf-8"
    )
    built: list = []
    real = factories.for_kind

    def spy(kind, system=None):
        f = real(kind, system)

        def build(source, live, copy):
            built.append((source, copy, f.build_mcp(source, live, copy)))
            return built[-1][2]

        return factories.Factories(f.kind, f.source, build, f.local_copy)

    monkeypatch.setattr(factories, "for_kind", spy)
    seen: dict = {}
    _fake_uvicorn(monkeypatch, seen)
    assert cli._serve(_serve_args(tmp_path), need_secret=False) == 0
    assert seen["ran"]
    ((source, copy, mcp),) = built
    assert copy is None and asyncio.run(source.is_up()) is False
    assert asyncio.run(mcp.list_tools()) == []
    with TestClient(seen["app"], base_url="http://127.0.0.1:8765") as c:
        assert c.get("/health").json() == {"ok": True, "tally": "down"}
        assert c.get("/setup").status_code != 404


def test_serve_builds_the_copy_only_for_a_plugin_with_the_local_copy(tmp_path, monkeypatch):
    """Review P2: Tally with COPY_DIR and no key stops as before. The copy
    store goes to the MCP factory only when the plug-in keeps a copy."""
    import json

    from tally_bridge import __main__ as cli
    from tally_bridge.localcopy import CopyStore

    (tmp_path / "settings.json").write_text(
        json.dumps({"COPY_DIR": str(tmp_path / "copy")}), encoding="utf-8"
    )
    seen: dict = {}
    _fake_uvicorn(monkeypatch, seen)
    assert cli._serve(_serve_args(tmp_path), need_secret=False) == 2  # tally, no key file

    for keeps, want in ((True, CopyStore), (False, type(None))):
        fake = _Fake()
        plugin = factories.Factories("tally", fake.source, fake.build_mcp, local_copy=keeps)
        monkeypatch.setattr(factories, "for_kind", lambda kind, system=None, p=plugin: p)
        args = _serve_args(tmp_path, dev_copy_key_file=str(tmp_path / "copy.key"))
        assert cli._serve(args, need_secret=False) == 0
        assert isinstance(fake.calls[1][3], want)

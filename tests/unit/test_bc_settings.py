"""BC-OP-2: the BC settings and the ``bc_enabled`` rule of ``validate``.

§3.8.15.7: ``bc_enabled`` (env ``TALLY_BRIDGE_BC_ENABLED``) is off by
default, and ``Settings.validate`` refuses ``kind = business-central`` while
it is off. §3.8.15.2 gives the checks of ``bc_url`` and ``bc_instance``, and
§3.8.15.3 the checks of ``bc_auth`` and ``bc_tls``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))

from tally_bridge.settings import (  # noqa: E402
    EnvSettingsStore,
    FileSettingsStore,
    Settings,
    SettingsError,
    settings_from_mapping,
    settings_to_mapping,
)

PIN = "0f" * 32


def test_the_defaults_are_tally_and_dark():
    s = Settings().validate()
    assert s.kind == "tally" and s.bc_enabled is False
    assert (s.bc_url, s.bc_instance, s.bc_mode) == ("", "", "")
    assert (s.bc_auth, s.bc_tls) == ("basic", "verify")


def test_validate_refuses_the_bc_kind_while_bc_enabled_is_off():
    with pytest.raises(SettingsError, match="BC_ENABLED"):
        Settings(kind="business-central").validate()


BC_PLACE = {"bc_url": "https://bc01.office.lan:7048", "bc_instance": "BC230"}


def test_validate_takes_the_bc_kind_when_bc_enabled_is_on():
    s = Settings(kind="business-central", bc_enabled=True, **BC_PLACE).validate()
    assert s.kind == "business-central"


@pytest.mark.parametrize("missing", ["bc_url", "bc_instance"])
def test_the_bc_kind_needs_a_server_and_an_instance(missing):
    place = {**BC_PLACE, missing: ""}
    with pytest.raises(SettingsError, match="BC_URL and BC_INSTANCE"):
        Settings(kind="business-central", bc_enabled=True, **place).validate()


def test_the_env_names_the_flag_tally_bridge_bc_enabled():
    with pytest.raises(SettingsError):
        EnvSettingsStore({"TALLY_BRIDGE_KIND": "business-central"}).load()
    s = EnvSettingsStore(
        {
            "TALLY_BRIDGE_KIND": "business-central",
            "TALLY_BRIDGE_BC_ENABLED": "true",
            "TALLY_BRIDGE_BC_URL": "https://bc01.office.lan:7048",
            "TALLY_BRIDGE_BC_INSTANCE": "BC230",
        }
    ).load()
    assert s.bc_enabled is True


def test_an_unknown_kind_is_refused():
    with pytest.raises(SettingsError, match="KIND"):
        Settings(kind="busy").validate()


@pytest.mark.parametrize(
    "url,tls",
    [
        ("https://bc01.office.lan:7048", "verify"),
        ("https://bc01.office.lan:7048/", "pin"),
        ("https://203.0.113.9:7048", "verify"),
        ("http://192.168.1.20:7048", "plain"),
        ("http://10.0.0.5:7048", "plain"),
        ("http://127.0.0.1:7048", "plain"),
        ("http://localhost:7048", "plain"),
        ("http://172.20.0.4:7048", "plain"),
        ("http://169.254.10.1:7048", "plain"),
        ("http://[::1]:7048", "plain"),
        ("http://[fd12:3456::7]:7048", "plain"),
        ("http://[fe80::1]:7048", "plain"),
    ],
)
def test_good_bc_urls(url, tls):
    Settings(bc_url=url, bc_tls=tls, bc_cert_sha256=PIN if tls == "pin" else "").validate()


@pytest.mark.parametrize(
    "url,tls",
    [
        ("https://bc01.office.lan:7048/BC230", "verify"),  # a path
        ("https://bc01.office.lan:7048?x=1", "verify"),  # a query
        ("https://user:pw@bc01.office.lan:7048", "verify"),  # a user part
        ("ftp://bc01.office.lan:7048", "verify"),  # a scheme
        ("https://bc01.office.lan:99999", "verify"),  # a port
        ("http://192.168.1.20:7048", "verify"),  # http needs plain
        ("http://1.1.1.1:7048", "plain"),  # http to a global address
        ("http://[2002:808:808::1]:7048", "plain"),  # 6to4 routes public
        ("http://[64:ff9b:1::808:808]:7048", "plain"),  # NAT64 routes public
        ("http://bc01.office.lan:7048", "plain"),  # a host name is not an address
        ("https://bc01.office.lan:7048", "plain"),  # plain needs http
    ],
)
def test_bad_bc_urls(url, tls):
    with pytest.raises(SettingsError):
        Settings(bc_url=url, bc_tls=tls).validate()


@pytest.mark.parametrize("instance", ["BC230", "bc-23_0", "x" * 64])
def test_good_instances(instance):
    Settings(bc_instance=instance).validate()


@pytest.mark.parametrize("instance", ["BC 230", "BC/230", "x" * 65, "BC230?"])
def test_bad_instances(instance):
    with pytest.raises(SettingsError, match="BC_INSTANCE"):
        Settings(bc_instance=instance).validate()


def test_auth_tls_and_mode_values():
    for auth in ("basic", "windows"):
        Settings(bc_auth=auth).validate()
    with pytest.raises(SettingsError, match="BC_AUTH"):
        Settings(bc_auth="digest").validate()
    with pytest.raises(SettingsError, match="BC_TLS"):
        Settings(bc_tls="none").validate()
    for mode in ("", "api", "odata"):
        Settings(bc_mode=mode).validate()
    with pytest.raises(SettingsError, match="BC_MODE"):
        Settings(bc_mode="v1").validate()


def test_pin_needs_a_sha256():
    with pytest.raises(SettingsError, match="BC_CERT_SHA256"):
        Settings(bc_tls="pin").validate()
    with pytest.raises(SettingsError, match="BC_CERT_SHA256"):
        Settings(bc_tls="pin", bc_cert_sha256="abc").validate()
    Settings(bc_tls="pin", bc_cert_sha256=PIN).validate()


def test_a_pin_with_colons_or_upper_case_is_stored_as_64_lower_hex(tmp_path):
    raw = ":".join(["AB"] * 32)
    s = settings_from_mapping({"BC_TLS": "pin", "BC_CERT_SHA256": raw})
    assert s.bc_cert_sha256 == "ab" * 32
    env = EnvSettingsStore({"TALLY_BRIDGE_BC_CERT_SHA256": "CD" * 32}).load()
    assert env.bc_cert_sha256 == "cd" * 32
    (tmp_path / "settings.json").write_text(
        json.dumps({"BC_TLS": "pin", "BC_CERT_SHA256": raw}), encoding="utf-8"
    )
    assert FileSettingsStore(tmp_path / "settings.json").load().bc_cert_sha256 == "ab" * 32


def test_validate_only_checks_the_pin_and_changes_nothing():
    s = Settings(bc_cert_sha256="AB" * 32)
    with pytest.raises(SettingsError, match="BC_CERT_SHA256"):
        s.validate()
    assert s.bc_cert_sha256 == "AB" * 32
    with pytest.raises(SettingsError):
        settings_from_mapping({"BC_CERT_SHA256": "zz"})


def test_the_bc_settings_round_trip(tmp_path):
    s = Settings(
        kind="business-central",
        bc_enabled=True,
        bc_url="https://bc01.office.lan:7048",
        bc_instance="BC230",
        bc_auth="windows",
        bc_tls="pin",
        bc_cert_sha256=PIN,
        bc_mode="api",
    ).validate()
    assert settings_from_mapping(settings_to_mapping(s)) == s
    store = FileSettingsStore(tmp_path / "settings.json")
    store.save(s)
    assert store.load() == s


def test_the_tally_url_stays_loopback_only():
    with pytest.raises(SettingsError, match="TALLY_URL"):
        Settings(tally_url="http://192.168.1.20:9000").validate()


# --- BC-OP-BJ4 (task 5907): Bjain's OData port is 1095 -------------------------------


def test_bjain_port_1095_passes_settings_and_the_env():
    place = {"bc_url": "https://bc01.office.lan:1095", "bc_instance": "BC230"}
    Settings(kind="business-central", bc_enabled=True, **place).validate()
    s = EnvSettingsStore(
        {
            "TALLY_BRIDGE_KIND": "business-central",
            "TALLY_BRIDGE_BC_ENABLED": "true",
            "TALLY_BRIDGE_BC_URL": "https://bc01.office.lan:1095",
            "TALLY_BRIDGE_BC_INSTANCE": "BC230",
        }
    ).load()
    assert s.bc_url == "https://bc01.office.lan:1095"
    assert Settings().bc_url != "https://bc01.office.lan:7048"  # no default moves

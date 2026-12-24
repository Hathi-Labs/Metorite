"""The readers of the map switches (STU-MAPS MAPS-1a D1, CRX 11d).

``acb_common.maps_flag.crm_map_on`` is the one reader of ``CRM_MAP_ORGS``.
The CRM's ``map_allowed`` asks it beside the places of the CRM, and
``tiles_on`` asks it for the tile routes. Each case below breaks when a second
parser of the field comes back, or when the CRM map opens with no places.
"""

from __future__ import annotations

from typing import Any

import pytest
from acb_common import get_settings, maps_flag

ORG = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"


@pytest.fixture
def crm_map(monkeypatch: pytest.MonkeyPatch) -> Any:
    def set_(raw: str, maps: str = "") -> None:
        monkeypatch.setattr(get_settings(), "crm_map_orgs", raw, raising=False)
        monkeypatch.setattr(get_settings(), "maps_orgs", maps, raising=False)

    set_("")
    return set_


@pytest.mark.parametrize(
    ("raw", "org", "want"),
    [
        ("", ORG, False),
        (ORG, ORG, True),
        (f" {ORG.upper()} , {OTHER}", ORG, True),
        ("*", ORG, True),
        (OTHER, ORG, False),
        ("*", None, False),
        ("*", "", False),
    ],
)
def test_crm_map_on_reads_the_list(crm_map: Any, raw: str, org: str | None, want: bool) -> None:
    crm_map(raw)
    assert maps_flag.crm_map_on(org) is want


def test_a_fault_of_the_settings_read_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    import acb_common

    def boom() -> None:
        raise RuntimeError("settings down")

    monkeypatch.setattr(acb_common, "get_settings", boom)
    assert maps_flag.crm_map_on(ORG) is False


def test_tiles_open_for_an_org_on_the_crm_list(crm_map: Any) -> None:
    crm_map(ORG)
    assert maps_flag.tiles_on(ORG) is True
    assert maps_flag.maps_on(ORG) is False


def test_the_crm_map_needs_the_places_and_asks_the_one_reader(
    crm_map: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from gateway.routes.crm import flags as crm_flags

    crm_map(ORG)
    monkeypatch.setattr(crm_flags, "places_allowed", lambda _org: False)
    assert crm_flags.map_allowed(ORG) is False

    monkeypatch.setattr(crm_flags, "places_allowed", lambda _org: True)
    assert crm_flags.map_allowed(ORG) is True

    crm_map("")
    assert crm_flags.map_allowed(ORG) is False

    asked: list[str | None] = []
    monkeypatch.setattr(maps_flag, "crm_map_on", lambda org: asked.append(org) or True)
    assert crm_flags.map_allowed(ORG) is True
    assert asked == [ORG]


def test_the_crm_flags_module_parses_no_crm_map_list_of_its_own() -> None:
    from gateway.routes.crm import flags as crm_flags

    assert not hasattr(crm_flags, "crm_map_orgs")


@pytest.mark.parametrize(
    ("place", "maps", "crm", "want"),
    [
        ("", "*", "", False),
        (ORG, ORG, "", True),
        ("*", "", ORG, True),
        (ORG, "", "", False),
        (OTHER, "*", "", False),
    ],
)
def test_place_on_needs_its_list_and_the_tiles(
    crm_map: Any, monkeypatch: pytest.MonkeyPatch, place: str, maps: str, crm: str, want: bool
) -> None:
    """STU-MAPS MAPS-3a D1 (task 6251). Mutation: drop ``tiles_on`` from ``place_on`` -> red."""
    crm_map(crm, maps)
    monkeypatch.setattr(get_settings(), "maps_place_orgs", place, raising=False)
    assert maps_flag.place_on(ORG) is want
    assert maps_flag.place_on(None) is False


def test_the_place_flag_is_dark_and_not_owner_only() -> None:
    from acb_common import flag_registry
    from acb_common.env_guard import PLATFORM_ENV_NAMES

    assert flag_registry.FlagRegistry.model_fields["maps_place_orgs"].default == ""
    assert "maps_place_orgs" not in flag_registry.OWNER_ONLY_FLAGS
    assert "MAPS_PLACE_ORGS" in PLATFORM_ENV_NAMES

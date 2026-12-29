"""The product name that the bridge shows to the people of the office.

AROH-3d (Metorite task 4272, epic 4236). The bridge ships alone, with its own
Python, and imports nothing from ``packages/``. So it holds its own copy of the
product names of ``acb_common.brand.BRANDS``.

The brand comes from the first of these that holds a value:

1. The ``BRAND`` setting of the bridge, through its ``SettingsStore``:
   ``TALLY_BRIDGE_BRAND`` on a dev box, or the key ``BRAND`` of the settings
   file with ``--windows``. Each load of the settings calls :func:`use_setting`.
2. The ``BRAND`` environment variable of the process.
3. The default of the build: ``installer/build.ps1 -Brand aroh`` packs the file
   ``brand_default.txt`` next to this module.

An unknown value reads as Metorite, so a typo never rebrands the bridge. No
value reads as Metorite too.

Fence: ``tests/unit/test_brand_backend.py`` fails when this copy differs from
the master table, and when the setting of the store does not pick the brand.
"""

from __future__ import annotations

import os
from importlib import resources

DEFAULT_BRAND = "metorite"

#: ``{brand key: product name}``. Keep it equal to the master table.
PRODUCT_NAMES: dict[str, str] = {"metorite": "Metorite", "aroh": "Aroh"}

#: The packed default of an installer build. The file is absent from the repo.
BUILD_DEFAULT_FILE = "brand_default.txt"

#: The ``BRAND`` value of the last settings load, or "" when it holds none.
_setting = ""


def use_setting(raw: str | None) -> None:
    """Keep the ``BRAND`` value of the settings that the store just loaded."""
    global _setting
    _setting = (raw or "").strip().lower()


def _build_default() -> str:
    try:
        return resources.files("tally_bridge").joinpath(BUILD_DEFAULT_FILE).read_text(
            encoding="utf-8"
        )
    except (OSError, ValueError):
        return ""


def brand_key() -> str:
    """The brand key of this process: "metorite" unless a source names Aroh."""
    for raw in (_setting, os.environ.get("BRAND"), _build_default()):
        value = (raw or "").strip().lower()
        if value:
            return value if value in PRODUCT_NAMES else DEFAULT_BRAND
    return DEFAULT_BRAND


def build_brand_key() -> str:
    """The brand key of the BUILD only, never of the ``BRAND`` setting."""
    value = _build_default().strip().lower()
    return value if value in PRODUCT_NAMES else DEFAULT_BRAND


def product_name() -> str:
    """The product name of this process: "Metorite" by default."""
    return PRODUCT_NAMES[brand_key()]


def connector_name() -> str:
    """The shown name of the program (CONN-D1): "Metorite Connector" by
    default, or "Aroh Connector" for the brand ``aroh``. The one home of the
    word.

    It is the SHOWN name only. Do not use it in a folder or a file path. A
    ``BRAND`` setting can change it while the program runs. The macOS data
    folder uses the build brand only (``macos.folder_name``)."""
    return f"{product_name()} Connector"


def build_connector_name(brand: str | None = None) -> str:
    """The name that the Windows machine shows (CONN-9b): "Metorite Connector"
    or "Aroh Connector". It takes the BUILD brand only, never the ``BRAND``
    setting, so the service, the firewall rule and the task keep one name for
    the whole life of an install. A test passes *brand*."""
    raw = (brand if brand is not None else _build_default()).strip().lower()
    key = raw if raw in PRODUCT_NAMES else DEFAULT_BRAND
    return f"{PRODUCT_NAMES[key]} Connector"

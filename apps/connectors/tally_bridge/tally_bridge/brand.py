"""The product name that the bridge shows to the people of the office.

AROH-3d (Metorite task 4272, epic 4236). The bridge ships alone, with its own
Python, and imports nothing from ``packages/``. So it holds its own copy of the
product names of ``acb_common.brand.BRANDS``. It reads the same one setting,
``BRAND``. An empty or unknown value reads as Metorite.

Fence: ``tests/unit/test_brand_backend.py`` fails when this copy differs from
the master table.
"""

from __future__ import annotations

import os

DEFAULT_BRAND = "metorite"

#: ``{brand key: product name}``. Keep it equal to the master table.
PRODUCT_NAMES: dict[str, str] = {"metorite": "Metorite", "aroh": "Aroh"}


def product_name() -> str:
    """The product name of this process: "Metorite" by default."""
    raw = (os.environ.get("BRAND") or "").strip().lower()
    return PRODUCT_NAMES.get(raw, PRODUCT_NAMES[DEFAULT_BRAND])

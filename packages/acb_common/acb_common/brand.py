"""The brand layer: the product name, the legal name and the mail sender name.

AROH-3 (Metorite task 4240, epic 4236). One setting, ``BRAND``, picks the
brand. The values are ``metorite`` (the default) and ``aroh``. An empty or
unknown value reads as ``metorite``, so a typo never rebrands Metorite.

This table is the MASTER. Two copies exist, because Next.js here imports
nothing outside its app folder:

- ``workbench/control_plane/src/lib/brand.ts``
- ``workbench/operator_console/src/lib/brand.ts``

Each copy holds the table between the markers ``BRANDS-TABLE-START`` and
``BRANDS-TABLE-END`` as plain JSON. Fence: ``tests/unit/test_brand_layer.py``
fails when a copy differs from this table, and when the default is not
Metorite.

⚠️ Brand layer only. Do not rename a code identifier, a package, an env name
or a table because of a brand (decision of 2026-11-28, epic 4236).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

BrandKey = Literal["metorite", "aroh"]

DEFAULT_BRAND: BrandKey = "metorite"


@dataclass(frozen=True)
class Brand:
    """The words that a customer sees for one brand."""

    key: BrandKey
    #: The product name, on every public screen and in the chat's self-name.
    product_name: str
    #: The company that owns the product, in the legal text and the footer.
    legal_name: str
    #: The one-line description, for the page metadata and the manifest.
    description: str
    #: The title of the staff console.
    console_name: str
    #: The display name on mail that the product sends as itself. Nothing
    #: sends such mail yet. AROH-6 reads it when it adds Google mail.
    mail_from_name: str
    #: The host where members sign in, or "" while the brand has no domain.
    #: A screen names the host only when it is set.
    app_host: str


#: The master table. Keep the copies in the two ``brand.ts`` files equal.
BRANDS: dict[BrandKey, Brand] = {
    "metorite": Brand(
        key="metorite",
        product_name="Metorite",
        legal_name="Hathi Labs",
        description="Metorite, the AI company operating system.",
        console_name="Metorite Operator Console",
        mail_from_name="Metorite",
        app_host="app.metorite.com",
    ),
    "aroh": Brand(
        key="aroh",
        product_name="Aroh",
        legal_name="Dewin",
        description="Aroh, the AI company operating system.",
        console_name="Aroh Operator Console",
        mail_from_name="Aroh",
        app_host="",
    ),
}


def brand_key(raw: str | None) -> BrandKey:
    """Read *raw* as a brand key. Anything that is not a known key is Metorite."""
    value = (raw or "").strip().lower()
    if value == "aroh":
        return "aroh"
    return DEFAULT_BRAND


def brand_for(raw: str | None) -> Brand:
    """The brand for the raw setting *raw*."""
    return BRANDS[brand_key(raw)]


def current_brand() -> Brand:
    """The brand of this process, from ``settings.brand`` (env ``BRAND``)."""
    from acb_common.settings import get_settings

    return brand_for(getattr(get_settings(), "brand", None))

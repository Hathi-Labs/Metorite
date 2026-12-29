"""The brand layer: the product name, the legal name and the mail sender name.

AROH-3 (Metorite task 4240, epic 4236). One setting, ``BRAND``, picks the
brand. The values are ``metorite`` (the default) and ``aroh``. An empty or
unknown value reads as ``metorite``, so a typo never rebrands Metorite.

This table is the MASTER. Three copies exist. Next.js here imports nothing
outside its app folder, and the Tally bridge ships alone:

- ``workbench/control_plane/src/lib/brand.ts``
- ``workbench/operator_console/src/lib/brand.ts``
- ``apps/connectors/tally_bridge/tally_bridge/brand.py`` (the product names
  only)

Each ``brand.ts`` copy holds the table between the markers
``BRANDS-TABLE-START`` and ``BRANDS-TABLE-END`` as plain JSON. Fence:
``tests/unit/test_brand_layer.py`` fails when a ``brand.ts`` copy differs from
this table, and when the default is not Metorite.
``tests/unit/test_brand_backend.py`` fails when the bridge copy differs.

⚠️ Brand layer only. Do not rename a code identifier, a package, an env name
or a table because of a brand (decision of 2026-11-28, epic 4236).
"""
from __future__ import annotations

import re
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
    #: The host of the MCP server, or "" while the brand has no server. An
    #: agent connects to ``https://<mcp_host>/mcp``. Read it through
    #: :func:`mcp_url`.
    mcp_host: str
    #: The host that serves the public forms of CRM-M10 (``/f/<token>``), or
    #: "" while the brand has no forms host. Read it through
    #: :func:`forms_base_url`, never here. S5 of CRM-M10 (task 4938).
    forms_host: str
    #: The address that "Contact us" in the account menu writes to, or "" while
    #: the brand has none. With "" the menu draws no such row. The owner chose
    #: the Metorite address on 2026-12-27 (HLP-1, task 673).
    support_mail: str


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
        mcp_host="mcp.metorite.com",
        forms_host="forms.metorite.com",
        support_mail="vjvarada@hathilabs.com",
    ),
    "aroh": Brand(
        key="aroh",
        product_name="Aroh",
        legal_name="Dewin",
        description="Aroh, the AI company operating system.",
        console_name="Aroh Operator Console",
        mail_from_name="Aroh",
        app_host="app.aroh.si",
        mcp_host="mcp.aroh.si",
        # The owner must confirm this name before an Aroh forms site goes live.
        forms_host="forms.aroh.si",
        support_mail="",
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


def product_name() -> str:
    """The product name of this process: "Metorite" by default."""
    return current_brand().product_name


def mcp_url(b: Brand | None = None) -> str:
    """The MCP address of brand *b* (default: this process), or "" with no host.

    AROH-3e (task 4808). Metorite gives ``https://mcp.metorite.com/mcp``.
    """
    host = (b or current_brand()).mcp_host
    return f"https://{host}/mcp" if host else ""


def forms_base_url(b: Brand | None = None) -> str:
    """The public origin of the hosted forms, with no final slash, or "".

    CRM-M10 S5 (task 4938). The setting ``forms_public_base_url`` (env
    ``FORMS_PUBLIC_BASE_URL``) wins when it is set. The local stack and a
    test box set it. Else the value is ``https://<forms_host>`` of brand *b*
    (default: this process). A brand with no forms host gives "". S6 makes
    the hosted link as ``forms_base_url() + "/f/" + token``. Do not use
    ``public_api_base_url`` for a form: it names the API host.
    Fence: ``tests/unit/test_forms_host.py``.
    """
    from acb_common.settings import get_settings

    override = str(getattr(get_settings(), "forms_public_base_url", "") or "").strip()
    if override:
        return override.rstrip("/")
    host = (b or current_brand()).forms_host
    return f"https://{host}" if host else ""


def mcp_server_name(b: Brand | None = None) -> str:
    """The server name in the MCP config of a client: the brand key."""
    return (b or current_brand()).key


#: The word that :func:`branded` replaces. A ``[Metorite`` platform tag is a
#: protocol marker that the chat sanitisers match, so it stays.
_PRODUCT_WORD = re.compile(r"(?<!\[)\bMetorite\b")


def branded(text: str) -> str:
    """*text*, with the product name of this process in place of "Metorite".

    AROH-3c (task 4256): the backend words that a member reads. With the
    default brand, the result is *text* itself.

    ⚠️ Give it a literal of the code only. A value of a member or of a tenant
    can hold the word, and that word is theirs. In an f-string, use
    ``{product_name()}``. Fence: ``tests/unit/test_brand_backend.py``.
    """
    name = product_name()
    if name == BRANDS[DEFAULT_BRAND].product_name:
        return text
    if name[0] in "AEIOU":
        text = re.sub(r"\b([Aa]) (?=Metorite\b)", r"\1n ", text)
    return _PRODUCT_WORD.sub(name, text)

"""Single name→class factory for WhatsApp providers.

Mirrors ``email_ingestion.providers.factory.build_provider`` so the gateway's
provider adapter is identical in shape. One transport exists: ``cloud_api``, the
official Meta WhatsApp Business Cloud API.

``whatsmeow`` was the personal number of a QR code. FO-70d (task 6492) deleted
its driver. An old ``wa_accounts`` row can still name it, so
:data:`RETIRED_PROVIDERS` holds the words that a send answers for such a row.

The gateway never imports a concrete provider directly — it names one here.
"""

from __future__ import annotations

from typing import Any

from whatsapp_ingestion.providers.base import BaseWhatsAppProvider
from whatsapp_ingestion.providers.cloud_api import (
    WhatsAppCloudProvider,
    is_phone_number_id,
    safe_graph_version,
)

# The two Graph URL guards, named here so the gateway imports no concrete
# provider (the rule of this module's docstring).
__all__ = ["build_provider", "capabilities_of", "is_phone_number_id",
           "retired_reason", "safe_graph_version"]

_PROVIDERS = {
    "cloud_api": WhatsAppCloudProvider,
}

#: A provider that has no driver any more, and the words a member reads.
#: Migration 112 stays (R6), so a row of it can live on. Never add a driver
#: for one of these names. Fence: tests/unit/test_wa_retired_personal_number.py.
RETIRED_PROVIDERS = {
    "whatsmeow": (
        "This personal WhatsApp number is no longer connected. You can still "
        "read its old messages. To send a message, connect a WhatsApp Business "
        "number."
    ),
}


def retired_reason(name: str | None) -> str | None:
    """The words for a row whose provider is retired, or None. Pure."""
    return RETIRED_PROVIDERS.get(name or "")


def build_provider(name: str, credentials: dict[str, Any]) -> BaseWhatsAppProvider:
    """Construct a provider by name, or raise ``ValueError`` for an unknown one."""
    cls = _PROVIDERS.get(name)
    if (reason := retired_reason(name)) is not None:
        raise ValueError(reason)
    if cls is None:
        supported = ", ".join(sorted(_PROVIDERS))
        raise ValueError(f"Unknown WhatsApp provider: {name}. Supported: {supported}")
    return cls(credentials)


def capabilities_of(name: str | None) -> frozenset[str]:
    """The ``capabilities`` of the driver class that *name* names, or none.

    WS-WB WB-1c (``whatsapp_bots.md`` §5). The org send function reads it
    before it builds a driver, so a refusal decrypts no token.
    """
    cls = _PROVIDERS.get(name or "")
    return frozenset(cls.capabilities) if cls is not None else frozenset()

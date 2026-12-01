"""The connector list (WS-54 IN-11).

``connector_list.json`` is the one curated file of the providers that a member
can connect. This module is its Python reader. The console, the "Use data
from" step of Studio (I8), the result card (IN-9) and the chat read it.
``scripts/gen_connectors.py`` writes the TypeScript twin from the same file.
Spec: ``project-docs/specs/integrations_console.md`` §3.7 rule 3.
The file holds no credential. Fence: ``tests/unit/test_connector_list.py``.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

PATH = Path(__file__).with_name("connector_list.json")
SIGNIN_KINDS = ("one_click", "admin_consent", "key", "mcp_address")
SCOPES = ("org", "member")

#: INT-UX (``integrations_console.md`` §3.10.3): how a catalog MCP server signs
#: in. ``oauth`` registers the client itself, ``oauth_own_app`` needs the
#: company's own app, and ``key`` takes a header key.
MCP_SIGNINS = ("oauth", "oauth_own_app", "key")

#: API-5 (``api_connections.md`` §2.12). The ONE switch of an API connection
#: (an ``api:`` row): ``chat_reads`` says whether a chat tool reads it. Each
#: ``api:`` row carries it, and no other row does. While it is false, the
#: result card, the connect dialog and the console say that the chat cannot
#: read the connection yet. API-4 (task 3790) sets it to true.
CHAT_READS = "chat_reads"


@lru_cache(maxsize=1)
def connector_rows() -> tuple[dict[str, Any], ...]:
    """Every row of the list, in file order."""
    doc = json.loads(PATH.read_text(encoding="utf-8"))
    return tuple(doc["rows"])


@lru_cache(maxsize=1)
def mcp_catalog() -> tuple[dict[str, Any], ...]:
    """The MCP server cards of the console, in file order (§3.10.3).

    It is data of the one curated list, never a second registry. A connection
    still lives in the one connection registry (§3.2).
    """
    doc = json.loads(PATH.read_text(encoding="utf-8"))
    return tuple(doc["mcp_catalog"])


def connector(provider_id: str) -> dict[str, Any] | None:
    """The row of one provider id, or ``None``."""
    return next((r for r in connector_rows() if r["id"] == provider_id), None)


def chat_reads(row: dict[str, Any]) -> bool:
    """False only for a row that says that no chat tool reads it yet."""
    return row.get(CHAT_READS) is not False

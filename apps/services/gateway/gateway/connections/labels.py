"""The one rule of the name that a member reads for a provider (WS-STU I10c-1).

``routes/studio/connections._label``, ``routes/studio/invoke._provider_label``
and the reconnect line of a turn (``orchestrator/_tool_injection``) all call
:func:`provider_label`, so the rule lives in one place. It imports no route.
"""
from __future__ import annotations

from acb_common.connector_list import connector

#: The prefix of a provider that names an MCP server (``mcp:<server>``).
MCP_PREFIX = "mcp:"


def provider_label(name: str) -> str:
    """The label of *name*: the MCP server name for ``mcp:<server>``, else the
    label of the connector list row, else *name* itself. Pure."""
    if name.startswith(MCP_PREFIX):
        return name[len(MCP_PREFIX):]
    row = connector(name)
    return str(row["label"]) if row else name

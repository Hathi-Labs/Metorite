"""The one rule of the name that a member reads for a provider (WS-STU I10c-1).

``routes/studio/connections._label``, ``routes/studio/invoke._provider_label``
and the reconnect line of a turn (``orchestrator/_tool_injection``) all call
:func:`provider_label`, so the rule lives in one place. It imports no route.
"""
from __future__ import annotations

from acb_common.connector_list import connector

#: The prefix of a provider that names an MCP server (``mcp:<server>``).
MCP_PREFIX = "mcp:"
#: The prefix of a provider that names an "Add API" connection (``api:<name>``).
API_PREFIX = "api:"


def provider_label(name: str) -> str:
    """The label of *name*: the MCP server name for ``mcp:<server>``, else the
    label of the connector list row, else *name* itself. Pure.

    CONN-3: an "Add API" connection that the connector list does not hold shows
    its checked id with no prefix. Its own label is text of the document of the
    API, so no screen of an app shows it."""
    if name.startswith(MCP_PREFIX):
        return name[len(MCP_PREFIX):]
    row = connector(name)
    return str(row["label"]) if row else name.removeprefix(API_PREFIX)


def provider_kind(name: str) -> str:
    """The kind of *name* for an approver (WS-STU CONN-3b): ``mcp`` for an MCP
    server, ``api`` for an "Add API" connection, and ``account`` for each other
    provider. ``mcp:acme`` and ``api:acme`` have one label, so the screen shows
    the kind beside it. Pure."""
    if name.startswith(MCP_PREFIX):
        return "mcp"
    return "api" if name.startswith(API_PREFIX) else "account"
